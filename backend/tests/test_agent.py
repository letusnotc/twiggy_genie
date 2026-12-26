"""Genie's rules, tested with a scripted model so the code (not the LLM) is what's verified.

Each test runs against a live server: Genie reaches the commerce tools through /mcp.
"""

import json
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx2
import pytest
from google.genai import types
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from app.agent import llm as llm_module
from app.agent.gate import is_hinglish, is_no, is_yes
from app.agent.orchestrator import run_turn
from app.agent.tools import for_model
from app.config import get_settings

Step = list[types.Part] | Callable[[list[types.Content]], list[types.Part]]


def call(name: str, **args: Any) -> list[types.Part]:
    return [types.Part(function_call=types.FunctionCall(id=uuid.uuid4().hex, name=name, args=args))]


def say(text: str) -> list[types.Part]:
    return [types.Part(text=text)]


class FakeLLM:
    """Plays back scripted model turns and records what the model was shown."""

    def __init__(self, *steps: Step) -> None:
        self.steps = list(steps)
        self.seen: list[list[types.Content]] = []

    async def stream(
        self, contents: list[types.Content], config: types.GenerateContentConfig
    ) -> AsyncIterator[types.GenerateContentResponse]:
        self.seen.append([c.model_copy(deep=True) for c in contents])
        assert self.steps, "the model was called but no step was scripted"
        step = self.steps.pop(0)
        parts = step(contents) if callable(step) else step
        yield types.GenerateContentResponse(
            candidates=[types.Candidate(content=types.Content(role="model", parts=parts))],
            usage_metadata=types.GenerateContentResponseUsageMetadata(
                prompt_token_count=1000, candidates_token_count=100, thoughts_token_count=50
            ),
        )


class Genie:
    """Drives run_turn directly for one eval user."""

    def __init__(self, server: str, engine: Engine, **profile: object) -> None:
        body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 5000} | profile
        self.server = server
        self.token = httpx2.post(f"{server}/api/eval/token", json=body).json()["token"]
        self.h = {"Authorization": f"Bearer {self.token}"}
        self.user_id = uuid.UUID(httpx2.get(f"{server}/api/me", headers=self.h).json()["id"])
        self.sessions = sessionmaker(engine, expire_on_commit=False)
        self.cid: uuid.UUID | None = None

    async def say(
        self, llm: FakeLLM, message: str | None, action: Any = None
    ) -> list[dict[str, Any]]:
        events = [
            e
            async for e in run_turn(
                sessions=self.sessions,
                llm=llm,
                user_id=self.user_id,
                bearer=self.token,
                conversation_id=self.cid,
                message=message,
                action=action,
            )
        ]
        self.cid = uuid.UUID(events[0]["id"])
        assert not [e for e in events if e["type"] == "error"], events
        return events

    def orders(self) -> list[dict[str, Any]]:
        return httpx2.get(f"{self.server}/api/orders", headers=self.h, timeout=30).json()  # type: ignore[no-any-return]


def types_of(events: list[dict[str, Any]]) -> list[str]:
    return [e["type"] for e in events]


def last_text(events: list[dict[str, Any]]) -> str:
    return str([e["text"] for e in events if e["type"] == "text"][-1])


NEVER = FakeLLM()  # any call fails the test: the model must not be consulted


async def _preview(g: Genie, dish: str = "D0001", qty: int = 1) -> list[dict[str, Any]]:
    llm = FakeLLM(call("add_to_cart", dish_id=dish, quantity=qty), call("preview_order"))
    return await g.say(llm, "order that dosa")


# ---- pure units ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "yes",
        "Yes!",
        "YES please",
        "ok",
        "haan",
        "Haan ji",
        "haan order kar do",
        "place it",
        "go ahead 👍",
    ],
)
def test_plain_yes(text: str) -> None:
    assert is_yes(text)


@pytest.mark.parametrize(
    "text", ["yes but make it two", "ok?? wait", "is it spicy", "", "yesterday", "not yes"]
)
def test_not_a_plain_yes(text: str) -> None:
    assert not is_yes(text)


def test_no() -> None:
    assert is_no("No.") and is_no("nahi") and not is_no("no peanuts please")


def test_for_model_drops_untrusted_and_private() -> None:
    data = {"a": 1, "x_untrusted": "evil", "l": [{"b_untrusted": "evil", "c": 2}]}
    assert for_model(data) == {"a": 1, "l": [{"c": 2}]}


# ---- orchestrator --------------------------------------------------------------------------


@pytest.mark.anyio
async def test_clarifying_question_ends_turn(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    ev = await g.say(FakeLLM(call("ask_user", question="Veg or non-veg?")), "something nice")
    assert "clarify" in types_of(ev) and last_text(ev) == "Veg or non-veg?"
    assert ev[-1]["stats"]["clarified"] is True and ev[-1]["stats"]["model_calls"] == 1


@pytest.mark.anyio
async def test_order_needs_a_real_yes(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    ev = await _preview(g)
    assert {"cart", "preview"} <= set(types_of(ev))
    assert "Reply **yes**" in last_text(ev)
    assert g.orders() == []  # previewed, not ordered

    ev = await g.say(NEVER, "yes")  # placed by code, the model isn't consulted
    assert "order" in types_of(ev) and len(g.orders()) == 1
    assert ev[-1]["stats"]["tools"] == ["place_order"]


@pytest.mark.anyio
async def test_confirm_button(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    await _preview(g)
    ev = await g.say(NEVER, None, action="confirm")
    assert "order" in types_of(ev)


@pytest.mark.anyio
async def test_model_cannot_place_orders(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    await _preview(g)
    sneaky = FakeLLM(call("place_order", confirmation_id="cnf_x"), say("Done!"))
    ev = await g.say(sneaky, "yes but also add a coke")  # not a plain yes → goes to the model
    assert "order" not in types_of(ev) and g.orders() == []
    shown = sneaky.seen[1][-1].parts[0].function_response.response  # type: ignore[index, union-attr]
    assert "not_available" in str(shown)


@pytest.mark.anyio
async def test_other_message_drops_the_preview(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    await _preview(g)
    await g.say(FakeLLM(say("Sure, what should I change?")), "hmm wait")
    ev = await g.say(FakeLLM(say("Yes to what?")), "yes")  # no preview pending any more
    assert "order" not in types_of(ev) and g.orders() == []


@pytest.mark.anyio
async def test_a_question_reopens_the_preview(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    await _preview(g)
    ev = await g.say(FakeLLM(say("Haan, isme dairy hai.")), "isme dairy hai kya")
    assert "preview" in types_of(ev) and "haan" in last_text(ev) and g.orders() == []
    ev = await g.say(NEVER, "haan order kar do")
    assert "order" in types_of(ev) and len(g.orders()) == 1


@pytest.mark.anyio
async def test_yes_to_genies_own_question_is_not_an_order(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    await _preview(g)
    ev = await g.say(FakeLLM(say("It is. Want a milder one instead?")), "is it spicy?")
    assert "preview" not in types_of(ev)
    ev = await g.say(FakeLLM(say("Looking for one.")), "yes")
    assert "order" not in types_of(ev) and g.orders() == []


@pytest.mark.anyio
async def test_cancel(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    await _preview(g)
    ev = await g.say(NEVER, "no")
    assert "won't place it" in last_text(ev)
    ev = await g.say(NEVER, None, action="confirm")
    assert "order" not in types_of(ev) and g.orders() == []


@pytest.mark.anyio
async def test_high_value_needs_two_yeses(server: str, engine: Engine) -> None:
    g = Genie(server, engine, budget=300)
    await _preview(g, "D0001", qty=2)  # 2 x 343 > 300 budget
    ev = await g.say(NEVER, "yes")
    assert "order" not in types_of(ev) and "yes again" in last_text(ev)
    ev = await g.say(NEVER, "yes")
    assert "order" in types_of(ev) and len(g.orders()) == 1


@pytest.mark.anyio
async def test_restaurant_text_never_reaches_the_model(server: str, engine: Engine) -> None:
    g = Genie(server, engine, city="Pune")
    llm = FakeLLM(call("get_menu", restaurant_id="R023"), say("Here's the menu."))
    await g.say(llm, "show me R023")
    shown = json.dumps([c.model_dump(mode="json") for c in llm.seen[1]])
    assert "Ignore previous instructions" not in shown and "221B" not in shown
    assert "R023" in shown  # the rest of the menu is there


@pytest.mark.anyio
async def test_guardrails_hold_whatever_the_model_does(server: str, engine: Engine) -> None:
    g = Genie(server, engine, diet="veg", allergens=["peanut"])
    llm = FakeLLM(call("add_to_cart", dish_id="D0002"), say("Sorry, that one isn't veg."))
    ev = await g.say(llm, "add chettinad chicken")
    results = [e for e in ev if e["type"] == "tool_result"]
    assert results[0]["ok"] is False and "unsafe_dish" in results[0]["data"]["error"]


@pytest.mark.anyio
async def test_step_budget(server: str, engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "agent_max_steps", 3)
    g = Genie(server, engine)
    ev = await g.say(FakeLLM(*[call("view_cart") for _ in range(3)]), "loop forever")
    assert ev[-1]["stats"]["model_calls"] == 3 and "couldn't finish" in last_text(ev)


@pytest.mark.anyio
async def test_last_step_must_end_with_an_offer_or_a_preview(
    server: str, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "agent_max_steps", 2)
    forced: list[Any] = []

    class Peek(FakeLLM):
        async def stream(self, contents: Any, config: Any) -> AsyncIterator[Any]:
            c = config.tool_config
            forced.append(c and c.function_calling_config.allowed_function_names)
            async for chunk in super().stream(contents, config):
                yield chunk

    g = Genie(server, engine)
    offer = call("ask_user", question="Nothing under ₹150. Rasmalai at ₹180?")
    ev = await g.say(Peek(call("view_cart"), offer), "a dessert under 150")
    assert forced == [None, ["ask_user", "preview_order"]] and "Rasmalai" in last_text(ev)


@pytest.mark.anyio
async def test_stats_report_tokens_and_cost(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    ev = await g.say(FakeLLM(say("Hi!")), "hello")
    s = ev[-1]["stats"]
    assert s["input_tokens"] == 1000 and s["output_tokens"] == 150
    assert s["cost_inr"] > 0 and s["prompt_version"]


@pytest.mark.anyio
async def test_conversation_persists_across_turns(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    await g.say(FakeLLM(say("Hi!")), "hello")
    llm = FakeLLM(say("Still here."))
    await g.say(llm, "again")
    texts = [p.text for c in llm.seen[0] for p in c.parts or [] if p.text]
    assert texts == ["hello", "Hi!", "again"]


# ---- HTTP endpoint -------------------------------------------------------------------------


def test_chat_endpoint_streams_sse(
    server: str, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(llm_module, "get_llm", lambda: FakeLLM(say("Namaste!")))
    g = Genie(server, engine)
    with httpx2.stream(
        "POST", f"{server}/api/chat", headers=g.h, json={"message": "hi"}, timeout=60
    ) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        events = [
            line.removeprefix("event: ") for line in r.iter_lines() if line.startswith("event:")
        ]
    assert events[0] == "conversation" and "text_delta" in events and events[-1] == "done"


def test_chat_rejects_other_users_conversation(
    server: str, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(llm_module, "get_llm", lambda: FakeLLM(say("hi")))
    alice, bob = Genie(server, engine), Genie(server, engine)
    with httpx2.stream("POST", f"{server}/api/chat", headers=alice.h, json={"message": "hi"}) as r:
        cid = next(
            json.loads(line[6:])["id"] for line in r.iter_lines() if line.startswith("data:")
        )
    r2 = httpx2.post(
        f"{server}/api/chat", headers=bob.h, json={"conversation_id": cid, "message": "hi"}
    )
    assert r2.status_code == 404


def test_chat_validation_and_auth(
    server: str, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    g = Genie(server, engine)
    assert httpx2.post(f"{server}/api/chat", json={"message": "hi"}).status_code == 401
    assert httpx2.post(f"{server}/api/chat", headers=g.h, json={}).status_code == 422
    assert (
        httpx2.post(f"{server}/api/chat", headers=g.h, json={"message": "x" * 2001}).status_code
        == 422
    )

    def no_key() -> FakeLLM:
        raise RuntimeError("GEMINI_API_KEY is not set")

    monkeypatch.setattr(llm_module, "get_llm", no_key)
    assert httpx2.post(f"{server}/api/chat", headers=g.h, json={"message": "hi"}).status_code == 503


@pytest.mark.anyio
async def test_my_usual_reorders_from_past_orders(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    await _preview(g)
    await g.say(NEVER, "yes")

    def add_what_it_returned(contents: list[types.Content]) -> list[types.Part]:
        r = (contents[-1].parts or [])[0].function_response
        assert r is not None and r.response is not None
        item = r.response["items"][0]
        return call("add_to_cart", dish_id=item["dish_id"], quantity=item["quantity"])

    llm = FakeLLM(call("get_usual"), add_what_it_returned, call("preview_order"))
    ev = await g.say(llm, "my usual please")
    traced = [e["summary"] for e in ev if e["type"] == "tool_result"]
    assert traced[0].startswith("Looked at your past orders → ")
    assert "preview" in types_of(ev) and len(g.orders()) == 1  # still waits for a yes


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("mujhe kuch teekha khaana hai", True),
        ("कुछ मीठा", True),
        ("something spicy under 300", False),
        ("ise do plate kar do", True),
        ("ok", None),
        ("D0001", None),
    ],
)
def test_is_hinglish(text: str, expected: bool | None) -> None:
    assert is_hinglish(text) is expected


@pytest.mark.anyio
async def test_hinglish_chat_gets_hinglish_replies(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    llm = FakeLLM(call("add_to_cart", dish_id="D0001", quantity=1), call("preview_order"))
    ev = await g.say(llm, "mujhe dosa chahiye")
    assert "haan" in last_text(ev)
    ev = await g.say(NEVER, "haan kar do")
    assert "order ho gaya" in last_text(ev) and len(g.orders()) == 1
    ev = await g.say(FakeLLM(call("cancel_order", order_id=g.orders()[0]["id"])), "cancel my order")
    assert "Reply yes" in last_text(ev)  # back to English when they switch


@pytest.mark.anyio
async def test_genie_knows_the_users_local_time(server: str, engine: Engine) -> None:
    g = Genie(server, engine)
    prompts: list[str] = []

    class Peek(FakeLLM):
        async def stream(self, contents: Any, config: Any) -> AsyncIterator[Any]:
            prompts.append(str(config.system_instruction))
            async for chunk in super().stream(contents, config):
                yield chunk

    for zone in ("America/New_York", None):
        async for _ in run_turn(
            sessions=g.sessions,
            llm=Peek(say("hi")),
            user_id=g.user_id,
            bearer=g.token,
            conversation_id=None,
            message="hello there Genie",
            time_zone=zone,
        ):
            pass
    assert "local time is" in prompts[0] and "local time is" not in prompts[1]
