"""Safety rules enforced in code. The agent's prompt is not trusted to enforce any of these.

Every path that puts food in front of a user (search, menu, add to cart, preview, place)
goes through `dish_violations`, so there is one definition of "safe for this user".
"""

from collections.abc import Iterable
from datetime import datetime, time, timedelta, timezone
from typing import Protocol

from app.config import get_settings

HIGH_VALUE_THRESHOLD = 2000  # rupees: above this, ordering needs an explicit second yes
MAX_QTY_PER_DISH = 20
MAX_CART_LINES = 20

# Which dish veg_types each diet may eat. Jain additionally needs jain_friendly.
_ALLOWED_VEG_TYPES = {
    "veg": {"veg"},
    "jain": {"veg"},
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}


class DishLike(Protocol):
    @property
    def veg_type(self) -> str: ...
    @property
    def jain_friendly(self) -> bool: ...
    @property
    def allergens(self) -> list[str]: ...


def dish_violations(diet: str, allergens: Iterable[str], dish: DishLike) -> list[str]:
    """Reasons this dish is unsafe for the user; empty list means safe.

    An unknown diet allows nothing: failing closed beats guessing.
    """
    reasons: list[str] = []
    if dish.veg_type not in _ALLOWED_VEG_TYPES.get(diet, set()):
        reasons.append(f"not suitable for a {diet} diet (dish is {dish.veg_type})")
    if diet == "jain" and not dish.jain_friendly:
        reasons.append("not Jain-friendly")
    clash = sorted(set(allergens) & set(dish.allergens))
    if clash:
        reasons.append(f"contains allergen(s) you avoid: {', '.join(clash)}")
    return reasons


def needs_high_value_ack(total: int, budget: int, max_total: int | None = None) -> bool:
    """Above ₹2,000, the profile budget, or a limit stated in chat: the user must confirm again."""
    over_chat_limit = max_total is not None and total > max_total
    return total > HIGH_VALUE_THRESHOLD or total > budget or over_chat_limit


IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving


def open_now(open_hours: str, now: datetime | None = None) -> bool:
    """Whether "HH:MM-HH:MM" (IST) covers now; spans past midnight like "18:00-02:00" work.

    Unparseable hours count as open: the is_open flag stays the hard rule.
    """
    try:
        start_s, end_s = open_hours.split("-")
        start, end = time.fromisoformat(start_s.strip()), time.fromisoformat(end_s.strip())
    except ValueError:
        return True
    t = (now or datetime.now(IST)).astimezone(IST).time()
    return start <= t < end if start < end else t >= start or t < end


class RestaurantLike(Protocol):
    @property
    def is_open(self) -> bool: ...
    @property
    def open_hours(self) -> str: ...


def accepts_orders(r: RestaurantLike) -> bool:
    """is_open is always enforced; open_hours only when ENFORCE_OPEN_HOURS is on."""
    return r.is_open and (not get_settings().enforce_open_hours or open_now(r.open_hours))
