from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import (
    Principal,
    current_principal,
    hash_password,
    issue_token,
    require_session,
    verify_password,
)
from app.config import get_settings
from app.db import get_db
from app.models import User
from app.schemas import (
    CITY_CENTERS,
    LoginIn,
    ProfilePatch,
    SessionOut,
    SignupIn,
    TokenOut,
    UserOut,
    check_address,
)
from app.security import ip_key, limiter

router = APIRouter(prefix="/api", tags=["auth"])


def _session(db: Session, user: User) -> SessionOut:
    raw, exp = issue_token(
        db, user.id, "session", timedelta(hours=get_settings().session_ttl_hours)
    )
    db.commit()
    return SessionOut(token=raw, expires_at=exp, user=UserOut.model_validate(user))


@router.post("/auth/signup", status_code=201)
@limiter.limit("5/minute", key_func=ip_key)
def signup(request: Request, body: SignupIn, db: Session = Depends(get_db)) -> SessionOut:
    email = body.email.lower()
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(409, "email already registered")
    lat, lng = CITY_CENTERS[body.city]
    user = User(
        email=email,
        password_hash=hash_password(body.password),
        **body.model_dump(exclude={"email", "password"}),
        lat=lat,
        lng=lng,
    )
    db.add(user)
    db.flush()
    return _session(db, user)


@router.post("/auth/login")
@limiter.limit("10/minute", key_func=ip_key)
def login(request: Request, body: LoginIn, db: Session = Depends(get_db)) -> SessionOut:
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not verify_password(user.password_hash if user else None, body.password) or user is None:
        raise HTTPException(401, "wrong email or password")
    return _session(db, user)


@router.post("/auth/logout", status_code=204)
def logout(p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> Response:
    p.token.revoked_at = datetime.now(UTC)  # same request-scoped session as current_principal
    db.commit()
    return Response(status_code=204)


@router.get("/me")
def me(p: Principal = Depends(current_principal)) -> UserOut:
    return UserOut.model_validate(p.user)


@router.patch("/me")
def update_me(
    body: ProfilePatch, p: Principal = Depends(require_session), db: Session = Depends(get_db)
) -> UserOut:
    user = p.user
    for field, value in body.model_dump(exclude_unset=True).items():
        if value is None:
            raise HTTPException(422, f"{field} cannot be null")
        setattr(user, field, value)
    try:
        check_address(user.address, user.city)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None  # nothing committed
    if body.city is not None:
        # shortcut: delivery point = city centre; add geocoding when addresses matter for ETA
        user.lat, user.lng = CITY_CENTERS[body.city]
    db.commit()
    return UserOut.model_validate(user)


@router.post("/me/mcp-tokens", status_code=201)
@limiter.limit("10/minute")
def create_mcp_token(
    request: Request, p: Principal = Depends(require_session), db: Session = Depends(get_db)
) -> TokenOut:
    raw, exp = issue_token(db, p.user.id, "mcp", timedelta(days=get_settings().mcp_token_ttl_days))
    db.commit()
    return TokenOut(token=raw, expires_at=exp)
