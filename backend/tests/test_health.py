import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app


def test_healthz_ok_with_security_headers(client: TestClient) -> None:
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert len(r.headers["x-request-id"]) == 32


def test_livez_never_touches_the_database(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_db() -> None:
        raise AssertionError("used the database")

    monkeypatch.setattr("app.db.get_sessionmaker", no_db)
    c = TestClient(create_app())
    assert c.get("/livez").json() == {"status": "ok"}
    assert c.head("/livez").status_code == 200  # UptimeRobot may send HEAD
    with pytest.raises(AssertionError):
        c.get("/healthz")


def test_request_id_echoed_only_when_safe(client: TestClient) -> None:
    ok = client.get("/healthz", headers={"X-Request-ID": "abc-123"})
    assert ok.headers["x-request-id"] == "abc-123"
    evil = client.get("/healthz", headers={"X-Request-ID": "x\tinjected=1"})
    assert evil.headers["x-request-id"] != "x\tinjected=1"


def test_oversized_body_rejected(client: TestClient) -> None:
    r = client.post("/api/auth/login", content=b"x" * (64 * 1024 + 1))
    assert r.status_code == 413


def test_cors_blocks_unknown_origin(client: TestClient) -> None:
    r = client.get("/healthz", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_cors_origins_parsed_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "https://a.example, https://b.example")
    assert Settings().cors_origins == ["https://a.example", "https://b.example"]


def test_prod_requires_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("DATABASE_URL", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError):
            get_settings()
    finally:
        get_settings.cache_clear()
