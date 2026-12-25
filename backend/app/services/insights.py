"""Numbers for the analysis page, worked out from the user's own orders. No model involved."""

from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.commerce_schemas import Count, InsightsOut
from app.models import Order, Restaurant, User
from app.services.errors import CommerceError
from app.services.meals import local_now, meal_at
from app.services.nutrition import nutrition


def ordered_dishes(db: Session, user: User) -> set[str]:
    baskets = db.scalars(select(Order.items).where(Order.user_id == user.id))
    return {i["name"].split(" (")[0] for items in baskets for i in items}  # any size counts


def insights(db: Session, user: User, time_zone: str | None) -> InsightsOut:
    rows = db.execute(
        select(Order, Restaurant.name, Restaurant.cuisine)
        .join(Restaurant, Restaurant.id == Order.restaurant_id)
        .where(Order.user_id == user.id, Order.cancelled_at.is_(None))
        .order_by(Order.placed_at.desc())
    ).all()
    if not rows:
        raise CommerceError("not_found", "No orders to analyse yet", 404)
    orders = [o for o, _, _ in rows]
    items = [i for o in orders for i in o.items]
    plates = sum(i["quantity"] for i in items)
    zone = local_now(time_zone).tzinfo
    placed = [o.placed_at.astimezone(zone) for o in orders]
    dishes: Counter[str] = Counter()
    for i in items:
        dishes[i["name"]] += i["quantity"]

    def top(c: Counter[str], n: int) -> list[Count]:  # ties: the most recent first
        return [Count(name=name, count=count) for name, count in c.most_common(n)]

    spent = sum(o.total for o in orders)
    return InsightsOut(
        orders=len(orders),
        spent=spent,
        average=round(spent / len(orders)),
        first_order=placed[-1].date(),
        last_order_at=orders[0].placed_at,
        restaurants=top(Counter(name for _, name, _ in rows), 3),
        cuisines=top(Counter(cuisine for _, _, cuisine in rows), 3),
        dishes=top(dishes, 3),
        meals=top(Counter(meal_at(t.hour) for t in placed), 5),
        weekday=Counter(t.strftime("%A") for t in placed).most_common(1)[0][0],
        average_spice=round(sum(i["spice_level"] * i["quantity"] for i in items) / plates, 1),
        veg_percent=round(
            100 * sum(i["quantity"] for i in items if i["veg_type"] == "veg") / plates
        ),
        budget=user.budget,
        over_budget=sum(o.total > user.budget for o in orders),
        nutrition=nutrition(dishes),
    )
