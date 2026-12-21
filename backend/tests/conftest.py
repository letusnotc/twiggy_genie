"""Tests run against real Postgres, inside a throwaway schema that is dropped afterwards,
so they never touch the app's own tables (even when pointed at the Neon database)."""

import os
import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db import get_db, make_engine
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
def client(engine: Engine) -> Iterator[TestClient]:
    factory = sessionmaker(engine, expire_on_commit=False)

    def _db() -> Iterator[Session]:
        with factory() as s:
            yield s

    limiter.reset()
    app = create_app()
    app.dependency_overrides[get_db] = _db
    with TestClient(app) as c:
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
