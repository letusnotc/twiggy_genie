"""Ask Gemini once for calories and protein of every dish, and save them for the analysis page.

Only needed when the dataset gets new dishes. Costs one Gemini call:
    uv run python -m scripts.estimate_nutrition
"""

import json
from pathlib import Path

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from app.config import get_settings
from app.services.nutrition import ESTIMATES_FILE

DISHES = Path(__file__).parents[2] / "data" / "twiggy_genie_v1" / "dishes.json"

PROMPT = """\
For each Indian restaurant dish below, estimate the calories (kcal) and protein (grams) of one
typical restaurant serving for one person. Use realistic averages. Return every dish exactly
once, with its name unchanged.

"""


class Estimate(BaseModel):
    dish: str
    kcal: int = Field(ge=50, le=1500)
    protein_g: int = Field(ge=0, le=100)


def main() -> None:
    rows = json.loads(DISHES.read_text(encoding="utf-8"))
    kinds = sorted({row["name"].split(" (")[0] for row in rows})
    s = get_settings()
    client = genai.Client(api_key=s.gemini_api_key)  # a temporary would close before the call
    r = client.models.generate_content(
        model=s.gemini_model,
        contents=PROMPT + "\n".join(kinds),
        config=types.GenerateContentConfig(
            response_mime_type="application/json", response_schema=list[Estimate]
        ),
    )
    found = [Estimate.model_validate(e) for e in json.loads(r.text or "[]")]
    table = {e.dish: {"kcal": e.kcal, "protein_g": e.protein_g} for e in found}
    if sorted(table) != kinds:
        raise SystemExit(f"Gemini's list doesn't match: {sorted(set(kinds) ^ set(table))}")
    ESTIMATES_FILE.write_text(json.dumps(table, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    u = r.usage_metadata
    print(f"saved {len(table)} dishes", u and (u.prompt_token_count, u.total_token_count))


if __name__ == "__main__":
    main()
