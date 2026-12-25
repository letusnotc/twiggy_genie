"""Time-of-day suggestions and the analysis page."""

import json
from collections import Counter
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.agent import llm as llm_module
from app.models import Dish, Order, User
from app.services.meals import local_now, meal_at
from app.services.nutrition import ESTIMATES, nutrition
from tests.test_agent import FakeLLM, say
from tests.test_commerce import H, _order, dishes, user


@pytest.mark.parametrize(
    ("hour", "meal"),
    [(4, "late-night"), (5, "breakfast"), (11, "lunch"), (16, "snacks"), (19, "dinner")]
    + [(23, "late-night"), (0, "late-night")],
)
def test_meal_at(hour: int, meal: str) -> None:
    assert meal_at(hour) == meal


def test_unknown_time_zones_fall_back_to_india() -> None:
    assert str(local_now("America/New_York").tzinfo) == "America/New_York"
    for bad in (None, "", "Mars/Base", "../../etc/passwd", "America"):
        offset = local_now(bad).utcoffset()
        assert offset is not None and offset.total_seconds() == 5.5 * 3600


def test_suggestions_follow_the_users_clock_and_profile(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = user(client, diet="veg", allergens=["gluten"], budget=300)
    fixed = datetime(2026, 12, 25, 3, 0, tzinfo=UTC)  # 08:30 in India, 22:00 the day before in NY

    class Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> Any:
            return fixed.astimezone(tz)

    monkeypatch.setattr("app.services.meals.datetime", Clock)
    india = client.get("/api/suggestions?time_zone=Asia/Kolkata", headers=h).json()
    new_york = client.get("/api/suggestions?time_zone=America/New_York", headers=h).json()
    assert (india["meal"], new_york["meal"]) == ("breakfast", "dinner")
    assert len(india["dishes"]) == 6 and india["dishes"] != new_york["dishes"]
    for d in india["dishes"] + new_york["dishes"]:
        assert d["veg_type"] == "veg" and "gluten" not in d["allergens"]
        assert d["price"] <= 300
    assert client.get("/api/suggestions").status_code == 401


def test_nutrition_counts_every_plate_and_size() -> None:
    dosa, butter = ESTIMATES["Masala Dosa"], ESTIMATES["Butter Chicken"]
    n = nutrition(Counter({"Masala Dosa": 1, "Masala Dosa (Large)": 2, "Butter Chicken": 1}))
    assert n is not None
    assert n.calories == 3 * dosa["kcal"] + butter["kcal"]
    assert n.protein_g == 3 * dosa["protein_g"] + butter["protein_g"]
    assert n.calories_per_plate == round(n.calories / 4)
    assert n.protein_g_per_plate == round(n.protein_g / 4)
    assert n.most_protein == "Butter Chicken"
    assert nutrition(Counter({"Not on any menu": 1})) is None


def test_every_dish_has_a_nutrition_estimate(engine: Engine) -> None:
    with Session(engine) as db:
        kinds = {name.split(" (")[0] for name in db.scalars(select(Dish.name).distinct())}
    assert kinds == set(ESTIMATES)


def _history(client: TestClient, engine: Engine, h: H) -> None:
    ds = dishes(engine)
    a = ds[0]
    other = next(d for d in ds if d.restaurant_id != a.restaurant_id)
    ids = [_order(client, h, a.id)["id"], _order(client, h, a.id)["id"]]
    ids.append(_order(client, h, other.id)["id"])
    cancelled = _order(client, h, other.id)["id"]
    client.post(f"/api/orders/{cancelled}/cancel", headers=h)
    with Session(engine) as db:  # a Friday, 20:30 in India
        at = datetime(2026, 12, 18, 15, 0, tzinfo=UTC)
        db.execute(update(Order).where(Order.id.in_(ids)).values(placed_at=at))
        db.commit()


def test_insights_come_from_the_users_own_orders(client: TestClient, engine: Engine) -> None:
    h = user(client)
    assert client.get("/api/insights", headers=h).status_code == 404
    _history(client, engine, h)
    ds = dishes(engine)
    a = ds[0]
    b = next(d for d in ds if d.restaurant_id != a.restaurant_id)
    r = client.get("/api/insights?time_zone=Asia/Kolkata", headers=h).json()
    assert (r["orders"], r["spent"]) == (3, 2 * a.price + b.price)  # not the cancelled one
    assert r["restaurants"][0]["count"] == 2 and r["dishes"][0] == {"name": a.name, "count": 2}
    assert (r["meals"], r["weekday"]) == ([{"name": "dinner", "count": 3}], "Friday")
    abroad = client.get("/api/insights?time_zone=Asia/Tokyo", headers=h).json()
    assert (abroad["meals"][0]["name"], abroad["weekday"]) == ("late-night", "Saturday")
    assert client.get("/api/insights", headers=user(client)).status_code == 404


def _reply(dish_id: str) -> Any:
    text = {"personality": "The Dosa Boss", "about": "a", "pattern": "p", "tip": "t"}
    return say(json.dumps(text | {"try_dish_id": dish_id, "try_why": "w"}))


def test_story_is_private_safe_and_written_once(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = user(client)
    _history(client, engine, h)
    me = client.get("/api/me", headers=h).json()
    with Session(engine) as db:  # now vegetarian, with details that must not reach the model
        db.execute(
            update(User).where(User.id == me["id"]).values(diet="veg", address="7 Secret St")
        )
        db.commit()
    offered: list[dict[str, Any]] = []

    def pick_first(contents: Any) -> Any:
        sent = contents[0].parts[0].text
        assert "Secret" not in sent and me["id"] not in sent and "calories" not in sent
        offered.extend(json.loads(sent)["not_tried"])
        return _reply(offered[0]["id"])

    llm = FakeLLM(pick_first, pick_first)  # one scripted reply per history
    monkeypatch.setattr(llm_module, "get_llm", lambda: llm)
    s = client.post("/api/insights/story", headers=h).json()
    assert s["personality"] == "The Dosa Boss" and s["try_next"]["dish"]["veg_type"] == "veg"
    assert client.post("/api/insights/story", headers=h).json() == s  # no second model call
    assert len(llm.steps) == 1

    ordered = offered[:4]  # more than the three dishes the page lists
    for d in ordered:
        _order(client, h, d["id"])
    offered.clear()
    client.post("/api/insights/story", headers=h)  # new orders: written again
    assert offered and not {d["name"] for d in ordered} & {d["name"] for d in offered}


def test_story_survives_bad_model_replies(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = user(client)
    _history(client, engine, h)
    llm = FakeLLM(say("not json"), _reply("D-made-up"))
    monkeypatch.setattr(llm_module, "get_llm", lambda: llm)
    r = client.post("/api/insights/story", headers=h)
    assert r.status_code == 503 and r.json()["error"] == "genie_unavailable"
    ok = client.post("/api/insights/story", headers=h).json()  # a failure isn't remembered
    assert ok["try_next"] is None  # a dish we never offered is not shown
