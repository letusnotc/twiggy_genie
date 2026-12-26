"""POST /api/chat: one Genie turn, streamed as Server-Sent Events.

Events (each `event: <type>` + JSON `data`): conversation, text_delta, text, tool_call,
tool_result, cart, clarify, confirm_action, preview, order, error, done.

GET /api/chat/{id}: the conversation's visible messages, so a page reload can restore them.
"""

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app import db as db_module
from app.agent import llm as llm_module
from app.agent.budget import Metered
from app.agent.orchestrator import run_turn
from app.auth import Principal, current_principal, genie_principal
from app.db import get_db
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

    time_zone: str | None = Field(None, max_length=64, description="The user's, e.g. Asia/Kolkata")

    @model_validator(mode="after")
    def _one_of(self) -> "ChatIn":
        if not self.message and not self.action:
            raise ValueError("send a message or an action")
        return self


@router.post("/chat")
@limiter.limit("20/minute")
async def chat(
    request: Request,
    body: ChatIn,
    p: Principal = Depends(genie_principal),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    db.close()  # auth is done: don't hold a connection for the whole Gemini turn
    # Genie calls the MCP tools with the caller's own token, so it can do exactly what they can.
    bearer = request.headers["authorization"].partition(" ")[2].strip()
    # Resolve now: the stream runs after this handler returns.
    sessions = db_module.get_sessionmaker()
    try:
        llm = Metered(llm_module.get_llm(), sessions, p.user.id)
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
            time_zone=body.time_zone,
        ):
            yield f"event: {e['type']}\ndata: {json.dumps(e, default=str)}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/chat/{conversation_id}")
async def get_conversation(
    conversation_id: uuid.UUID, p: Principal = Depends(current_principal)
) -> dict[str, Any]:
    sessions = db_module.get_sessionmaker()

    def load() -> dict[str, Any] | None:
        with sessions() as db:
            conv = db.get(Conversation, conversation_id)
            if conv is None or conv.user_id != p.user.id:
                return None
            messages = [
                {"role": "user" if c["role"] == "user" else "genie", "text": part["text"]}
                for c in conv.history
                for part in c.get("parts", [])
                if part.get("text") and not part.get("thought")
            ]
            pending = (conv.pending or {}).get("kind", "order") if conv.pending else None
            # events: what the chat showed, cards included (empty for chats from before it was kept)
            return {
                "id": str(conv.id),
                "messages": messages,
                "events": conv.transcript or [],
                "pending": pending,
            }

    out = await run_in_threadpool(load)
    if out is None:
        raise not_found("conversation")  # also for other users' conversations
    return out
