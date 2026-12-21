"""Safety rules enforced in code. The agent's prompt is not trusted to enforce any of these.

Every path that puts food in front of a user (search, menu, add to cart, preview, place)
goes through `dish_violations`, so there is one definition of "safe for this user".
"""

from collections.abc import Iterable
from typing import Protocol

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


def needs_high_value_ack(total: int, budget: int) -> bool:
    """Above ₹2,000, or above the user's own budget, the user must confirm again."""
    return total > HIGH_VALUE_THRESHOLD or total > budget
