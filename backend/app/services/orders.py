"""Preview → confirmation id → place, then a time-driven status simulator.

The confirmation rule lives here, in code, not in any prompt: place() refuses unless it gets a
confirmation id that this user received from preview(), unused, unexpired, for the exact cart
that is in the basket now.
"""

import secrets
import uuid
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.commerce_schemas import (
    CartLine,
    OrderOut,
    OrderStatus,
    PlaceOrderIn,
    PreviewOut,
    TimelineEntry,
    UsualItem,
    UsualOut,
)
from app.config import get_settings
from app.models import CartItem, Dish, Order, OrderPreview, Restaurant, User
from app.services import cart as cart_svc
from app.services.catalog import avoided
from app.services.errors import CommerceError, not_found
from app.services.guardrails import accepts_orders, dish_violations, needs_high_value_ack

PREVIEW_TTL = timedelta(minutes=10)
CANCELLABLE: set[OrderStatus] = {"PLACED", "ACCEPTED"}


def _now() -> datetime:
    return datetime.now(UTC)


def _check_cart_is_orderable(
    db: Session, user: User, avoid_allergens: Sequence[str] = ()
) -> Restaurant:
    """Re-run every rule against the current cart: profile or menu may have changed."""
    rows = db.execute(
        select(Dish).join(CartItem, CartItem.dish_id == Dish.id).where(CartItem.user_id == user.id)
    ).scalars()
    dishes = list(rows)
    if not dishes:
        raise CommerceError("empty_cart", "Your cart is empty")
    rest = db.get(Restaurant, dishes[0].restaurant_id)
    assert rest is not None  # noqa: S101 - FK guarantees it
    if not accepts_orders(rest):
        raise CommerceError("restaurant_closed", f"{rest.name} is closed and can't take orders")
    if rest.city != user.city:  # the profile's city changed after the dishes were added
        raise CommerceError("out_of_area", f"{rest.name} doesn't deliver to {user.city}")
    avoid = avoided(user, avoid_allergens)
    for d in dishes:
        reasons = dish_violations(user.diet, avoid, d)
        if reasons:
            raise CommerceError(
                "unsafe_dish", f"{d.name} can't be ordered: {'; '.join(reasons)}", 422
            )
    return rest


def preview(
    db: Session,
    user: User,
    avoid_allergens: Sequence[str] = (),
    max_total: int | None = None,
) -> PreviewOut:
    """`avoid_allergens` and `max_total` are limits the user stated in chat (a total above
    max_total needs the same second yes as one above ₹2,000)."""
    rest = _check_cart_is_orderable(db, user, avoid_allergens)
    cart = cart_svc.view(db, user)
    assert cart.eta_minutes is not None  # noqa: S101 - non-empty cart has an ETA
    high_value = needs_high_value_ack(cart.total, user.budget, max_total)
    p = OrderPreview(
        id="cnf_" + secrets.token_urlsafe(18),
        user_id=user.id,
        restaurant_id=rest.id,
        cart_hash=cart_svc.cart_hash(cart, user.address),
        items=[i.model_dump() for i in cart.items],
        total=cart.total,
        prep_minutes=max(i.prep_minutes for i in cart.items),
        eta_minutes=cart.eta_minutes,
        requires_high_value_ack=high_value,
        expires_at=_now() + PREVIEW_TTL,
    )
    db.add(p)
    db.commit()
    msg = f"Show this to the user and place the order only after they say yes. Total ₹{p.total}."
    if high_value:
        limit = f" or their ₹{max_total} limit" if max_total is not None else ""
        msg += (
            f" This is above ₹2,000, the user's ₹{user.budget} budget{limit}: ask them to "
            "confirm this amount explicitly, then pass acknowledge_high_value=true."
        )
    return PreviewOut(
        confirmation_id=p.id,
        expires_at=p.expires_at,
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        items=cart.items,
        total=p.total,
        eta_minutes=p.eta_minutes,
        deliver_to=user.address,
        requires_high_value_ack=high_value,
        message=msg,
    )


def place(db: Session, user: User, body: PlaceOrderIn) -> OrderOut:
    # Lock the preview row so two concurrent calls can't both use one id.
    p = db.scalars(
        select(OrderPreview)
        .where(OrderPreview.id == body.confirmation_id, OrderPreview.user_id == user.id)
        .with_for_update()
    ).first()
    # Same answer for "doesn't exist" and "someone else's": don't confirm other users' ids.
    if p is None:
        raise CommerceError(
            "invalid_confirmation", "Unknown confirmation id. Call preview_order first.", 400
        )
    if p.used_at is not None:
        raise CommerceError("confirmation_used", "This confirmation id was already used.")
    if p.expires_at <= _now():
        raise CommerceError(
            "confirmation_expired", "This confirmation id expired. Preview the order again."
        )
    _check_cart_is_orderable(db, user)
    if cart_svc.cart_hash(cart_svc.view(db, user), user.address) != p.cart_hash:
        raise CommerceError(
            "cart_changed",
            "The cart or delivery address changed after the preview. Preview it again and "
            "re-confirm.",
        )
    if p.requires_high_value_ack and not body.acknowledge_high_value:
        raise CommerceError(
            "high_value_needs_ack",
            f"₹{p.total} is above ₹2,000 or the user's budget. Ask the user to confirm this "
            "amount, then retry with acknowledge_high_value=true.",
        )

    now = _now()
    order = Order(
        id=uuid.uuid4(),
        user_id=user.id,
        restaurant_id=p.restaurant_id,
        confirmation_id=p.id,
        items=p.items,
        total=p.total,
        address=user.address,
        lat=user.lat,
        lng=user.lng,
        prep_minutes=p.prep_minutes,
        eta_minutes=p.eta_minutes,
        placed_at=now,
    )
    p.used_at = now
    db.add(order)
    db.execute(delete(CartItem).where(CartItem.user_id == user.id))
    db.commit()
    return _out(db, order)


# ---- simulator ---------------------------------------------------------------------------


def _milestones(o: Order) -> list[tuple[OrderStatus, float]]:
    """Minutes after placing at which each status starts (before SIM_SPEED scaling)."""
    out_at = 2 + o.prep_minutes
    return [
        ("PLACED", 0),
        ("ACCEPTED", 1),
        ("PREPARING", 2),
        ("OUT_FOR_DELIVERY", out_at),
        ("DELIVERED", max(o.eta_minutes, out_at + 1)),
    ]


def status_of(o: Order, now: datetime) -> tuple[OrderStatus, list[TimelineEntry]]:
    speed = get_settings().sim_speed
    if o.cancelled_at is not None:
        elapsed = (o.cancelled_at - o.placed_at).total_seconds() / 60 * speed
    else:
        elapsed = (now - o.placed_at).total_seconds() / 60 * speed
    timeline = [
        TimelineEntry(status=s, at=o.placed_at + timedelta(minutes=m / speed))
        for s, m in _milestones(o)
        if m <= elapsed
    ]
    if o.cancelled_at is not None:
        timeline.append(TimelineEntry(status="CANCELLED", at=o.cancelled_at))
    return timeline[-1].status, timeline


def _out(db: Session, o: Order) -> OrderOut:
    now = _now()
    status, timeline = status_of(o, now)
    rest = db.get(Restaurant, o.restaurant_id)
    delivered_at = o.placed_at + timedelta(minutes=_milestones(o)[-1][1] / get_settings().sim_speed)
    remaining = 0 if status in ("DELIVERED", "CANCELLED") else (delivered_at - now).total_seconds()
    return OrderOut(
        id=o.id,
        status=status,
        restaurant_id=o.restaurant_id,
        restaurant_name=rest.name if rest else o.restaurant_id,
        items=[CartLine(**i) for i in o.items],
        total=o.total,
        deliver_to=o.address,
        placed_at=o.placed_at,
        estimated_delivery_at=delivered_at,
        eta_minutes_remaining=max(0, round(remaining / 60)),
        cancellable=status in CANCELLABLE,
        timeline=timeline,
    )


def _own_order(db: Session, user: User, order_id: str, lock: bool = False) -> Order:
    try:
        oid = uuid.UUID(order_id)
    except ValueError:
        raise not_found("order") from None
    q = select(Order).where(Order.id == oid, Order.user_id == user.id)
    o = db.scalars(q.with_for_update() if lock else q).first()
    if o is None:  # also for other users' orders: 404, not 403
        raise not_found("order")
    return o


def track(db: Session, user: User, order_id: str) -> OrderOut:
    return _out(db, _own_order(db, user, order_id))


def list_orders(db: Session, user: User, limit: int = 10) -> list[OrderOut]:
    q = select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc()).limit(limit)
    return [_out(db, o) for o in db.scalars(q)]


def usual(db: Session, user: User, avoid_allergens: Sequence[str] = ()) -> UsualOut:
    """What this user orders most, checked against today's menu, prices and profile."""
    q = (
        select(Order)
        .join(Restaurant, Restaurant.id == Order.restaurant_id)
        .where(
            Order.user_id == user.id,
            Order.cancelled_at.is_(None),
            Restaurant.city == user.city,  # only places that deliver to them now
        )
        .order_by(Order.placed_at.desc())
        .limit(50)
    )
    past = list(db.scalars(q))
    if not past:
        raise CommerceError("not_found", f"No past orders in {user.city} yet", 404)
    # most_common keeps first-seen order on ties, so the most recent restaurant wins
    rest_id, times = Counter(o.restaurant_id for o in past).most_common(1)[0]
    rest = db.get(Restaurant, rest_id)
    assert rest is not None  # noqa: S101 - FK guarantees it
    baskets = [{i["dish_id"]: i for i in o.items} for o in past if o.restaurant_id == rest_id]
    counts = Counter(dish_id for b in baskets for dish_id in b)
    # dishes in more than half of those orders; if there's no such habit, the last order
    ids = [d for d, n in counts.items() if n * 2 > times] or list(baskets[0])

    avoid = avoided(user, avoid_allergens)
    items = []
    for dish_id in ids:
        last = next(b[dish_id] for b in baskets if dish_id in b)
        dish = db.get(Dish, dish_id)
        reasons = dish_violations(user.diet, avoid, dish) if dish else ["no longer on the menu"]
        items.append(
            UsualItem(
                dish_id=dish_id,
                name=dish.name if dish else last["name"],
                quantity=last["quantity"],
                price=dish.price if dish else last["unit_price"],
                available=not reasons,
                reason="; ".join(reasons) or None,
            )
        )
    ready = [i for i in items if i.available]
    return UsualOut(
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        times_ordered=times,
        items=items,
        total=sum(i.price * i.quantity for i in ready),
        can_reorder=accepts_orders(rest) and bool(ready),
    )


def watch(db: Session, user: User, order_id: str) -> tuple[OrderOut, float | None]:
    """The order, and the seconds until its next status (None: delivered or cancelled)."""
    o = _own_order(db, user, order_id)
    out = _out(db, o)
    if out.status in ("DELIVERED", "CANCELLED"):
        return out, None
    minutes = _milestones(o)[len(out.timeline)][1] / get_settings().sim_speed
    return out, max(0.0, (o.placed_at + timedelta(minutes=minutes) - _now()).total_seconds())


def cancel(db: Session, user: User, order_id: str) -> OrderOut:
    o = _own_order(db, user, order_id, lock=True)
    status, _ = status_of(o, _now())
    if status not in CANCELLABLE:
        raise CommerceError(
            "not_cancellable", f"The order is {status} and can no longer be cancelled."
        )
    o.cancelled_at = _now()
    db.commit()
    return _out(db, o)
