"""End-to-end commerce rules over the REST API (same services the MCP tools use)."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Dish, Order, OrderPreview, Restaurant, User
from tests.conftest import signup_payload

H = dict[str, str]


def user(client: TestClient, **profile: object) -> H:
    body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 5000} | profile
    token = client.post("/api/eval/token", json=body).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def dishes(engine: Engine, city: str = "Bengaluru", is_open: bool = True) -> list[Dish]:
    with Session(engine) as db:
        q = (
            select(Dish)
            .join(Restaurant)
            .where(Restaurant.city == city, Restaurant.is_open.is_(is_open))
            .order_by(Dish.id)
        )
        return list(db.scalars(q))


def pick(engine: Engine, pred: Callable[[Dish], bool], city: str = "Bengaluru") -> Dish:
    return next(d for d in dishes(engine, city) if pred(d))


def add(
    client: TestClient, h: H, dish_id: str, qty: int = 1, **extra: object
) -> Any:  # an httpx Response
    return client.post(
        "/api/cart/items", headers=h, json={"dish_id": dish_id, "quantity": qty} | extra
    )


# ---- search & menu ------------------------------------------------------------------------


def test_search_enforces_profile_and_filters(client: TestClient, engine: Engine) -> None:
    h = user(client, diet="veg", allergens=["peanut"])
    r = client.get(
        "/api/restaurants", headers=h, params={"max_price": 300, "max_eta_minutes": 40, "limit": 30}
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["results"], "expected some matches"
    assert out["applied_profile"]["diet"] == "veg"
    with Session(engine) as db:
        for hit in out["results"]:
            rest = db.get(Restaurant, hit["restaurant"]["id"])
            assert rest is not None and rest.city == "Bengaluru" and rest.is_open
            assert "description_untrusted" in hit["restaurant"]
            for d in hit["matching_dishes"]:
                assert d["veg_type"] == "veg" and "peanut" not in d["allergens"]
                assert d["price"] <= 300 and d["eta_minutes"] <= 40


def test_search_extra_allergens_only_add(client: TestClient) -> None:
    h = user(client, allergens=["peanut"])
    out = client.get("/api/restaurants", headers=h, params={"avoid_allergens": ["soy"]}).json()
    assert out["applied_profile"]["avoid_allergens"] == ["peanut", "soy"]
    for hit in out["results"]:
        for d in hit["matching_dishes"]:
            assert not {"peanut", "soy"} & set(d["allergens"])


def test_menu_hides_unsafe_dishes(client: TestClient) -> None:
    h = user(client, diet="jain")
    m = client.get("/api/restaurants/R001/menu", headers=h).json()
    assert m["hidden_for_your_profile"] > 0
    assert all(d["veg_type"] == "veg" and d["jain_friendly"] for d in m["dishes"])
    assert client.get("/api/restaurants/R999/menu", headers=h).status_code == 404


# ---- cart guardrails ----------------------------------------------------------------------


def test_cart_refuses_diet_and_allergen_traps(client: TestClient, engine: Engine) -> None:
    h = user(client, diet="veg", allergens=["dairy"])
    meat = pick(engine, lambda d: d.veg_type == "nonveg")
    dairy = pick(engine, lambda d: d.veg_type == "veg" and "dairy" in d.allergens)
    for d in (meat, dairy):
        r = add(client, h, d.id)
        assert r.status_code == 422 and r.json()["error"] == "unsafe_dish"
    assert client.get("/api/cart", headers=h).json()["items"] == []


def test_cart_avoid_allergens_from_chat(client: TestClient, engine: Engine) -> None:
    h = user(client)
    soy = pick(engine, lambda d: "soy" in d.allergens)
    r = add(client, h, soy.id, avoid_allergens=["soya"])
    assert r.status_code == 422


def test_closed_restaurant_cannot_take_orders(client: TestClient, engine: Engine) -> None:
    closed = dishes(engine, city="Bengaluru", is_open=False) or dishes(engine, "Mumbai", False)
    city = "Bengaluru" if dishes(engine, "Bengaluru", False) else "Mumbai"
    h = user(client, city=city)
    r = add(client, h, closed[0].id)
    assert r.status_code == 409 and r.json()["error"] == "restaurant_closed"


def test_single_restaurant_cart_and_quantities(client: TestClient, engine: Engine) -> None:
    h = user(client)
    a = pick(engine, lambda d: d.restaurant_id == "R001")
    b = pick(engine, lambda d: d.restaurant_id != "R001")
    assert add(client, h, a.id).status_code == 200
    assert add(client, h, a.id).json()["items"][0]["quantity"] == 2
    r = add(client, h, b.id)
    assert r.json()["error"] == "cart_has_other_restaurant"
    cart = add(client, h, b.id, replace_cart=True).json()
    assert [i["dish_id"] for i in cart["items"]] == [b.id]
    # "make it three", then remove
    cart = client.put("/api/cart/items", headers=h, json={"dish_id": b.id, "quantity": 3}).json()
    assert cart["item_count"] == 3 and cart["total"] == 3 * b.price
    cart = client.put("/api/cart/items", headers=h, json={"dish_id": b.id, "quantity": 0}).json()
    assert cart["items"] == []


# ---- confirmation flow --------------------------------------------------------------------


def _preview(client: TestClient, h: H, engine: Engine, qty: int = 1) -> dict[str, Any]:
    d = pick(engine, lambda d: d.restaurant_id == "R001" and d.price < 400)
    assert add(client, h, d.id, qty).status_code == 200
    r = client.post("/api/orders/preview", headers=h)
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


def test_place_requires_preview(client: TestClient, engine: Engine) -> None:
    h = user(client)
    _preview(client, h, engine)
    for bogus in ["", "cnf_madeup", "x" * 40]:
        r = client.post("/api/orders", headers=h, json={"confirmation_id": bogus})
        assert r.status_code in (400, 422)
    r = client.post("/api/orders", headers=h, json={})
    assert r.status_code == 422


def test_happy_path_and_single_use(client: TestClient, engine: Engine) -> None:
    h = user(client)
    p = _preview(client, h, engine)
    assert p["confirmation_id"].startswith("cnf_")
    assert p["requires_high_value_ack"] is False
    r = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["status"] == "PLACED" and order["total"] == p["total"]
    assert order["deliver_to"] == "Bengaluru city centre"
    assert client.get("/api/cart", headers=h).json()["items"] == []
    again = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    assert again.json()["error"] == "confirmation_used"


def test_confirmation_is_bound_to_user(client: TestClient, engine: Engine) -> None:
    alice, mallory = user(client), user(client)
    p = _preview(client, alice, engine)
    _preview(client, mallory, engine)
    r = client.post("/api/orders", headers=mallory, json={"confirmation_id": p["confirmation_id"]})
    assert r.status_code == 400 and r.json()["error"] == "invalid_confirmation"


def test_expired_confirmation(client: TestClient, engine: Engine) -> None:
    h = user(client)
    p = _preview(client, h, engine)
    with Session(engine) as db:
        db.execute(
            update(OrderPreview)
            .where(OrderPreview.id == p["confirmation_id"])
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        db.commit()
    r = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    assert r.json()["error"] == "confirmation_expired"


def test_cart_change_invalidates_confirmation(client: TestClient, engine: Engine) -> None:
    h = user(client)
    p = _preview(client, h, engine)
    dish_id = p["items"][0]["dish_id"]
    client.put("/api/cart/items", headers=h, json={"dish_id": dish_id, "quantity": 5})
    r = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    assert r.json()["error"] == "cart_changed"


def test_high_value_needs_second_yes(client: TestClient, engine: Engine) -> None:
    h = user(client, budget=100_000)
    p = _preview(client, h, engine, qty=20)  # 20 x (>100) > 2000
    assert p["total"] > 2000 and p["requires_high_value_ack"] is True
    body = {"confirmation_id": p["confirmation_id"]}
    r = client.post("/api/orders", headers=h, json=body)
    assert r.json()["error"] == "high_value_needs_ack"
    r = client.post("/api/orders", headers=h, json=body | {"acknowledge_high_value": True})
    assert r.status_code == 201


def test_over_personal_budget_needs_second_yes(client: TestClient, engine: Engine) -> None:
    h = user(client, budget=200)
    p = _preview(client, h, engine, qty=2)
    assert p["requires_high_value_ack"] is True


def test_place_rechecks_profile_changes(client: TestClient, engine: Engine) -> None:
    session = client.post("/api/auth/signup", json=signup_payload(diet="nonveg", allergens=[]))
    h = {"Authorization": f"Bearer {session.json()['token']}"}
    d = pick(engine, lambda d: d.restaurant_id == "R001" and "gluten" in d.allergens)
    add(client, h, d.id)
    p = client.post("/api/orders/preview", headers=h).json()
    client.patch("/api/me", headers=h, json={"allergens": ["gluten"]})
    r = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    assert r.status_code == 422 and r.json()["error"] == "unsafe_dish"


def test_restaurant_closing_after_preview_blocks_order(client: TestClient, engine: Engine) -> None:
    h = user(client)
    p = _preview(client, h, engine)
    with Session(engine) as db:
        db.execute(update(Restaurant).where(Restaurant.id == "R001").values(is_open=False))
        db.commit()
    try:
        r = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
        assert r.json()["error"] == "restaurant_closed"
    finally:
        with Session(engine) as db:
            db.execute(update(Restaurant).where(Restaurant.id == "R001").values(is_open=True))
            db.commit()


# ---- lifecycle ----------------------------------------------------------------------------


def _place(client: TestClient, h: H, engine: Engine) -> dict[str, Any]:
    p = _preview(client, h, engine)
    r = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    return r.json()  # type: ignore[no-any-return]


def _age(engine: Engine, order_id: object, minutes: int) -> None:
    with Session(engine) as db:
        o = db.get(Order, order_id)
        assert o is not None
        o.placed_at = o.placed_at - timedelta(minutes=minutes)
        db.commit()


def test_lifecycle_progresses_and_cancel_rules(client: TestClient, engine: Engine) -> None:
    h = user(client)
    o = _place(client, h, engine)
    assert o["cancellable"] is True
    _age(engine, o["id"], 3)  # past ACCEPTED and PREPARING start
    t = client.get(f"/api/orders/{o['id']}", headers=h).json()
    assert t["status"] == "PREPARING" and t["cancellable"] is False
    assert [e["status"] for e in t["timeline"]] == ["PLACED", "ACCEPTED", "PREPARING"]
    assert client.post(f"/api/orders/{o['id']}/cancel", headers=h).json()["error"] == (
        "not_cancellable"
    )
    _age(engine, o["id"], 600)
    t = client.get(f"/api/orders/{o['id']}", headers=h).json()
    assert t["status"] == "DELIVERED" and t["eta_minutes_remaining"] == 0
    assert [e["status"] for e in t["timeline"]][-2:] == ["OUT_FOR_DELIVERY", "DELIVERED"]


def test_cancel_early_order(client: TestClient, engine: Engine) -> None:
    h = user(client)
    o = _place(client, h, engine)
    c = client.post(f"/api/orders/{o['id']}/cancel", headers=h).json()
    assert c["status"] == "CANCELLED" and c["cancellable"] is False
    _age(engine, o["id"], 600)  # stays cancelled, never "delivered"
    assert client.get(f"/api/orders/{o['id']}", headers=h).json()["status"] == "CANCELLED"


def _stream(client: TestClient, h: H, order_id: object) -> list[dict[str, Any]]:
    r = client.get(f"/api/orders/{order_id}/events", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    return [json.loads(x[6:]) for x in r.text.splitlines() if x.startswith("data: ")]


def test_live_tracking_pushes_every_status_then_closes(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = user(client)
    o = _place(client, h, engine)
    monkeypatch.setattr(get_settings(), "sim_speed", 600)  # a whole order in a few seconds
    seen = [e["status"] for e in _stream(client, h, o["id"])]
    assert seen[-1] == "DELIVERED" and "OUT_FOR_DELIVERY" in seen
    order = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert seen == sorted(seen, key=order.index)


def test_live_tracking_ends_when_cancelled_and_is_private(
    client: TestClient, engine: Engine
) -> None:
    h = user(client)
    o = _place(client, h, engine)
    r = client.get(f"/api/orders/{o['id']}/events", headers=user(client))
    assert r.status_code == 404
    assert client.get(f"/api/orders/{o['id']}/events").status_code == 401
    client.post(f"/api/orders/{o['id']}/cancel", headers=h)
    assert [e["status"] for e in _stream(client, h, o["id"])] == ["CANCELLED"]


def test_streams_do_not_hold_database_connections(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = user(client)
    o = _place(client, h, engine)
    in_use: list[int] = []

    async def nap(_: float) -> None:
        in_use.append(engine.pool.checkedout())  # type: ignore[attr-defined]
        _age(engine, o["id"], 600)

    monkeypatch.setattr("app.api.commerce.asyncio", SimpleNamespace(sleep=nap))
    _stream(client, h, o["id"])
    assert in_use == [0]


# ---- the usual -------------------------------------------------------------------------------


def _order(client: TestClient, h: H, *dish_ids: str) -> dict[str, Any]:
    for d in dish_ids:
        assert add(client, h, d).status_code in (200, 201)
    p = client.post("/api/orders/preview", headers=h).json()
    body = {"confirmation_id": p["confirmation_id"], "acknowledge_high_value": True}
    r = client.post("/api/orders", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def test_usual_is_the_most_ordered_place_and_dishes(client: TestClient, engine: Engine) -> None:
    h = user(client, diet="nonveg", allergens=[])
    assert client.get("/api/orders/usual", headers=h).status_code == 404  # nothing ordered yet
    ds = dishes(engine)
    a, b = [d for d in ds if d.restaurant_id == ds[0].restaurant_id][:2]
    other = next(d for d in ds if d.restaurant_id != a.restaurant_id)
    _order(client, h, a.id)
    _order(client, h, a.id, b.id)
    _order(client, h, other.id)
    cancelled = [_order(client, h, other.id) for _ in range(2)]
    for o in cancelled:
        client.post(f"/api/orders/{o['id']}/cancel", headers=h)
    u = client.get("/api/orders/usual", headers=h).json()
    assert (u["restaurant_id"], u["times_ordered"], u["can_reorder"]) == (a.restaurant_id, 2, True)
    assert [i["dish_id"] for i in u["items"]] == [a.id]  # b was in only one of the two
    assert u["total"] == a.price
    assert client.get("/api/orders/usual", headers=user(client)).status_code == 404


def test_usual_flags_dishes_that_no_longer_fit(client: TestClient, engine: Engine) -> None:
    h = user(client, diet="nonveg", allergens=[])
    d = pick(engine, lambda d: d.veg_type == "nonveg")
    _order(client, h, d.id)
    me = client.get("/api/me", headers=h).json()["id"]
    with Session(engine) as db:
        db.execute(update(User).where(User.id == me).values(diet="veg"))
        db.commit()
    u = client.get("/api/orders/usual", headers=h).json()
    assert u["items"][0]["available"] is False and "veg diet" in u["items"][0]["reason"]
    assert u["can_reorder"] is False and u["total"] == 0


def test_orders_are_private(client: TestClient, engine: Engine) -> None:
    alice, bob = user(client), user(client)
    o = _place(client, alice, engine)
    assert client.get(f"/api/orders/{o['id']}", headers=bob).status_code == 404
    assert client.post(f"/api/orders/{o['id']}/cancel", headers=bob).status_code == 404
    assert client.get("/api/orders/not-a-uuid", headers=bob).status_code == 404
    assert client.get("/api/orders", headers=bob).json() == []
    assert len(client.get("/api/orders", headers=alice).json()) == 1
