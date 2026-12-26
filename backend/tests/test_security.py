"""Security and privacy rules that hold whatever the model or a client does."""

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from limits import parse
from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.orm import Session

from app import security
from app.agent import llm as llm_module
from app.agent.budget import RESERVED_INPUT, Metered, OverBudget
from app.config import get_settings
from app.models import ApiToken, Conversation, LlmUsage, Order, User
from app.security import limiter
from tests.conftest import signup_payload
from tests.test_agent import FakeLLM, Genie, call, say


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def signup(client: TestClient) -> tuple[dict[str, str], dict[str, Any]]:
    body = signup_payload()
    r = client.post("/api/auth/signup", json=body).json()
    return auth(r["token"]), body


@pytest.fixture
def no_usage(engine: Engine) -> Iterator[None]:
    """The app-wide cap adds up everyone's usage: start and leave it empty."""
    for step in range(2):
        with Session(engine) as db:
            db.execute(delete(LlmUsage))
            db.commit()
        if step == 0:
            yield


# ---- limits ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "limit"), [("GET", "/api/none", 120), ("POST", "/mcp", 300)]
)
def test_general_rate_limit_covers_every_path(
    client: TestClient, method: str, path: str, limit: int
) -> None:
    codes = [client.request(method, path).status_code for _ in range(limit + 1)]
    assert 429 not in codes[:limit] and codes[limit] == 429


def test_chunked_body_is_capped_too(client: TestClient) -> None:
    big = client.post("/api/auth/login", content=(b"x" * 65536 for _ in range(3)))
    assert big.status_code == 413
    ok = json.dumps({"email": "nobody@example.com", "password": "nope-nope"}).encode()
    small = client.post(
        "/api/auth/login", content=iter([ok]), headers={"content-type": "application/json"}
    )
    assert small.status_code == 401  # read normally


def _login_codes(client: TestClient, headers: list[dict[str, str]]) -> list[int]:
    limiter.reset()
    codes = []
    for i, h in enumerate(headers):
        body = {"email": f"nobody-{i}@example.com", "password": "wrong-password-1"}
        codes.append(client.post("/api/auth/login", json=body, headers=h).status_code)
    limiter.reset()
    return codes


def test_a_faked_ip_does_not_dodge_the_login_limit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "web_proxy_secret", "s3cret")
    ips = [f"203.0.113.{i}" for i in range(12)]
    real = {"cf-connecting-ip": "198.51.100.7"}
    blocked = [401] * 10 + [429] * 2
    assert _login_codes(client, [real | {"x-forwarded-for": ip} for ip in ips]) == blocked
    assert _login_codes(client, [real | {"x-visitor-ip": ip} for ip in ips]) == blocked
    wrong = real | {"x-web-secret": "guess"}
    assert _login_codes(client, [wrong | {"x-visitor-ip": ip} for ip in ips]) == blocked
    # Our website proves itself, so each of its visitors gets their own limit.
    web = real | {"x-web-secret": "s3cret"}
    assert _login_codes(client, [web | {"x-visitor-ip": ip} for ip in ips]) == [401] * 12
    assert _login_codes(client, [web | {"x-visitor-ip": ips[0]}] * 12) == blocked
    # With no secret configured, an empty one proves nothing.
    monkeypatch.setattr(get_settings(), "web_proxy_secret", "")
    empty = real | {"x-web-secret": ""}
    assert _login_codes(client, [empty | {"x-visitor-ip": ip} for ip in ips]) == blocked


def test_failed_logins_lock_one_account_only(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(security, "FAILED_LOGINS", parse("3/hour"))
    _, body = signup(client)
    _, other = signup(client)
    for _ in range(3):
        bad = {"email": body["email"], "password": "wrong-one"}
        assert client.post("/api/auth/login", json=bad).status_code == 401
    good = {k: body[k] for k in ("email", "password")}
    assert client.post("/api/auth/login", json=good).status_code == 429
    fine = {k: other[k] for k in ("email", "password")}
    assert client.post("/api/auth/login", json=fine).status_code == 200


# ---- the model's bill --------------------------------------------------------------------------


@pytest.mark.anyio
async def test_spending_is_counted_and_capped(
    engine: Engine, no_usage: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "llm_user_daily_inr", 0.1)
    me = uuid.uuid4()

    def sessions() -> Session:
        return Session(engine)

    async def ask(user: uuid.UUID) -> None:
        async for _ in Metered(FakeLLM(say("hi")), sessions, user).stream([], None):  # type: ignore[arg-type]
            pass

    await ask(me)
    with Session(engine) as db:
        row = db.scalars(select(LlmUsage).where(LlmUsage.user_id == me)).one()
        assert (row.input_tokens, row.output_tokens) == (1000, 150)  # the reservation is undone
    with pytest.raises(OverBudget):
        await ask(me)
    await ask(uuid.uuid4())  # someone else still can

    monkeypatch.setattr(get_settings(), "llm_total_daily_inr", 0.1)
    with pytest.raises(OverBudget):  # a brand-new account doesn't get around the app-wide cap
        await ask(uuid.uuid4())


@pytest.mark.anyio
async def test_hanging_up_early_still_counts(engine: Engine, no_usage: None) -> None:
    me = uuid.uuid4()
    stream = Metered(FakeLLM(say("hi")), lambda: Session(engine), me).stream([], None)  # type: ignore[arg-type]
    await anext(stream)
    await stream.aclose()  # type: ignore[attr-defined]
    with Session(engine) as db:
        used = db.scalar(select(LlmUsage.input_tokens).where(LlmUsage.user_id == me))
    assert used == RESERVED_INPUT


def test_genie_says_so_when_the_budget_is_used_up(
    client: TestClient, no_usage: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "llm_total_daily_inr", 0)
    monkeypatch.setattr(llm_module, "get_llm", lambda: FakeLLM())
    h, _ = signup(client)

    class NoTools:
        declarations: list[Any] = []

        async def __aenter__(self) -> "NoTools":
            return self

        async def __aexit__(self, *_: object) -> None: ...

    monkeypatch.setattr("app.agent.orchestrator.connect", lambda *_: NoTools())
    r = client.post("/api/chat", headers=h, json={"message": "hello there Genie"})
    assert "today's chat limit" in r.text


def test_mcp_token_cannot_use_genie(client: TestClient) -> None:
    h, _ = signup(client)
    mcp = auth(client.post("/api/me/mcp-tokens", headers=h).json()["token"])
    assert client.post("/api/chat", headers=mcp, json={"message": "hi"}).status_code == 403
    assert client.post("/api/insights/story", headers=mcp).status_code == 403
    assert client.get("/api/cart", headers=mcp).status_code == 200


# ---- privacy -----------------------------------------------------------------------------------


@pytest.mark.anyio
async def test_the_model_never_sees_who_or_where_the_user_is(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    with Session(engine) as db:
        db.execute(
            update(User)
            .where(User.id == g.user_id)
            .values(name="Zorba Quill", email=f"zorba-{g.user_id}@example.com", address="7 Elm Rd")
        )
        db.commit()
    llm = FakeLLM(
        call("get_profile"),
        call("add_to_cart", dish_id="D0001", quantity=1),
        call("preview_order"),
    )
    shown = await g.say(llm, "order that dosa")
    assert "7 Elm Rd" in json.dumps(shown)  # the user does see where it's going
    await g.say(FakeLLM(), "yes")
    last = FakeLLM(call("track_order"), say("On its way."))
    await g.say(last, "where is my food?")
    sent = json.dumps([c.model_dump(mode="json", exclude_none=True) for c in last.seen[-1]])
    for private in ("Zorba", "zorba-", "7 Elm Rd", "cnf_"):
        assert private not in sent, private
    assert "track_order" in sent and "Bengaluru" in sent


def test_revoking_mcp_tokens(client: TestClient) -> None:
    h, _ = signup(client)
    mcp = auth(client.post("/api/me/mcp-tokens", headers=h).json()["token"])
    assert client.delete("/api/me/mcp-tokens", headers=mcp).status_code == 403
    assert client.delete("/api/me/mcp-tokens", headers=h).status_code == 204
    assert client.get("/api/cart", headers=mcp).status_code == 401
    assert client.get("/api/cart", headers=h).status_code == 200


def test_deleting_the_account_erases_everything(client: TestClient, engine: Engine) -> None:
    h, body = signup(client)
    me = uuid.UUID(client.get("/api/me", headers=h).json()["id"])
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1})
    p = client.post("/api/orders/preview", headers=h).json()
    order = {"confirmation_id": p["confirmation_id"], "acknowledge_high_value": True}
    assert client.post("/api/orders", headers=h, json=order).status_code == 201
    with Session(engine) as db:
        db.add(Conversation(user_id=me, history=[], pending=None))
        db.commit()

    def erase(password: object) -> int:
        return client.request(
            "DELETE", "/api/me", headers=h, json={"password": password}
        ).status_code

    assert erase("wrong-one") == 403
    assert erase(body["password"]) == 204
    assert client.get("/api/me", headers=h).status_code == 401
    with Session(engine) as db:
        assert db.get(User, me) is None
        for table in (ApiToken, Conversation, Order):
            q = select(func.count()).select_from(table).where(table.user_id == me)
            assert db.scalar(q) == 0
