"""Search and menus. Profile diet/allergens are always applied; callers can only add to them."""

import difflib
import re
from collections.abc import Sequence
from statistics import median

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.commerce_schemas import DishOut, MenuOut, RestaurantOut, SearchHit, SearchIn, SearchOut
from app.models import Dish, Restaurant, User
from app.services.errors import not_found
from app.services.geo import distance_km, eta_minutes
from app.services.guardrails import accepts_orders, dish_violations, open_now


def restaurant_out(r: Restaurant, user: User) -> RestaurantOut:
    return RestaurantOut(
        id=r.id,
        name=r.name,
        city=r.city,
        cuisine=r.cuisine,
        rating=r.rating,
        price_band=r.price_band,
        is_open=accepts_orders(r),
        open_hours=r.open_hours,
        open_now=r.is_open and open_now(r.open_hours),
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


# Words that describe a request rather than name food: never reported as "not found".
_FILLER = {
    "and", "with", "for", "the", "some", "something", "food", "dish", "dishes", "order",
    "want", "please", "under", "spicy", "mild", "light", "hot", "veg", "nonveg", "khana",
    "mujhe", "aur", "chahiye", "hai", "kuch", "khaana", "khaani", "karo", "batao", "mangwao", "bhi",
    "one", "two", "plate", "quantity",
}  # fmt: skip


def _vocab(db: Session) -> set[str]:
    texts = [*db.scalars(select(Dish.name).distinct()), *db.scalars(select(Restaurant.cuisine))]
    texts += db.scalars(select(Restaurant.name)).all()
    return {w for t in texts for w in re.findall(r"[a-z]+", t.lower()) if len(w) >= 3}


def _query_terms(db: Session, query: str) -> tuple[list[str], list[str]]:
    """Split a query into words we can search for (typos corrected) and words nothing matches."""
    vocab = _vocab(db)
    terms: list[str] = []
    unmatched: list[str] = []
    for w in re.findall(r"[a-z]+", query.lower()):
        if len(w) < 3 or w in _FILLER:
            continue
        if w in vocab or (len(w) >= 4 and any(v.startswith(w) for v in vocab)):
            terms.append(w)
        elif close := difflib.get_close_matches(w, vocab, n=1, cutoff=0.8):
            terms.append(close[0])  # "panner" -> "paneer"
        else:
            unmatched.append(w)
    return terms, unmatched


def _hits(dish: Dish, rest: Restaurant, terms: list[str]) -> int:
    text = f"{dish.name} {rest.cuisine} {rest.name}".lower()
    return sum(t in text for t in terms)


def search(db: Session, user: User, f: SearchIn) -> SearchOut:
    # Delivery goes to the user's address, so only their city's open restaurants qualify.
    q = (
        select(Dish, Restaurant)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(Restaurant.city == user.city, Restaurant.is_open.is_(True))
    )
    if f.cuisine:
        q = q.where(Restaurant.cuisine.ilike(f.cuisine))
    terms: list[str] = []
    unmatched: list[str] = []
    if f.query:
        terms, unmatched = _query_terms(db, f.query)
        if not terms:  # nothing in the query names any dish, cuisine or restaurant we have
            return SearchOut(
                results=[],
                applied_profile=_applied(user, f),
                unmatched_terms=unmatched,
            )
        q = q.where(
            or_(
                *(
                    col.ilike(f"%{t}%")
                    for t in terms
                    for col in (Dish.name, Restaurant.cuisine, Restaurant.name)
                )
            )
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
    rows = [(d, r) for d, r in db.execute(q) if accepts_orders(r)]
    if len(terms) > 1:  # "chilli paneer": keep dishes matching the most words
        best = max((_hits(d, r, terms) for d, r in rows), default=0)
        rows = [(d, r) for d, r in rows if _hits(d, r, terms) == best]
    by_rest: dict[str, tuple[Restaurant, list[DishOut]]] = {}
    km_cache: dict[str, float] = {}
    for dish, rest in rows:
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
    return SearchOut(results=hits, applied_profile=_applied(user, f), unmatched_terms=unmatched)


def _applied(user: User, f: SearchIn) -> dict[str, object]:
    return {
        "diet": user.diet,
        "avoid_allergens": avoided(user, f.avoid_allergens),
        "city": user.city,
    }


def menu(
    db: Session,
    user: User,
    restaurant_id: str,
    max_eta_minutes: int | None = None,
    avoid_allergens: Sequence[str] = (),
) -> MenuOut:
    rest = db.get(Restaurant, restaurant_id)
    if rest is None:
        raise not_found("restaurant")
    km = distance_km(user.lat, user.lng, rest.lat, rest.lng)
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == rest.id).order_by(Dish.id)).all()
    avoid = avoided(user, avoid_allergens)
    safe = [d for d in dishes if not dish_violations(user.diet, avoid, d)]
    shown = [dish_out(d, km) for d in safe]
    if max_eta_minutes is not None:
        shown = [d for d in shown if d.eta_minutes <= max_eta_minutes]
    return MenuOut(
        restaurant=restaurant_out(rest, user),
        dishes=shown,
        hidden_for_your_profile=len(dishes) - len(safe),
    )
