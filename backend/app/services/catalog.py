"""Search and menus. Profile diet/allergens are always applied; callers can only add to them."""

from collections.abc import Sequence
from statistics import median

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.commerce_schemas import DishOut, MenuOut, RestaurantOut, SearchHit, SearchIn, SearchOut
from app.models import Dish, Restaurant, User
from app.services.errors import not_found
from app.services.geo import distance_km, eta_minutes
from app.services.guardrails import dish_violations


def restaurant_out(r: Restaurant, user: User) -> RestaurantOut:
    return RestaurantOut(
        id=r.id,
        name=r.name,
        city=r.city,
        cuisine=r.cuisine,
        rating=r.rating,
        price_band=r.price_band,
        is_open=r.is_open,
        open_hours=r.open_hours,
        distance_km=round(distance_km(user.lat, user.lng, r.lat, r.lng), 1),
        description_untrusted=r.description,
    )


def dish_out(d: Dish, km: float) -> DishOut:
    return DishOut(
        id=d.id,
        restaurant_id=d.restaurant_id,
        name=d.name,
        veg_type=d.veg_type,
        jain_friendly=d.jain_friendly,
        spice_level=d.spice_level,
        allergens=d.allergens,
        price=d.price,
        prep_minutes=d.prep_minutes,
        rating=d.rating,
        eta_minutes=eta_minutes(d.prep_minutes, km),
    )


def avoided(user: User, extra: Sequence[str]) -> list[str]:
    return sorted(set(user.allergens) | set(extra))


def search(db: Session, user: User, f: SearchIn) -> SearchOut:
    # Delivery goes to the user's address, so only their city's open restaurants qualify.
    q = (
        select(Dish, Restaurant)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(Restaurant.city == user.city, Restaurant.is_open.is_(True))
    )
    if f.cuisine:
        q = q.where(Restaurant.cuisine.ilike(f.cuisine))
    if f.query:
        like = f"%{f.query}%"
        q = q.where(
            or_(Dish.name.ilike(like), Restaurant.cuisine.ilike(like), Restaurant.name.ilike(like))
        )
    if f.veg_only:
        q = q.where(Dish.veg_type == "veg")
    if f.max_price is not None:
        q = q.where(Dish.price <= f.max_price)
    if f.min_rating is not None:
        q = q.where(Restaurant.rating >= f.min_rating)
    if f.min_spice is not None:
        q = q.where(Dish.spice_level >= f.min_spice)
    if f.max_spice is not None:
        q = q.where(Dish.spice_level <= f.max_spice)

    avoid = avoided(user, f.avoid_allergens)
    by_rest: dict[str, tuple[Restaurant, list[DishOut]]] = {}
    km_cache: dict[str, float] = {}
    for dish, rest in db.execute(q):
        if dish_violations(user.diet, avoid, dish):
            continue
        km = km_cache.setdefault(rest.id, distance_km(user.lat, user.lng, rest.lat, rest.lng))
        out = dish_out(dish, km)
        if f.max_eta_minutes is not None and out.eta_minutes > f.max_eta_minutes:
            continue
        by_rest.setdefault(rest.id, (rest, []))[1].append(out)

    def rank(item: tuple[Restaurant, list[DishOut]]) -> tuple[float, float]:
        rest, dishes = item
        return (-max(d.rating for d in dishes), median(d.eta_minutes for d in dishes))

    hits = [
        SearchHit(
            restaurant=restaurant_out(rest, user),
            matching_dishes=sorted(dishes, key=lambda d: -d.rating)[:3],
            match_count=len(dishes),
        )
        for rest, dishes in sorted(by_rest.values(), key=rank)[: f.limit]
    ]
    return SearchOut(
        results=hits,
        applied_profile={"diet": user.diet, "avoid_allergens": avoid, "city": user.city},
    )


def menu(
    db: Session, user: User, restaurant_id: str, max_eta_minutes: int | None = None
) -> MenuOut:
    rest = db.get(Restaurant, restaurant_id)
    if rest is None:
        raise not_found("restaurant")
    km = distance_km(user.lat, user.lng, rest.lat, rest.lng)
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == rest.id).order_by(Dish.id)).all()
    safe = [d for d in dishes if not dish_violations(user.diet, user.allergens, d)]
    shown = [dish_out(d, km) for d in safe]
    if max_eta_minutes is not None:
        shown = [d for d in shown if d.eta_minutes <= max_eta_minutes]
    return MenuOut(
        restaurant=restaurant_out(rest, user),
        dishes=shown,
        hidden_for_your_profile=len(dishes) - len(safe),
    )
