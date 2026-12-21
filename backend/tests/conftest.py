"""Tests run against real Postgres, inside a throwaway schema that is dropped afterwards,
so they never touch the app's own tables (even when pointed at the Neon database)."""

import os
import socket
import threading
import time
import uuid
from collections.abc import Iterator

import pytest
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import sessionmaker

from app import db as db_module
from app.config import get_settings
from app.db import make_engine
from app.main import create_app
from app.models import Base
from app.security import limiter
from scripts.seed import seed


def _test_db_url() -> str:
    s = get_settings()
    # Direct URL: the pooler (PgBouncer) rejects the search_path startup option.
    url = os.environ.get("TEST_DATABASE_URL") or s.database_url_direct or s.database_url
    if not url:
        pytest.skip("no database configured (set TEST_DATABASE_URL)")
    return url


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = _test_db_url()
    schema = f"test_{uuid.uuid4().hex[:12]}"
    with make_engine(url).begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    eng = make_engine(url, options=f"-c search_path={schema}")
    try:
        Base.metadata.create_all(eng)
        seed(eng)
        yield eng
    finally:
        eng.dispose()
        with make_engine(url).begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))


@pytest.fixture
def client(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    factory = sessionmaker(engine, expire_on_commit=False)
    # Both REST (get_db) and the MCP tools fetch their sessions through this.
    monkeypatch.setattr(db_module, "get_sessionmaker", lambda: factory)
    limiter.reset()
    with TestClient(create_app()) as c:
        yield c


def signup_payload(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "email": f"u{uuid.uuid4().hex[:10]}@example.com",
        "password": "correct horse battery",
        "name": "Asha",
        "diet": "veg",
        "allergens": ["peanut"],
        "city": "Bengaluru",
        "budget": 400,
        "address": "12 MG Road",
    }
    body.update(overrides)
    return body


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def server(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """A real uvicorn server on a free port; Genie's MCP calls loop back to it."""
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(db_module, "get_sessionmaker", lambda: factory)
    limiter.reset()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setattr(get_settings(), "mcp_url", f"http://127.0.0.1:{port}/mcp")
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
