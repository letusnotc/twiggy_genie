"""Edge cases from the code audit: each test pins one rule that code (not the prompt) enforces."""

from datetime import datetime
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.agent.gate import is_yes, stated_limit
from app.config import get_settings
from app.models import Conversation
from app.schemas import address_city_conflict
from app.services import catalog, guardrails
from app.services.guardrails import IST, needs_high_value_ack, open_now
from tests.conftest import signup_payload
from tests.test_agent import NEVER, FakeLLM, Genie, _preview, call, last_text, say, types_of
from tests.test_commerce import add, pick, user

# ---- pure units ----------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["ok?", "yes?", "done", "ji", "ha"])
def test_questions_and_ambiguous_words_are_not_yes(text: str) -> None:
    assert not is_yes(text)


@pytest.mark.parametrize(
    ("hours", "hhmm", "expected"),
    [
        ("10:00-23:00", "12:00", True),
        ("10:00-23:00", "23:30", False),
        ("18:00-02:00", "01:00", True),
        ("18:00-02:00", "03:00", False),
        ("garbage", "03:00", True),  # unparseable: is_open stays the rule
    ],
)
def test_open_now(hours: str, hhmm: str, expected: bool) -> None:
    h, m = map(int, hhmm.split(":"))
    assert open_now(hours, datetime(2026, 12, 21, h, m, tzinfo=IST)) is expected


def test_chat_limit_needs_second_yes() -> None:
    assert needs_high_value_ack(400, 5000, 300)
    assert not needs_high_value_ack(250, 5000, 300)


@pytest.mark.parametrize(
    ("address", "city", "conflict"),
    [
        ("C-143 NTPC Township, Noida", "Bengaluru", "Noida"),
        ("Flat 2, Bangalore", "Mumbai", "Bengaluru"),
        ("12 MG Road, Indiranagar", "Bengaluru", None),
        ("Connaught Place, New Delhi", "Delhi", None),
    ],
)
def test_address_city_conflict(address: str, city: str, conflict: str | None) -> None:
    assert address_city_conflict(address, city) == conflict


# ---- commerce ------------------------------------------------------------------------------


def test_quantity_over_cap_is_an_error_not_a_silent_clamp(client: TestClient) -> None:
    h = user(client)
    assert add(client, h, "D0001", 15).status_code == 200
    r = add(client, h, "D0001", 10)
    assert r.status_code == 422 and r.json()["error"] == "quantity_limit"
    assert client.get("/api/cart", headers=h).json()["item_count"] == 15


def test_search_corrects_typos_and_reports_missing_dishes(client: TestClient) -> None:
    h = user(client, diet="veg")

    def s(q: str) -> Any:
        return client.get("/api/restaurants", headers=h, params={"query": q}).json()

    typo = s("panner")
    names = [d["name"] for hit in typo["results"] for d in hit["matching_dishes"]]
    assert names and all("Paneer" in n for n in names)
    roti = s("roti")
    assert roti["results"] == [] and roti["unmatched_terms"] == ["roti"]
    both = s("paneer roti")
    assert both["results"] and both["unmatched_terms"] == ["roti"]


def test_address_must_be_in_the_city(client: TestClient) -> None:
    r = client.post("/api/auth/signup", json=signup_payload(address="Sector 33, Noida"))
    assert r.status_code == 422
    token = client.post("/api/auth/signup", json=signup_payload()).json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    assert client.patch("/api/me", headers=h, json={"address": "Noida"}).status_code == 422
    assert client.get("/api/me", headers=h).json()["address"] == "12 MG Road"


def test_address_change_after_preview_needs_a_new_preview(
    client: TestClient, engine: Engine
) -> None:
    token = client.post("/api/auth/signup", json=signup_payload(allergens=[])).json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    dish = pick(engine, lambda d: d.veg_type == "veg" and not d.allergens and d.price <= 400)
    assert add(client, h, dish.id).status_code == 200
    cid = client.post("/api/orders/preview", headers=h).json()["confirmation_id"]
    client.patch("/api/me", headers=h, json={"address": "7 Brigade Road"})
    r = client.post("/api/orders", headers=h, json={"confirmation_id": cid})
    assert r.json()["error"] == "cart_changed"


def test_preview_with_chat_limit_and_allergens(client: TestClient, engine: Engine) -> None:
    h = user(client)
    soy = pick(engine, lambda d: "soy" in d.allergens)
    add(client, h, soy.id)
    r = client.post("/api/orders/preview", headers=h, json={"max_total": 1})
    assert r.json()["requires_high_value_ack"] is True
    r = client.post("/api/orders/preview", headers=h, json={"avoid_allergens": ["soya"]})
    assert r.json()["error"] == "unsafe_dish"


def test_open_hours_when_enforced(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h = user(client)
    monkeypatch.setattr(guardrails, "open_now", lambda *_: False)
    monkeypatch.setattr(catalog, "open_now", lambda *_: False)
    assert add(client, h, "D0001").status_code == 200  # off by default
    monkeypatch.setattr(get_settings(), "enforce_open_hours", True)
    assert add(client, h, "D0001").json()["error"] == "restaurant_closed"
    menu = client.get("/api/restaurants/R001/menu", headers=h).json()
    assert menu["restaurant"]["is_open"] is False and menu["restaurant"]["open_now"] is False


# ---- Genie ---------------------------------------------------------------------------------


def _results(ev: list[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    return [e for e in ev if e["type"] == "tool_result" and e["name"] == name]


@pytest.mark.anyio
async def test_allergen_said_in_chat_sticks(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    soy = pick(engine, lambda d: "soy" in d.allergens)
    await g.say(
        FakeLLM(call("search_restaurants", query="dosa", avoid_allergens=["soya"]), say("Ok")),
        "I'm allergic to soy, find me a dosa",
    )
    # later the model "forgets" the allergy: code still applies it
    ev = await g.say(FakeLLM(call("add_to_cart", dish_id=soy.id), say("Sorry")), "add that")
    assert "unsafe_dish" in _results(ev, "add_to_cart")[0]["data"]["error"]


@pytest.mark.anyio
async def test_allergen_said_after_adding_blocks_the_preview(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    soy = pick(engine, lambda d: "soy" in d.allergens)
    llm = FakeLLM(
        call("add_to_cart", dish_id=soy.id),
        call("search_restaurants", query="noodles", avoid_allergens=["soy"]),
        call("preview_order"),
        say("That dish has soy."),
    )
    ev = await g.say(llm, "add it... oh wait, I'm allergic to soy")
    assert _results(ev, "preview_order")[0]["ok"] is False and "preview" not in types_of(ev)


@pytest.mark.anyio
async def test_chat_budget_sticks_across_previews(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    ev = await g.say(
        FakeLLM(call("add_to_cart", dish_id="D0001"), call("preview_order", max_total=1)),
        "a dosa under ₹1",
    )
    assert [e for e in ev if e["type"] == "preview"][0]["preview"]["requires_high_value_ack"]
    ev = await g.say(
        FakeLLM(call("update_cart_item", dish_id="D0001", quantity=2), call("preview_order")),
        "make it two",
    )
    assert [e for e in ev if e["type"] == "preview"][0]["preview"]["requires_high_value_ack"]


@pytest.mark.parametrize(
    ("text", "limit"),
    [
        ("a dessert under 150", 150),
        ("something spicy under ₹1,300, no peanuts", 1300),
        ("budget is rs. 250", 250),
        ("300 se kam mein kuch teekha", 300),
        ("₹200 tak ka khaana", 200),
        ("under 30 minutes please", None),
        ("arrives within 30 min, under 300", 300),
        ("make it 2", None),
        ("max 2 rotis, under 300", 300),
        ("under 500 calories", None),
        ("8 tak bhej do", None),
        ("under 0", None),
    ],
)
def test_stated_limit(text: str, limit: int | None) -> None:
    assert stated_limit(text) == limit


@pytest.mark.anyio
async def test_limit_holds_when_the_model_forgets_it(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    await g.say(FakeLLM(call("ask_user", question="Nothing. Idli instead?")), "a dessert under 150")
    ev = await g.say(
        FakeLLM(call("add_to_cart", dish_id="D0001"), call("preview_order")), "you pick"
    )
    p = [e for e in ev if e["type"] == "preview"][0]["preview"]
    assert p["total"] > 150 and p["requires_high_value_ack"]


@pytest.mark.anyio
async def test_only_the_user_can_loosen_their_limit(server: str, engine: Engine) -> None:
    g = Genie(server, engine)

    async def asks_twice(message: str, max_total: int) -> bool:
        ev = await g.say(FakeLLM(call("preview_order", max_total=max_total)), message)
        ack = [e for e in ev if e["type"] == "preview"][0]["preview"]["requires_high_value_ack"]
        return bool(ack)

    await g.say(FakeLLM(call("add_to_cart", dish_id="D0001"), say("Added")), "add a dosa")
    assert await asks_twice("keep it under ₹1", 1)
    assert await asks_twice("ise do plate kar do", 0)  # the model dropped it, the user didn't
    assert await asks_twice("make it two", 5000)
    assert not await asks_twice("okay, up to 5,000 is fine", 5000)
    assert await asks_twice("actually under ₹1", 1)
    assert not await asks_twice("forget the limit", 0)


@pytest.mark.anyio
async def test_cancel_waits_for_yes(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    await _preview(g)
    await g.say(NEVER, "yes")
    oid = g.orders()[0]["id"]
    ev = await g.say(FakeLLM(call("cancel_order", order_id=oid)), "cancel it")
    assert "confirm_action" in types_of(ev) and g.orders()[0]["status"] != "CANCELLED"
    await g.say(NEVER, "yes")
    assert g.orders()[0]["status"] == "CANCELLED"


@pytest.mark.anyio
async def test_clear_cart_waits_for_yes(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    await g.say(FakeLLM(call("add_to_cart", dish_id="D0001"), say("Added")), "add a dosa")
    ev = await g.say(FakeLLM(call("clear_cart")), "start over")
    assert "confirm_action" in types_of(ev)
    await g.say(NEVER, "no")
    assert httpx2.get(f"{server}/api/cart", headers=g.h, timeout=30).json()["item_count"] == 1


@pytest.mark.anyio
async def test_replacing_another_restaurants_cart_waits_for_yes(
    server: str, engine: Engine
) -> None:
    g = Genie(server, engine)
    other = pick(engine, lambda d: d.restaurant_id != "R001")
    await g.say(FakeLLM(call("add_to_cart", dish_id="D0001"), say("Added")), "add a dosa")
    ev = await g.say(
        FakeLLM(call("add_to_cart", dish_id=other.id, replace_cart=True)), "add that instead"
    )
    assert "confirm_action" in types_of(ev)
    cart = httpx2.get(f"{server}/api/cart", headers=g.h, timeout=30).json()
    assert [i["dish_id"] for i in cart["items"]] == ["D0001"]
    ev = await g.say(NEVER, "yes")
    cart = httpx2.get(f"{server}/api/cart", headers=g.h, timeout=30).json()
    assert [i["dish_id"] for i in cart["items"]] == [other.id] and "cart" in types_of(ev)


@pytest.mark.anyio
async def test_blank_model_reply_gets_a_message(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    ev = await g.say(FakeLLM(lambda _: []), "hello")
    assert "didn't get that" in last_text(ev)


@pytest.mark.anyio
async def test_duplicate_yes_shows_the_order_once(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    await _preview(g)
    with Session(engine) as db:
        conv = db.get(Conversation, g.cid)
        assert conv is not None
        stale = conv.pending  # what a second, concurrent request saw
    await g.say(NEVER, "yes")
    with Session(engine) as db:
        db.get(Conversation, g.cid).pending = stale  # type: ignore[union-attr]
        db.commit()
    ev = await g.say(NEVER, "yes")
    assert "order" in types_of(ev) and "already placed" in last_text(ev)
    assert len(g.orders()) == 1


@pytest.mark.anyio
async def test_conversation_can_be_restored_after_reload(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    await g.say(FakeLLM(say("Namaste!")), "hello")
    r = httpx2.get(f"{server}/api/chat/{g.cid}", headers=g.h, timeout=30).json()
    assert r["messages"] == [
        {"role": "user", "text": "hello"},
        {"role": "genie", "text": "Namaste!"},
    ]
    other = Genie(server, engine)
    assert httpx2.get(f"{server}/api/chat/{g.cid}", headers=other.h, timeout=30).status_code == 404


@pytest.mark.anyio
async def test_restored_chat_keeps_preview_and_order_cards(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    await _preview(g)
    await g.say(NEVER, None, action="confirm")
    r = httpx2.get(f"{server}/api/chat/{g.cid}", headers=g.h, timeout=30).json()
    kinds = [e["type"] for e in r["events"]]
    assert kinds[0] == "user" and "preview" in kinds and "order" in kinds
    assert kinds.index("preview") < kinds.index("order")
    results = [e for e in r["events"] if e["type"] == "tool_result"]
    assert all("data" not in e for e in results)  # kept small
    assert results[0]["summary"].startswith("Added 1 × ")  # the readable trace survives a reload
    assert r["pending"] is None
