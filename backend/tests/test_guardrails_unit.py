from dataclasses import dataclass, field

import pytest

from app.services.geo import distance_km, eta_minutes, travel_minutes
from app.services.guardrails import dish_violations, needs_high_value_ack


@dataclass
class D:
    veg_type: str
    jain_friendly: bool = False
    allergens: list[str] = field(default_factory=list)


@pytest.mark.parametrize(
    ("diet", "dish", "ok"),
    [
        ("veg", D("veg"), True),
        ("veg", D("egg"), False),
        ("veg", D("nonveg"), False),
        ("eggetarian", D("egg"), True),
        ("eggetarian", D("nonveg"), False),
        ("jain", D("veg", jain_friendly=True), True),
        ("jain", D("veg", jain_friendly=False), False),
        ("jain", D("egg", jain_friendly=True), False),
        ("nonveg", D("nonveg"), True),
        ("keto", D("veg"), False),  # unknown diet fails closed
    ],
)
def test_diet_rules(diet: str, dish: D, ok: bool) -> None:
    assert (dish_violations(diet, [], dish) == []) is ok


def test_allergen_clash_reported() -> None:
    reasons = dish_violations("nonveg", ["peanut", "soy"], D("veg", allergens=["soy", "gluten"]))
    assert reasons == ["contains allergen(s) you avoid: soy"]
    assert dish_violations("nonveg", ["peanut"], D("veg", allergens=["gluten"])) == []


def test_diet_and_allergen_both_reported() -> None:
    assert len(dish_violations("veg", ["shellfish"], D("nonveg", allergens=["shellfish"]))) == 2


@pytest.mark.parametrize(
    ("total", "budget", "ack"),
    [(2000, 5000, False), (2001, 5000, True), (450, 500, False), (501, 500, True)],
)
def test_high_value(total: int, budget: int, ack: bool) -> None:
    assert needs_high_value_ack(total, budget) is ack


def test_eta() -> None:
    assert distance_km(12.97, 77.59, 12.97, 77.59) == 0
    km = distance_km(12.9716, 77.5946, 13.0422, 77.6136)  # Bengaluru centre -> R001
    assert 7.5 < km < 8.5
    assert travel_minutes(0) == 5
    assert eta_minutes(10, km) == 10 + travel_minutes(km)
    assert travel_minutes(10) == 35  # 10 km at 20 km/h = 30 min + 5 handling
