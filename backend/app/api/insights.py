"""The analysis page: numbers from the user's orders, and Genie's take on them."""

import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app import db as db_module
from app.agent import llm as llm_module
from app.agent.budget import Metered
from app.agent.story import write_story
from app.auth import Principal, current_principal, genie_principal
from app.commerce_schemas import InsightsOut, PickOut, StoryOut, SuggestionsOut
from app.db import get_db
from app.security import limiter
from app.services import insights, meals
from app.services.errors import CommerceError

router = APIRouter(prefix="/api", tags=["insights"])
log = logging.getLogger("twiggy.genie")

TimeZone = Annotated[str | None, Query(max_length=64, description="IANA name; default India")]

# One Gemini call per user until they order again or edit their profile.
# shortcut: kept in this process, lost on restart; use a table if there are several instances.
_stories: dict[uuid.UUID, tuple[tuple[object, ...], StoryOut]] = {}
MAX_STORIES = 1000


@router.get("/suggestions")
def get_suggestions(
    time_zone: TimeZone = None,
    p: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> SuggestionsOut:
    return meals.suggestions(db, p.user, time_zone)


@router.get("/insights")
def get_insights(
    time_zone: TimeZone = None,
    p: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> InsightsOut:
    return insights.insights(db, p.user, time_zone)


@router.post("/insights/story")
@limiter.limit("5/minute")
async def get_story(
    request: Request,
    time_zone: TimeZone = None,
    p: Principal = Depends(genie_principal),
    db: Session = Depends(get_db),
) -> StoryOut:
    db.close()  # don't hold a connection during the Gemini call
    u = p.user
    sessions = db_module.get_sessionmaker()

    def load() -> tuple[InsightsOut, list[PickOut]]:
        with sessions() as s:
            stats = insights.insights(s, u, time_zone)
            return stats, meals.best_dishes(s, u, 8, skip=insights.ordered_dishes(s, u))

    stats, not_tried = await run_in_threadpool(load)
    key = (stats.orders, stats.last_order_at, u.diet, tuple(u.allergens), u.city, u.budget)
    if (hit := _stories.get(u.id)) and hit[0] == key:
        return hit[1]
    try:
        story = await write_story(Metered(llm_module.get_llm(), sessions, u.id), stats, not_tried)
    except Exception:
        log.exception("story failed")
        raise CommerceError(
            "genie_unavailable", "Genie couldn't write your story just now", 503
        ) from None
    if len(_stories) >= MAX_STORIES:
        _stories.pop(next(iter(_stories)))  # the oldest
    _stories[u.id] = (key, story)
    return story
