"""Calories and protein per dish, for the analysis page.

The dataset has no nutrition data: Gemini estimated a typical serving of each dish once
(scripts/estimate_nutrition.py). Show these as estimates; never use them for diet or allergies.
"""

import json
from collections import Counter
from pathlib import Path

from app.commerce_schemas import NutritionOut

ESTIMATES_FILE = Path(__file__).with_name("nutrition.json")
ESTIMATES: dict[str, dict[str, int]] = (
    json.loads(ESTIMATES_FILE.read_text(encoding="utf-8")) if ESTIMATES_FILE.exists() else {}
)


def nutrition(plates: Counter[str]) -> NutritionOut | None:
    """Totals for these plates; None if there is no estimate for any of them."""
    # shortcut: "(Large)" or "(Combo)" counts as one serving; the dataset gives no sizes
    known: Counter[str] = Counter()
    for name, n in plates.items():
        kind = name.split(" (")[0]
        if kind in ESTIMATES:
            known[kind] += n
    if not known:
        return None
    count = known.total()
    calories = sum(ESTIMATES[k]["kcal"] * n for k, n in known.items())
    protein = sum(ESTIMATES[k]["protein_g"] * n for k, n in known.items())
    return NutritionOut(
        calories=calories,
        protein_g=protein,
        calories_per_plate=round(calories / count),
        protein_g_per_plate=round(protein / count),
        most_protein=max(known, key=lambda k: ESTIMATES[k]["protein_g"]),
    )
