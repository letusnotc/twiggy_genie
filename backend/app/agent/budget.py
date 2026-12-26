"""A daily spending cap on the paid model, per user and for the whole app.

Rate limits alone don't protect the bill: accounts and eval tokens are free to create, so
someone could spread calls over many of them. Every model call goes through `Metered`.
"""

import uuid
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime

from google.genai import types
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.agent.llm import LLM
from app.config import get_settings
from app.models import LlmUsage

# Booked before each call and corrected after it, so parallel calls and callers who hang up
# early still count.
RESERVED_INPUT = 10_000


class OverBudget(Exception):
    pass


def cost_inr(input_tokens: int, output_tokens: int) -> float:
    s = get_settings()
    usd = (input_tokens * s.llm_usd_per_m_input + output_tokens * s.llm_usd_per_m_output) / 1e6
    return usd * s.usd_inr


def _add(db: Session, user_id: uuid.UUID, input_tokens: int, output_tokens: int) -> None:
    row = insert(LlmUsage).values(
        day=datetime.now(UTC).date(),
        user_id=user_id,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )
    db.execute(
        row.on_conflict_do_update(
            index_elements=["day", "user_id"],
            set_={
                "input_tokens": LlmUsage.input_tokens + row.excluded.input_tokens,
                "output_tokens": LlmUsage.output_tokens + row.excluded.output_tokens,
            },
        )
    )
    db.commit()


def _spent(db: Session, user_id: uuid.UUID | None = None) -> float:
    q = select(
        func.coalesce(func.sum(LlmUsage.input_tokens), 0),
        func.coalesce(func.sum(LlmUsage.output_tokens), 0),
    ).where(LlmUsage.day == datetime.now(UTC).date())
    if user_id is not None:
        q = q.where(LlmUsage.user_id == user_id)
    i, o = db.execute(q).one()
    return cost_inr(int(i), int(o))


class Metered:
    """An LLM that counts its tokens and refuses once today's budget is used up."""

    def __init__(self, llm: LLM, sessions: Callable[[], Session], user_id: uuid.UUID) -> None:
        self.llm, self.sessions, self.user_id = llm, sessions, user_id

    def _reserve(self) -> None:
        s = get_settings()
        with self.sessions() as db:
            if (
                _spent(db, self.user_id) >= s.llm_user_daily_inr
                or _spent(db) >= s.llm_total_daily_inr
            ):
                raise OverBudget
            _add(db, self.user_id, RESERVED_INPUT, 0)

    def _correct(self, input_tokens: int, output_tokens: int) -> None:
        with self.sessions() as db:
            _add(db, self.user_id, input_tokens - RESERVED_INPUT, output_tokens)

    async def stream(
        self, contents: list[types.Content], config: types.GenerateContentConfig
    ) -> AsyncIterator[types.GenerateContentResponse]:
        await run_in_threadpool(self._reserve)
        usage = None
        async for chunk in self.llm.stream(contents, config):
            usage = chunk.usage_metadata or usage
            yield chunk
        if usage:
            await run_in_threadpool(
                self._correct,
                usage.prompt_token_count or 0,
                (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0),
            )
