"""Load restaurants and dishes from data/twiggy_genie_v1 into the database.

Idempotent: rows are upserted by their original ids (R001, D0001), so it is safe to re-run.
Usage: uv run python -m scripts.seed
"""

import json
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, func, select
from sqlalchemy.dialects.postgresql import insert

from app.config import get_settings
from app.db import make_engine
from app.models import Dish, Restaurant

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "twiggy_genie_v1"


def _load(name: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = json.loads((DATA_DIR / name).read_text(encoding="utf-8"))
    return rows


def _upsert(
    engine: Engine, model: type[Restaurant] | type[Dish], rows: list[dict[str, Any]]
) -> None:
    cols = {c.name for c in model.__table__.columns}
    rows = [{k: v for k, v in r.items() if k in cols} for r in rows]
    stmt = insert(model).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["id"], set_={c: stmt.excluded[c] for c in cols if c != "id"}
    )
    with engine.begin() as conn:
        conn.execute(stmt)


def seed(engine: Engine) -> tuple[int, int]:
    restaurants, dishes = _load("restaurants.json"), _load("dishes.json")
    # Normalize allergen vocabulary the same way user input is normalized.
    for d in dishes:
        d["allergens"] = sorted({a.strip().lower() for a in d["allergens"]})
    _upsert(engine, Restaurant, restaurants)
    _upsert(engine, Dish, dishes)
    with engine.connect() as conn:
        n_r = conn.scalar(select(func.count()).select_from(Restaurant)) or 0
        n_d = conn.scalar(select(func.count()).select_from(Dish)) or 0
    return n_r, n_d


if __name__ == "__main__":
    s = get_settings()
    n_r, n_d = seed(make_engine(s.database_url_direct or s.database_url))
    print(f"seeded: {n_r} restaurants, {n_d} dishes")
