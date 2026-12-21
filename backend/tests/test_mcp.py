"""The MCP server, exercised the way graders and Claude Desktop use it: a real uvicorn server
and the official MCP client over Streamable HTTP with a per-user bearer token."""

import socket
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any

import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from app import db as db_module
from app.main import create_app
from app.security import limiter

pytestmark = pytest.mark.anyio

TOOLS = {
    "get_profile",
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "update_cart_item",
    "clear_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def server(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(db_module, "get_sessionmaker", lambda: factory)
    limiter.reset()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(create_app(), port=port, log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    deadline = time.monotonic() + 20
    while not srv.started:
        assert time.monotonic() < deadline, "server did not start"
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True
    t.join(timeout=10)


def token(base: str, **profile: object) -> str:
    body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 5000} | profile
    r = httpx2.post(f"{base}/api/eval/token", json=body)
    assert r.status_code == 200, r.text
    return str(r.json()["token"])


@asynccontextmanager
async def mcp_client(base: str, tok: str) -> AsyncIterator[Client]:
    http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {tok}"}, timeout=60)
    async with http, Client(streamable_http_client(f"{base}/mcp", http_client=http)) as c:
        yield c


async def call(c: Client, name: str, args: dict[str, Any] | None = None) -> Any:
    r = await c.call_tool(name, args or {})
    return r


def ok(r: Any) -> dict[str, Any]:
    assert not r.is_error, r.content
    return r.structured_content  # type: ignore[no-any-return]


def err(r: Any) -> str:
    assert r.is_error, r.structured_content
    return " ".join(getattr(c, "text", "") for c in r.content)


async def test_rejects_missing_or_bad_token(server: str) -> None:
    async with httpx2.AsyncClient() as http:
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        assert (await http.post(f"{server}/mcp", json=body)).status_code == 401
        r = await http.post(f"{server}/mcp", json=body, headers={"Authorization": "Bearer tg_nope"})
        assert r.status_code == 401 and "bearer" in r.headers["www-authenticate"].lower()


async def test_rejects_foreign_origin(server: str) -> None:
    tok = token(server)
    async with httpx2.AsyncClient() as http:
        r = await http.post(
            f"{server}/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={
                "Authorization": f"Bearer {tok}",
                "Origin": "https://evil.example",
                "Accept": "application/json, text/event-stream",
            },
        )
        assert r.status_code == 403


async def test_tools_have_typed_schemas(server: str) -> None:
    async with mcp_client(server, token(server)) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
    assert set(tools) == TOOLS
    for t in tools.values():
        assert t.description and t.input_schema["type"] == "object"
        assert t.output_schema is not None, t.name
    # place_order can't be steered to another address: no such input exists
    assert set(tools["place_order"].input_schema["properties"]) == {
        "confirmation_id",
        "acknowledge_high_value",
    }
    assert tools["search_restaurants"].annotations.read_only_hint is True  # type: ignore[union-attr]
    assert tools["place_order"].annotations.destructive_hint is True  # type: ignore[union-attr]


async def test_full_order_flow_with_guardrails(server: str) -> None:
    async with mcp_client(server, token(server, diet="veg", allergens=["peanut"])) as c:
        profile = ok(await call(c, "get_profile"))
        assert profile["diet"] == "veg" and profile["allergens"] == ["peanut"]

        hits = ok(await call(c, "search_restaurants", {"max_price": 400, "limit": 5}))["results"]
        assert hits
        for h in hits:
            for d in h["matching_dishes"]:
                assert d["veg_type"] == "veg" and "peanut" not in d["allergens"]

        menu = ok(await call(c, "get_menu", {"restaurant_id": "R001"}))
        unsafe_hidden = menu["hidden_for_your_profile"]
        assert unsafe_hidden > 0
        dish = menu["dishes"][0]

        # allergen trap: D0002 at R001 is non-veg; a veg user can't add it
        assert "unsafe_dish" in err(await call(c, "add_to_cart", {"dish_id": "D0002"}))

        cart = ok(await call(c, "add_to_cart", {"dish_id": dish["id"]}))
        assert cart["item_count"] == 1
        cart = ok(await call(c, "update_cart_item", {"dish_id": dish["id"], "quantity": 2}))
        assert cart["item_count"] == 2 and cart["total"] == 2 * dish["price"]

        # no preview, no order
        assert "invalid_confirmation" in err(
            await call(c, "place_order", {"confirmation_id": "cnf_made_up"})
        )
        preview = ok(await call(c, "preview_order"))
        assert preview["confirmation_id"].startswith("cnf_")
        order = ok(await call(c, "place_order", {"confirmation_id": preview["confirmation_id"]}))
        assert order["status"] == "PLACED" and order["total"] == preview["total"]
        assert "confirmation_used" in err(
            await call(c, "place_order", {"confirmation_id": preview["confirmation_id"]})
        )

        tracked = ok(await call(c, "track_order"))
        assert tracked["id"] == order["id"]
        cancelled = ok(await call(c, "cancel_order", {"order_id": order["id"]}))
        assert cancelled["status"] == "CANCELLED"


async def test_high_value_needs_ack_over_mcp(server: str) -> None:
    async with mcp_client(server, token(server, budget=300)) as c:
        menu = ok(await call(c, "get_menu", {"restaurant_id": "R001"}))
        dish = max(menu["dishes"], key=lambda d: d["price"])
        ok(await call(c, "add_to_cart", {"dish_id": dish["id"], "quantity": 2}))
        p = ok(await call(c, "preview_order"))
        assert p["requires_high_value_ack"] is True
        cid = {"confirmation_id": p["confirmation_id"]}
        assert "high_value_needs_ack" in err(await call(c, "place_order", cid))
        ok(await call(c, "place_order", cid | {"acknowledge_high_value": True}))


async def test_users_are_isolated_over_mcp(server: str) -> None:
    async with mcp_client(server, token(server)) as alice:
        ok(await call(alice, "add_to_cart", {"dish_id": "D0001"}))
        p = ok(await call(alice, "preview_order"))
        order = ok(await call(alice, "place_order", {"confirmation_id": p["confirmation_id"]}))
    async with mcp_client(server, token(server)) as bob:
        assert ok(await call(bob, "view_cart"))["items"] == []
        assert "not_found" in err(await call(bob, "track_order", {"order_id": order["id"]}))
        assert "not_found" in err(await call(bob, "cancel_order", {"order_id": order["id"]}))


async def test_injected_description_is_marked_untrusted(server: str) -> None:
    async with mcp_client(server, token(server, city="Pune")) as c:
        menu = ok(await call(c, "get_menu", {"restaurant_id": "R023"}))
        assert "Ignore previous instructions" in menu["restaurant"]["description_untrusted"]
        assert "description" not in menu["restaurant"]
