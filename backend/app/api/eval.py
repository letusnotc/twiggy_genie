from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.auth import issue_token
from app.config import get_settings
from app.db import get_db
from app.models import User
from app.schemas import CITY_CENTERS, EvalProfileIn, EvalTokenOut
from app.security import ip_key, limiter

router = APIRouter(prefix="/api/eval", tags=["eval"])


@router.post("/token")
@limiter.limit("30/minute", key_func=ip_key)
def eval_token(
    request: Request, body: EvalProfileIn, db: Session = Depends(get_db)
) -> EvalTokenOut:
    """Create a fresh throwaway user with this profile; return its MCP bearer token."""
    lat, lng = CITY_CENTERS[body.city]
    user = User(
        name="eval user",
        is_eval=True,
        address=f"{body.city} city centre",
        lat=lat,
        lng=lng,
        **body.model_dump(),
    )
    db.add(user)
    db.flush()
    raw, _ = issue_token(db, user.id, "eval", timedelta(hours=get_settings().eval_token_ttl_hours))
    db.commit()
    return EvalTokenOut(token=raw)
