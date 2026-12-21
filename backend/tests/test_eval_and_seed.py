from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.models import Dish, Restaurant
from scripts.seed import seed


def test_eval_token_creates_fresh_user_with_profile(client: TestClient) -> None:
    profile = {
        "diet": "jain",
        "allergens": ["peanuts", "Shellfish"],
        "city": "Mumbai",
        "budget": 300,
    }
    t1 = client.post("/api/eval/token", json=profile)
    t2 = client.post("/api/eval/token", json=profile)
    assert t1.status_code == 200, t1.text
    assert set(t1.json()) == {"token"}
    me1 = client.get("/api/me", headers={"Authorization": f"Bearer {t1.json()['token']}"}).json()
    me2 = client.get("/api/me", headers={"Authorization": f"Bearer {t2.json()['token']}"}).json()
    assert me1["id"] != me2["id"]  # fresh user each time
    assert me1["diet"] == "jain"
    assert me1["allergens"] == ["peanut", "shellfish"]
    assert me1["city"] == "Mumbai" and me1["budget"] == 300


def test_eval_token_validates_profile(client: TestClient) -> None:
    assert client.post("/api/eval/token", json={"diet": "nonveg"}).status_code == 200  # defaults
    for bad in [
        {},
        {"diet": "keto"},
        {"diet": "veg", "budget": -1},
        {"diet": "veg", "city": "Paris"},
    ]:
        assert client.post("/api/eval/token", json=bad).status_code == 422


def test_eval_token_cannot_edit_profile(client: TestClient) -> None:
    token = client.post("/api/eval/token", json={"diet": "veg"}).json()["token"]
    r = client.patch(
        "/api/me", headers={"Authorization": f"Bearer {token}"}, json={"diet": "nonveg"}
    )
    assert r.status_code == 403


def test_seed_keeps_ids_and_is_idempotent(engine: Engine) -> None:
    assert seed(engine) == (120, 3000)  # second run (fixture already seeded): no duplicates
    with Session(engine) as db:
        r001 = db.get(Restaurant, "R001")
        d0001 = db.get(Dish, "D0001")
        assert r001 is not None and r001.name == "Chaat Hub 1"
        assert d0001 is not None and d0001.restaurant_id == "R001" and d0001.price == 343
        closed = db.scalars(select(Restaurant.id).where(Restaurant.is_open.is_(False))).all()
        assert len(closed) == 9
