"""The user's single active cart. All writes re-check the guardrails."""

import hashlib
import json

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.commerce_schemas import AddToCartIn, CartLine, CartOut, SetQuantityIn
from app.models import CartItem, Dish, Restaurant, User
from app.services.catalog import avoided
from app.services.errors import CommerceError, not_found
from app.services.geo import distance_km, eta_minutes
from app.services.guardrails import (
    MAX_CART_LINES,
    MAX_QTY_PER_DISH,
    accepts_orders,
    dish_violations,
)


def _rows(db: Session, user: User) -> list[tuple[CartItem, Dish]]:
    q = (
        select(CartItem, Dish)
        .join(Dish, Dish.id == CartItem.dish_id)
        .where(CartItem.user_id == user.id)
        .order_by(CartItem.added_at, CartItem.dish_id)
    )
    return [(item, dish) for item, dish in db.execute(q)]


def _line(item: CartItem, d: Dish) -> CartLine:
    return CartLine(
        dish_id=d.id,
        name=d.name,
        quantity=item.quantity,
        unit_price=d.price,
        line_total=d.price * item.quantity,
        veg_type=d.veg_type,
        spice_level=d.spice_level,
        allergens=d.allergens,
        prep_minutes=d.prep_minutes,
    )


def view(db: Session, user: User) -> CartOut:
    rows = _rows(db, user)
    if not rows:
        return CartOut(
            restaurant_id=None,
            restaurant_name=None,
            restaurant_open=None,
            items=[],
            item_count=0,
            total=0,
            eta_minutes=None,
        )
    rest = db.get(Restaurant, rows[0][1].restaurant_id)
    assert rest is not None  # noqa: S101 - FK guarantees it
    lines = [_line(i, d) for i, d in rows]
    km = distance_km(user.lat, user.lng, rest.lat, rest.lng)
    return CartOut(
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        restaurant_open=rest.is_open,
        items=lines,
        item_count=sum(line.quantity for line in lines),
        total=sum(line.line_total for line in lines),
        # the order is ready when its slowest dish is
        eta_minutes=eta_minutes(max(line.prep_minutes for line in lines), km),
    )


def cart_hash(cart: CartOut, address: str) -> str:
    """Fingerprint of exactly what would be ordered (dishes, quantities, prices) and where to."""
    payload = [
        cart.restaurant_id,
        [(i.dish_id, i.quantity, i.unit_price) for i in cart.items],
        address,
    ]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def add(db: Session, user: User, body: AddToCartIn) -> CartOut:
    dish = db.get(Dish, body.dish_id)
    if dish is None:
        raise not_found("dish")
    rest = db.get(Restaurant, dish.restaurant_id)
    assert rest is not None  # noqa: S101 - FK guarantees it
    if not accepts_orders(rest):
        raise CommerceError("restaurant_closed", f"{rest.name} is closed and can't take orders")
    if rest.city != user.city:
        raise CommerceError("out_of_area", f"{rest.name} doesn't deliver to {user.city}")
    reasons = dish_violations(user.diet, avoided(user, body.avoid_allergens), dish)
    if reasons:
        raise CommerceError("unsafe_dish", f"Can't add {dish.name}: {'; '.join(reasons)}", 422)

    rows = _rows(db, user)
    other = {d.restaurant_id for _, d in rows} - {rest.id}
    if other:
        if not body.replace_cart:
            raise CommerceError(
                "cart_has_other_restaurant",
                "Your cart has dishes from another restaurant. Clear it first "
                "(or pass replace_cart=true).",
            )
        db.execute(delete(CartItem).where(CartItem.user_id == user.id))
        rows = []

    existing = next((i for i, d in rows if d.id == dish.id), None)
    if existing is not None:
        if existing.quantity + body.quantity > MAX_QTY_PER_DISH:
            raise CommerceError(
                "quantity_limit",
                f"At most {MAX_QTY_PER_DISH} of one dish; the cart already has {existing.quantity}",
                422,
            )
        existing.quantity += body.quantity
    else:
        if len(rows) >= MAX_CART_LINES:
            raise CommerceError("cart_full", f"A cart can hold at most {MAX_CART_LINES} dishes")
        db.add(CartItem(user_id=user.id, dish_id=dish.id, quantity=body.quantity))
    db.commit()
    return view(db, user)


def set_quantity(db: Session, user: User, body: SetQuantityIn) -> CartOut:
    item = db.get(CartItem, (user.id, body.dish_id))
    if item is None:
        raise not_found("dish in your cart")
    if body.quantity == 0:
        db.delete(item)
    else:
        item.quantity = body.quantity
    db.commit()
    return view(db, user)


def clear(db: Session, user: User) -> CartOut:
    db.execute(delete(CartItem).where(CartItem.user_id == user.id))
    db.commit()
    return view(db, user)
