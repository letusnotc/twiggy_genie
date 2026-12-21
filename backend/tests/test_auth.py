from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.auth import hash_token
from app.models import ApiToken, User
from tests.conftest import signup_payload


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_signup_login_me(client: TestClient) -> None:
    body = signup_payload(email="Asha.Test@Example.com")
    r = client.post("/api/auth/signup", json=body)
    assert r.status_code == 201, r.text
    assert r.json()["user"]["email"] == "asha.test@example.com"
    assert "password" not in r.text

    login = client.post(
        "/api/auth/login", json={"email": "ASHA.test@example.com", "password": body["password"]}
    )
    assert login.status_code == 200
    me = client.get("/api/me", headers=_auth(login.json()["token"])).json()
    assert me["diet"] == "veg" and me["allergens"] == ["peanut"] and me["budget"] == 400


def test_password_and_token_stored_hashed(client: TestClient, engine: Engine) -> None:
    body = signup_payload()
    token = client.post("/api/auth/signup", json=body).json()["token"]
    with Session(engine) as db:
        user = db.scalars(select(User).where(User.email == body["email"])).one()
        assert user.password_hash and user.password_hash.startswith("$argon2")
        assert str(body["password"]) not in user.password_hash
        stored = db.scalars(select(ApiToken.token_hash).where(ApiToken.user_id == user.id)).one()
        assert stored == hash_token(token) and token not in stored


def test_duplicate_email_rejected(client: TestClient) -> None:
    body = signup_payload()
    assert client.post("/api/auth/signup", json=body).status_code == 201
    assert client.post("/api/auth/signup", json=body).status_code == 409


def test_wrong_password_and_unknown_email_look_the_same(client: TestClient) -> None:
    body = signup_payload()
    client.post("/api/auth/signup", json=body)
    wrong = client.post("/api/auth/login", json={"email": body["email"], "password": "nope-nope"})
    unknown = client.post(
        "/api/auth/login", json={"email": "nobody@example.com", "password": "nope-nope"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_rejects_bad_tokens(client: TestClient) -> None:
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers=_auth("tg_madeup")).status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Basic abc"}).status_code == 401


def test_logout_revokes_token(client: TestClient) -> None:
    token = client.post("/api/auth/signup", json=signup_payload()).json()["token"]
    assert client.post("/api/auth/logout", headers=_auth(token)).status_code == 204
    assert client.get("/api/me", headers=_auth(token)).status_code == 401


def test_profile_update_and_validation(client: TestClient) -> None:
    token = client.post("/api/auth/signup", json=signup_payload()).json()["token"]
    r = client.patch(
        "/api/me",
        headers=_auth(token),
        json={"diet": "Jain", "allergens": ["Nuts", "milk"], "city": "bangalore", "budget": 900},
    )
    assert r.status_code == 200, r.text
    assert r.json()["diet"] == "jain"
    assert r.json()["allergens"] == ["dairy", "peanut", "tree_nut"]
    assert r.json()["city"] == "Bengaluru"
    bad = [{"diet": "carnivore"}, {"city": "Atlantis"}, {"budget": -5}, {"is_eval": True}]
    for patch in bad:
        assert client.patch("/api/me", headers=_auth(token), json=patch).status_code == 422


def test_mcp_token_needs_session_and_works_for_reads(client: TestClient) -> None:
    session = client.post("/api/auth/signup", json=signup_payload()).json()["token"]
    mcp = client.post("/api/me/mcp-tokens", headers=_auth(session))
    assert mcp.status_code == 201
    mcp_token = mcp.json()["token"]
    assert client.get("/api/me", headers=_auth(mcp_token)).status_code == 200
    # a (possibly leaked) MCP token can't mint more tokens or edit the profile
    assert client.post("/api/me/mcp-tokens", headers=_auth(mcp_token)).status_code == 403
    assert client.patch("/api/me", headers=_auth(mcp_token), json={"budget": 1}).status_code == 403


def test_users_are_isolated(client: TestClient) -> None:
    a = client.post("/api/auth/signup", json=signup_payload(name="A")).json()
    b = client.post("/api/auth/signup", json=signup_payload(name="B")).json()
    assert client.get("/api/me", headers=_auth(a["token"])).json()["id"] == a["user"]["id"]
    assert client.get("/api/me", headers=_auth(b["token"])).json()["id"] == b["user"]["id"]


def test_signup_rate_limited(client: TestClient) -> None:
    codes = [client.post("/api/auth/signup", json=signup_payload()).status_code for _ in range(6)]
    assert codes[:5] == [201] * 5 and codes[5] == 429


def test_unknown_allergen_rejected(client: TestClient) -> None:
    r = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["sesame"], "city": "Bengaluru", "budget": 500},
    )
    assert r.status_code == 422
