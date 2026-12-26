"""Passwords (argon2) and opaque bearer tokens (only their SHA-256 is stored)."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import ApiToken, User

_hasher = PasswordHasher()
# Verified against when the email is unknown, so login timing doesn't reveal which emails exist.
_DUMMY_HASH = _hasher.hash("not-a-real-password")

TOKEN_PREFIX = "tg_"  # noqa: S105 - a prefix, not a secret


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def issue_token(db: Session, user_id: uuid.UUID, kind: str, ttl: timedelta) -> tuple[str, datetime]:
    raw = TOKEN_PREFIX + secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + ttl
    db.add(ApiToken(user_id=user_id, token_hash=hash_token(raw), kind=kind, expires_at=expires_at))
    return raw, expires_at


@dataclass
class Principal:
    user: User
    token: ApiToken


def _unauthorized(detail: str = "invalid or expired token") -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def resolve_token(db: Session, raw: str) -> Principal | None:
    """Look up a raw bearer token; None if unknown, revoked or expired."""
    if not raw.startswith(TOKEN_PREFIX) or len(raw) > 100:
        return None
    row = db.execute(
        select(ApiToken, User)
        .join(User, User.id == ApiToken.user_id)
        .where(ApiToken.token_hash == hash_token(raw))
    ).first()
    if row is None:
        return None
    token, user = row
    if token.revoked_at is not None or token.expires_at <= datetime.now(UTC):
        return None
    return Principal(user=user, token=token)


def current_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    scheme, _, raw = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not raw:
        raise _unauthorized("missing bearer token")
    principal = resolve_token(db, raw.strip())
    if principal is None:
        raise _unauthorized()
    return principal


def genie_principal(principal: Principal = Depends(current_principal)) -> Principal:
    # An MCP token is for a user's own AI client. A leaked one can't spend our model budget.
    if principal.token.kind == "mcp":
        raise HTTPException(403, "MCP tokens can't chat with Genie; use the tools at /mcp")
    return principal


def require_session(principal: Principal = Depends(current_principal)) -> Principal:
    # MCP/eval tokens can't mint more tokens or change the account: a leaked one stays contained.
    if principal.token.kind != "session":
        raise HTTPException(403, "this action needs a logged-in session")
    return principal
