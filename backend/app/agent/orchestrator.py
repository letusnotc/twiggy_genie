"""Genie's turn loop. The model plans and calls tools; the code owns the decisions that matter.

- The model can't place orders: `place_order` isn't among its tools. When it previews an
  order, the turn ends and the preview is stored server-side. Only a later message that the
  gate classifies as a plain "yes" (or the UI's confirm button) makes the orchestrator call
  `place_order`, with the stored confirmation id.
- Above ₹2,000, the user's budget or a limit they stated in chat, it takes a second yes.
- Destructive calls (cancel_order, clear_cart on a non-empty cart, add_to_cart that would
  empty a cart from another restaurant) don't run when the model asks: the user is asked, and
  the stored call runs only after their yes.
- Allergens and an order-total limit the user states in chat are stored on the conversation
  and added by code to every later search, menu, add and preview, even if the model forgets.
- `ask_user` ends the turn, so the model asks at most one question per turn.
- Each user message gets at most `agent_max_steps` model calls.
"""

import logging
import time
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any, Literal, get_args

from google.genai import types
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.agent.budget import OverBudget, cost_inr
from app.agent.gate import (
    is_hinglish,
    is_no,
    is_question,
    is_yes,
    loosens_limit,
    stated_limit,
)
from app.agent.llm import LLM
from app.agent.prompts import PROMPT_VERSION, SYSTEM_PROMPT
from app.agent.tools import (
    HIDDEN_FROM_MODEL,
    ToolResult,
    TwiggyTools,
    connect,
    for_model,
)
from app.agent.trace import describe
from app.config import get_settings
from app.models import Conversation
from app.schemas import Allergen, normalize_allergens
from app.services.errors import not_found
from app.services.meals import local_now, meal_at

log = logging.getLogger("twiggy.genie")

Event = dict[str, Any]
Action = Literal["confirm", "cancel"]
CART_TOOLS = {"add_to_cart", "update_cart_item", "clear_cart", "view_cart"}
STICKY_TOOLS = {"search_restaurants", "get_menu", "get_usual", "add_to_cart", "preview_order"}
KNOWN_ALLERGENS = set(get_args(Allergen))
MAX_HISTORY = 60  # Content entries kept per conversation
MAX_TRANSCRIPT = 200  # chat events kept for redrawing the chat after a reload
SHOWN = {"text", "preview", "order", "confirm_action", "error"}  # kept as sent


@dataclass
class Turn:
    conversation_id: uuid.UUID
    history: list[types.Content]
    pending: dict[str, Any] | None
    constraints: dict[str, Any]
    sessions: Callable[[], Session]
    message: str = ""  # what the user just said
    transcript: list[dict[str, Any]] = field(default_factory=list)
    model_calls: int = 0
    tool_calls: list[str] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    clarified: bool = False
    started: float = field(default_factory=time.monotonic)

    def tr(self, english: str, hinglish: str) -> str:
        """The app's own sentences, in the language the user writes in."""
        return hinglish if self.constraints.get("hinglish") else english

    def say(self, text: str, for_history: str | None = None) -> Event:
        """`for_history` is what the model will see instead, when the text has private details."""
        part = types.Part(text=for_history or text)
        self.history.append(types.Content(role="model", parts=[part]))
        return {"type": "text", "text": text}

    def show(self, e: Event) -> Event:
        """Note an event the chat displays, so a reload can redraw the chat with its cards."""
        kind, last = e["type"], self.transcript[-1] if self.transcript else None
        if kind == "text_delta" and last and last["type"] == "text_delta":
            last["text"] += e["text"]
        elif kind == "text_delta" or kind in SHOWN:
            self.transcript.append(dict(e))
        elif kind == "tool_call":
            self.transcript.append({"type": kind, "name": e["name"], "args": e["args"]})
        elif kind == "tool_result":  # results can be large (search): keep only the outcome
            self.transcript.append({k: e[k] for k in ("type", "name", "ok", "summary")})
        return e

    def stats(self) -> dict[str, Any]:
        return {
            "model_calls": self.model_calls,
            "tool_calls": len(self.tool_calls),
            "tools": self.tool_calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_inr": round(cost_inr(self.input_tokens, self.output_tokens), 4),
            "latency_ms": round((time.monotonic() - self.started) * 1000),
            "clarified": self.clarified,
            "prompt_version": PROMPT_VERSION,
        }


# ---- persistence -------------------------------------------------------------------------


def _load(sessions: Callable[[], Session], user_id: uuid.UUID, cid: uuid.UUID | None) -> Turn:
    with sessions() as db:
        if cid is None:
            conv = Conversation(user_id=user_id, history=[], pending=None)
            db.add(conv)
            db.commit()
        else:
            conv_or_none = db.get(Conversation, cid)
            if conv_or_none is None or conv_or_none.user_id != user_id:
                raise not_found("conversation")  # also for other users' conversations
            conv = conv_or_none
        return Turn(
            conversation_id=conv.id,
            history=[types.Content.model_validate(c) for c in conv.history],
            pending=conv.pending,
            constraints=dict(conv.constraints or {}),
            sessions=sessions,
            transcript=list(conv.transcript or []),
        )


def _trim(history: list[types.Content]) -> list[types.Content]:
    """Keep the tail, cut at a user text message so tool calls keep their responses."""
    if len(history) <= MAX_HISTORY:
        return history
    for i in range(len(history) - MAX_HISTORY, len(history)):
        c = history[i]
        if c.role == "user" and any(p.text for p in c.parts or []):
            return history[i:]
    return history[-1:]


def _save(sessions: Callable[[], Session], t: Turn) -> None:
    with sessions() as db:
        conv = db.get(Conversation, t.conversation_id)
        assert conv is not None  # noqa: S101 - created or loaded at turn start
        conv.history = [c.model_dump(mode="json", exclude_none=True) for c in _trim(t.history)]
        conv.pending = t.pending
        conv.constraints = t.constraints
        conv.transcript = t.transcript[-MAX_TRANSCRIPT:]
        db.commit()


# ---- the turn ------------------------------------------------------------------------------


async def run_turn(
    *,
    sessions: Callable[[], Session],
    llm: LLM,
    user_id: uuid.UUID,
    bearer: str,
    conversation_id: uuid.UUID | None,
    message: str | None,
    action: Action | None = None,
    time_zone: str | None = None,
) -> AsyncIterator[Event]:
    """Stream events for one user message (or a confirm/cancel button press)."""
    t = await run_in_threadpool(_load, sessions, user_id, conversation_id)
    yield {"type": "conversation", "id": str(t.conversation_id)}
    if message:
        t.message = message
        t.transcript.append({"type": "user", "text": message})
        if (hinglish := is_hinglish(message)) is not None:
            t.constraints["hinglish"] = hinglish
        if limit := stated_limit(message):
            t.constraints["max_total"] = limit
    try:
        async with connect(get_settings().mcp_url, bearer) as tools:
            if t.pending and (action == "confirm" or (message and is_yes(message))):
                t.history.append(_user_text(message or "yes"))
                async for e in _confirm(t, tools):
                    yield t.show(e)
            elif t.pending and (action == "cancel" or (message and is_no(message))):
                t.history.append(_user_text(message or "no"))
                kind = t.pending.get("kind", "order")
                t.pending = None
                yield t.show(
                    t.say(
                        t.tr(
                            "Okay, I won't place it. Want to change anything?",
                            "Theek hai, order place nahi hoga. Kuch change karna hai?",
                        )
                        if kind == "order"
                        else t.tr("Okay, I won't do that.", "Theek hai, rehne dete hain.")
                    )
                )
            elif message:
                previewed = t.pending is not None and t.pending.get("kind", "order") == "order"
                t.pending = None  # anything else moves on from the preview
                t.history.append(_user_text(message))
                async for e in _agent_loop(t, tools, llm, time_zone):
                    yield t.show(e)
                if previewed and is_question(message) and _only_answered(t):
                    async for e in _preview_again(t, tools):
                        yield t.show(e)
            else:
                yield t.show(
                    t.say(
                        t.tr(
                            "There's nothing waiting for your confirmation.",
                            "Abhi confirm karne ke liye kuch nahi hai.",
                        )
                    )
                )
    except OverBudget:
        message = t.tr(
            "Genie has reached today's chat limit. Please try again tomorrow.",
            "Genie ki aaj ki chat limit poori ho gayi. Kal phir try karein.",
        )
        yield {"type": "error", "message": message}
        yield {"type": "done", "stats": t.stats()}
        return
    except Exception:
        # Don't persist a half-finished turn (it could leave a tool call without a response).
        log.exception("genie turn failed conv=%s", t.conversation_id)
        yield {"type": "error", "message": "Genie hit a problem. Please try again."}
        yield {"type": "done", "stats": t.stats()}
        return
    await run_in_threadpool(_save, sessions, t)
    stats = t.stats()
    log.info(
        "genie turn conv=%s model_calls=%d tools=%s in=%d out=%d ms=%d",
        t.conversation_id,
        stats["model_calls"],
        ",".join(t.tool_calls),
        t.input_tokens,
        t.output_tokens,
        stats["latency_ms"],
    )
    yield {"type": "done", "stats": stats}


def _only_answered(t: Turn) -> bool:
    """The model changed nothing and asked nothing back, so a following "yes" can only mean the
    order. If it asked something ("want me to swap it?"), that yes must go to the model."""
    reply = " ".join(p.text or "" for p in t.history[-1].parts or [] if not p.thought)
    return not t.pending and "?" not in reply and set(t.tool_calls) <= {"get_menu", "get_profile"}


async def _preview_again(t: Turn, tools: TwiggyTools) -> AsyncIterator[Event]:
    args = _apply_constraints(t, "preview_order", {})
    yield {"type": "tool_call", "name": "preview_order", "args": args}
    t.tool_calls.append("preview_order")
    r = await tools.call("preview_order", args)
    yield _result_event("preview_order", args, r)
    if r.ok:
        t.pending = _pending_order(r.data)
        yield {"type": "preview", "preview": r.data}
        yield _say_preview(t, r.data)


def _pending_order(preview: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "order",
        "confirmation_id": preview["confirmation_id"],
        "total": preview["total"],
        "requires_ack": preview["requires_high_value_ack"],
    }


def _result_event(name: str, args: dict[str, Any], r: ToolResult) -> Event:
    summary = describe(name, args, r.ok, r.data)
    return {"type": "tool_result", "name": name, "ok": r.ok, "summary": summary, "data": r.data}


def _user_text(text: str) -> types.Content:
    return types.Content(role="user", parts=[types.Part(text=text)])


async def _persist(t: Turn) -> None:
    await run_in_threadpool(_save, t.sessions, t)


async def _confirm(t: Turn, tools: TwiggyTools) -> AsyncIterator[Event]:
    p = t.pending
    assert p is not None  # noqa: S101 - caller checked
    if p.get("kind", "order") == "action":
        async for e in _run_confirmed_action(t, tools, p):
            yield e
        return
    if p["requires_ack"] and not p.get("ack_asked"):
        p["ack_asked"] = True
        yield t.say(
            t.tr(
                f"Just to be sure: the total is ₹{p['total']}, which is above ₹2,000, your budget "
                "or the limit you gave. Reply yes again to place it.",
                f"Ek baar pakka kar lein: total ₹{p['total']} hai, jo ₹2,000, aapke budget ya "
                "aapki limit se zyada hai. Order karne ke liye phir se haan bolein.",
            )
        )
        return
    # Save "no longer pending" before ordering, so a dropped connection or a second click
    # can't reach place_order again with this preview.
    t.pending = None
    await _persist(t)
    t.tool_calls.append("place_order")
    r = await tools.call(
        "place_order",
        {"confirmation_id": p["confirmation_id"], "acknowledge_high_value": p["requires_ack"]},
    )
    if not r.ok and str(r.data.get("error", "")).startswith("confirmation_used"):
        # a duplicate yes (second click, retry): the order exists, show it instead of an error
        latest = await tools.call("track_order", {})
        if latest.ok:
            yield {"type": "order", "order": latest.data}
            yield t.say(
                t.tr("That order is already placed.", "Yeh order pehle hi place ho chuka hai.")
                + f" Order id: {latest.data['id']}."
            )
            return
    if not r.ok:
        yield t.say(
            t.tr(
                f"I couldn't place it ({r.data['error']}). Want me to check the cart again?",
                f"Order place nahi ho paya ({r.data['error']}). Cart dobara check karun?",
            )
        )
        return
    o = r.data
    yield {"type": "order", "order": o}
    yield t.say(
        t.tr(
            f"Order placed with {o['restaurant_name']}! Total ₹{o['total']}, arriving in about "
            f"{o['eta_minutes_remaining']} minutes. Order id: {o['id']}.",
            f"{o['restaurant_name']} se order ho gaya! Total ₹{o['total']}, lagbhag "
            f"{o['eta_minutes_remaining']} minute mein pahunchega. Order id: {o['id']}.",
        )
    )


async def _run_confirmed_action(
    t: Turn, tools: TwiggyTools, p: dict[str, Any]
) -> AsyncIterator[Event]:
    t.pending = None
    name, args = p["name"], p["args"]
    t.tool_calls.append(name)
    yield {"type": "tool_call", "name": name, "args": args}
    r = await tools.call(name, args)
    yield _result_event(name, args, r)
    if not r.ok:
        yield t.say(t.tr("That didn't work", "Yeh nahi ho paya") + f" ({r.data['error']}).")
        return
    if name == "cancel_order":
        yield t.say(
            t.tr(
                f"Done: your order from {r.data['restaurant_name']} is cancelled.",
                f"Ho gaya: {r.data['restaurant_name']} wala order cancel ho gaya.",
            )
        )
        return
    yield {"type": "cart", "cart": r.data}
    if not r.data["items"]:
        yield t.say(t.tr("Done: your cart is empty now.", "Ho gaya: aapka cart ab khaali hai."))
    else:
        yield t.say(
            t.tr(
                f"Done: your cart now has {r.data['item_count']} item(s) from "
                f"{r.data['restaurant_name']}, ₹{r.data['total']}. Want me to show the order?",
                f"Ho gaya: cart mein ab {r.data['restaurant_name']} ke {r.data['item_count']} "
                f"item hain, ₹{r.data['total']}. Order dikhaun?",
            )
        )


def _apply_constraints(t: Turn, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Remember chat-stated allergens and total limit; add them to every later call."""
    if name not in STICKY_TOOLS:
        return args
    args = dict(args)
    said = [a for a in args.get("avoid_allergens") or [] if isinstance(a, str)]
    normalized = normalize_allergens(said)  # "nuts" -> peanut + tree_nut, "milk" -> dairy
    known = [a for a in normalized if a in KNOWN_ALLERGENS] if isinstance(normalized, list) else []
    sticky = sorted(set(t.constraints.get("avoid_allergens", [])) | set(known))
    if sticky:
        t.constraints["avoid_allergens"] = sticky
    if sticky or said:  # unknown names still go through, so the tool reports them
        args["avoid_allergens"] = sorted(set(sticky) | set(said))
    if name == "preview_order":
        if args.get("max_total") is not None:
            try:
                limit = int(args["max_total"])
            except (TypeError, ValueError):
                limit = -1  # let the tool reject it
            old = t.constraints.get("max_total")
            # The model may tighten the limit, but only the user's own words can loosen it.
            if old and (limit == 0 or limit > old) and not loosens_limit(t.message, limit):
                limit = old
            if limit >= 0:
                t.constraints["max_total"] = limit
        if t.constraints.get("max_total"):
            args["max_total"] = t.constraints["max_total"]
    return args


async def _needs_confirmation(
    t: Turn, tools: TwiggyTools, name: str, args: dict[str, Any]
) -> tuple[str | None, Any]:
    """For a destructive call: (question to ask the user, None) to hold it until they say yes,
    or (None, result) when it already ran or had nothing to destroy."""
    if name == "cancel_order":
        o = await tools.call("track_order", {"order_id": str(args.get("order_id", ""))})
        if not o.ok:
            return None, o
        total, rest = o.data["total"], o.data["restaurant_name"]
        return t.tr(
            f"Cancel your ₹{total} order from {rest}?",
            f"{rest} ka ₹{total} wala order cancel karein?",
        ), None
    if name == "clear_cart":
        c = await tools.call("view_cart", {})
        if c.ok and c.data["items"]:
            n, rest, total = (c.data[k] for k in ("item_count", "restaurant_name", "total"))
            return t.tr(
                f"Remove all {n} item(s) from {rest} (₹{total}) from your cart?",
                f"Cart se {rest} ke saare {n} item (₹{total}) hata dein?",
            ), None
        return None, None
    if name == "add_to_cart" and args.get("replace_cart"):
        # Try without emptying anything: fine if the cart is empty or from the same restaurant.
        r = await tools.call("add_to_cart", {**args, "replace_cart": False})
        if r.ok or not str(r.data.get("error", "")).startswith("cart_has_other_restaurant"):
            return None, r
        c = await tools.call("view_cart", {})
        n, rest = (c.data.get(k, "") for k in ("item_count", "restaurant_name"))
        return t.tr(
            f"Your cart has {n} item(s) from {rest}. Empty it and start a new cart with this dish?",
            f"Cart mein {rest} ke {n} item hain. Unhe hatakar is dish se naya cart banayein?",
        ), None
    return None, None


def _config(
    tools: TwiggyTools, time_zone: str | None, hinglish: bool
) -> types.GenerateContentConfig:
    prompt = SYSTEM_PROMPT
    if not hinglish:  # short messages ("something nice") sometimes got Hinglish replies
        prompt += (
            "\n## Language now\nReply in English unless the user writes in another language.\n"
        )
    if time_zone:
        now = local_now(time_zone)
        prompt += (
            f"\n## Now\nThe user's local time is {now:%A %H:%M} ({meal_at(now.hour)}). If they ask "
            "what to eat now without naming a dish, suggest food that suits this time.\n"
        )
    return types.GenerateContentConfig(
        system_instruction=prompt,
        tools=[types.Tool(function_declarations=tools.declarations)],
        max_output_tokens=4096,  # thinking included; replies are a few sentences
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        thinking_config=types.ThinkingConfig(
            thinking_level=types.ThinkingLevel(get_settings().gemini_thinking_level)
        ),
    )


async def _agent_loop(
    t: Turn, tools: TwiggyTools, llm: LLM, time_zone: str | None
) -> AsyncIterator[Event]:
    config = _config(tools, time_zone, bool(t.constraints.get("hinglish")))
    allowed = {d.name for d in tools.declarations}
    steps = get_settings().agent_max_steps
    for step in range(1, steps + 1):
        if step == steps:  # out of steps: end with an offer or a preview, not an apology
            config.tool_config = types.ToolConfig(
                function_calling_config=types.FunctionCallingConfig(
                    mode=types.FunctionCallingConfigMode.ANY,
                    allowed_function_names=["ask_user", "preview_order"],
                )
            )
        t.model_calls += 1
        parts: list[types.Part] = []
        usage = None
        said_something = False
        async for chunk in llm.stream(t.history, config):
            usage = chunk.usage_metadata or usage
            for cand in chunk.candidates or []:
                for part in (cand.content.parts if cand.content else None) or []:
                    parts.append(part)
                    if part.text and not part.thought:
                        said_something = True
                        yield {"type": "text_delta", "text": part.text}
        if usage:
            t.input_tokens += usage.prompt_token_count or 0
            t.output_tokens += (usage.candidates_token_count or 0) + (
                usage.thoughts_token_count or 0
            )
        calls = [p.function_call for p in parts if p.function_call]
        if not calls and not said_something:  # blocked or empty reply: don't leave silence
            yield t.say(
                t.tr(
                    "Sorry, I didn't get that. Could you say it another way?",
                    "Sorry, samajh nahi aaya. Thoda alag tarah se bolenge?",
                )
            )
            return
        t.history.append(types.Content(role="model", parts=parts))
        if not calls:
            return

        responses: list[types.Part] = []
        closing: str | None = None
        previewed: dict[str, Any] | None = None
        result: dict[str, Any]
        for fc in calls:
            name = fc.name or ""
            args = _apply_constraints(t, name, dict(fc.args or {}))
            yield {"type": "tool_call", "name": name, "args": args}
            question, done = (
                await _needs_confirmation(t, tools, name, args)
                if name in allowed and closing is None
                else (None, None)
            )
            if closing is not None:  # already asking the user something: run nothing more
                result = {"status": "skipped: waiting for the user's reply"}
            elif question:
                t.pending = {"kind": "action", "name": name, "args": args}
                closing = question + t.tr(
                    " Reply yes to go ahead.", " Aage badhne ke liye haan bolein."
                )
                yield {"type": "confirm_action", "question": closing}
                result = {"status": "held: the app asked the user to confirm"}
            elif done is not None:  # ran (or failed) while checking whether to ask
                t.tool_calls.append(name)
                yield _result_event(name, args, done)
                if done.ok and name in CART_TOOLS:
                    yield {"type": "cart", "cart": done.data}
                result = for_model(done.data) if done.ok else done.data
            elif name == "ask_user":
                t.clarified = True
                closing = str(args.get("question", "")).strip() or t.tr(
                    "Could you tell me more?", "Thoda aur bataiye?"
                )
                yield {"type": "clarify", "question": closing}
                result = {"status": "asked; wait for the user's reply"}
            elif name in HIDDEN_FROM_MODEL or name not in allowed:
                result = {"error": "not_available: orders are placed after the user confirms"}
            else:
                t.tool_calls.append(name)
                r = await tools.call(name, args)
                yield _result_event(name, args, r)
                if r.ok and name in CART_TOOLS:
                    yield {"type": "cart", "cart": r.data}
                if r.ok and name == "preview_order":
                    t.pending = _pending_order(r.data)
                    yield {"type": "preview", "preview": r.data}
                    closing, previewed = _preview_text(t, r.data), r.data
                result = for_model(r.data) if r.ok else r.data
            responses.append(
                types.Part(
                    function_response=types.FunctionResponse(id=fc.id, name=name, response=result)
                )
            )
        t.history.append(types.Content(role="user", parts=responses))
        if closing is not None:  # a question or a preview: the user speaks next
            yield _say_preview(t, previewed) if previewed else t.say(closing)
            return

    yield t.say(
        t.tr(
            "Sorry, I couldn't finish that. Could you say it a bit differently?",
            "Sorry, yeh poora nahi ho paya. Thoda alag tarah se bolenge?",
        )
    )


def _say_preview(t: Turn, p: dict[str, Any]) -> Event:
    """Shows the delivery address to the user; the model's history gets the text without it."""
    return t.say(_preview_text(t, p), _preview_text(t, {**p, "deliver_to": ""}))


def _preview_text(t: Turn, p: dict[str, Any]) -> str:
    lines = "\n".join(f"- {i['quantity']} × {i['name']}: ₹{i['line_total']}" for i in p["items"])
    rest, total, eta, to = (p[k] for k in ("restaurant_name", "total", "eta_minutes", "deliver_to"))
    text = t.tr(
        f"Here's your order from {rest}:\n{lines}\nTotal ₹{total}, arriving in about {eta} "
        f"minutes, to {to or 'your saved address'}.\n",
        f"{rest} se aapka order:\n{lines}\nTotal ₹{total}, lagbhag {eta} minute mein, "
        f"{to or 'aapke saved address'} par.\n",
    )
    if p["requires_high_value_ack"]:
        text += t.tr(
            "This is above ₹2,000 or your budget, so I'll ask you to confirm twice.\n",
            "Yeh ₹2,000 ya aapke budget se zyada hai, isliye do baar confirm karna hoga.\n",
        )
    return text + t.tr(
        "Reply **yes** to place it, or tell me what to change.",
        "Order karne ke liye **haan** bolein, ya batayein kya badalna hai.",
    )
