"""POST /api/chat: one Genie turn, streamed as Server-Sent Events.

Events (each `event: <type>` + JSON `data`): conversation, text_delta, text, tool_call,
tool_result, cart, clarify, preview, order, error, done.
"""

import json
import uuid
from collections.abc import AsyncIterator
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator
from starlette.concurrency import run_in_threadpool

from app import db as db_module
from app.agent import llm as llm_module
from app.agent.orchestrator import run_turn
from app.auth import Principal, current_principal
from app.models import Conversation
from app.security import limiter
from app.services.errors import CommerceError, not_found

router = APIRouter(prefix="/api", tags=["genie"])


class ChatIn(BaseModel):
    conversation_id: uuid.UUID | None = None
    message: str | None = Field(None, min_length=1, max_length=2000)
    action: Literal["confirm", "cancel"] | None = Field(
        None, description="The preview card's buttons"
    )

    @model_validator(mode="after")
    def _one_of(self) -> "ChatIn":
        if not self.message and not self.action:
            raise ValueError("send a message or an action")
        return self


@router.post("/chat")
@limiter.limit("20/minute")
async def chat(
    request: Request, body: ChatIn, p: Principal = Depends(current_principal)
) -> StreamingResponse:
    # Genie calls the MCP tools with the caller's own token, so it can do exactly what they can.
    bearer = request.headers["authorization"].partition(" ")[2].strip()
    # Resolve now: the stream runs after this handler returns.
    sessions = db_module.get_sessionmaker()
    try:
        llm = llm_module.get_llm()
    except RuntimeError:
        raise CommerceError(
            "genie_unavailable", "Genie isn't configured (no LLM key)", 503
        ) from None
    if body.conversation_id is not None:
        # Check ownership before streaming starts, so a wrong id gets a real 404.
        def owns() -> bool:
            with sessions() as db:
                conv = db.get(Conversation, body.conversation_id)
                return conv is not None and conv.user_id == p.user.id

        if not await run_in_threadpool(owns):
            raise not_found("conversation")

    async def events() -> AsyncIterator[str]:
        async for e in run_turn(
            sessions=sessions,
            llm=llm,
            user_id=p.user.id,
            bearer=bearer,
            conversation_id=body.conversation_id,
            message=body.message,
            action=body.action,
        ):
            yield f"event: {e['type']}\ndata: {json.dumps(e, default=str)}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
