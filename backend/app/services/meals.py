"""What suits the user's time of day: breakfast in the morning, chaat at tea time."""

from collections.abc import Collection
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.commerce_schemas import Meal, PickOut, SuggestionsOut
from app.models import Dish, Restaurant, User
from app.services.catalog import dish_out
from app.services.geo import distance_km
from app.services.guardrails import IST, accepts_orders, dish_violations

# Words from the dataset's dish names.
_FOOD: dict[Meal, tuple[str, ...]] = {
    "breakfast": ("dosa", "idli", "upma", "medu vada", "paratha"),
    "lunch": (
        "thali",
        "biryani",
        "rice",
        "salad",
        "bowl",
        "chole",
        "dal",
        "paneer",
        "dosa",
        "curry",
    ),
    "snacks": ("pav", "bhel", "puri", "dabeli", "chaat", "roll"),
    "dinner": (
        "paneer butter",
        "kadai",
        "dal",
        "butter chicken",
        "rogan",
        "chettinad",
        "khichdi",
        "biryani",
        "curry",
        "fish",
    ),
    "late-night": ("noodles", "fried rice", "roll", "gulab", "brownie", "rasmalai"),
}


def local_now(time_zone: str | None) -> datetime:
    """Now in the browser's time zone; India when it is missing or not a real zone."""
    try:
        return datetime.now(ZoneInfo(time_zone) if time_zone else IST)
    except (KeyError, ValueError, OSError):  # unknown name, bad path, a folder of zones
        return datetime.now(IST)


def meal_at(hour: int) -> Meal:
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 16:
        return "lunch"
    if 16 <= hour < 19:
        return "snacks"
    return "dinner" if 19 <= hour < 23 else "late-night"


def best_dishes(
    db: Session, user: User, n: int, meal: Meal | None = None, skip: Collection[str] = ()
) -> list[PickOut]:
    """Top-rated dishes this user can order now within budget, the meal's own first; no two alike.

    `skip` leaves out dish names (e.g. ones they already know).
    """
    rows = db.execute(
        select(Dish, Restaurant)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(Restaurant.city == user.city, Restaurant.is_open.is_(True))
        .where(Dish.price <= user.budget)
        .order_by(Dish.rating.desc(), Dish.id)
    )
    safe = [
        (d, r)
        for d, r in rows
        if accepts_orders(r) and not dish_violations(user.diet, user.allergens, d)
    ]
    words = _FOOD[meal] if meal else ()
    safe.sort(key=lambda row: not any(w in row[0].name.lower() for w in words))  # stable: by rating
    picks: dict[str, PickOut] = {}
    for d, r in safe:
        kind = d.name.split(" (")[0]  # "Masala Dosa (Large)" is still a masala dosa
        if kind in picks or kind in skip:
            continue
        out = dish_out(d, distance_km(user.lat, user.lng, r.lat, r.lng))
        picks[kind] = PickOut(**out.model_dump(), restaurant_name=r.name)
        if len(picks) == n:
            break
    return list(picks.values())


def suggestions(db: Session, user: User, time_zone: str | None) -> SuggestionsOut:
    meal = meal_at(local_now(time_zone).hour)
    return SuggestionsOut(meal=meal, dishes=best_dishes(db, user, 6, meal))
