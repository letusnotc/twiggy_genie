"""Bridge from the agent to Twiggy's MCP server: same tools, same auth, as any MCP client.

The model never sees `place_order` (ordering is done by the orchestrator after a real "yes"),
and never sees restaurant-supplied text (fields ending in `_untrusted`): it doesn't need them,
and removing them is the strongest defence against injected instructions. The delivery address
and confirmation id are held back too: it can do its job without them.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx2
from google.genai import types
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

HIDDEN_FROM_MODEL = {"place_order"}

ASK_USER = types.FunctionDeclaration(
    name="ask_user",
    description=(
        "Ask the user ONE short clarifying question when the request is too vague to act on. "
        "Ends your turn; the user's answer comes next."
    ),
    parameters_json_schema={
        "type": "object",
        "properties": {"question": {"type": "string", "description": "One short question"}},
        "required": ["question"],
    },
)


PRIVATE = {"address", "deliver_to", "confirmation_id"}


def for_model(value: Any) -> Any:
    """Drop every `*_untrusted` and private key, recursively."""
    if isinstance(value, dict):
        return {
            k: for_model(v)
            for k, v in value.items()
            if not k.endswith("_untrusted") and k not in PRIVATE
        }
    if isinstance(value, list):
        return [for_model(v) for v in value]
    return value


@dataclass
class ToolResult:
    ok: bool
    data: dict[str, Any]  # structured output, or {"error": "..."}


class TwiggyTools:
    """One MCP connection for one user's turn."""

    def __init__(self, client: Client) -> None:
        self.client = client
        self.declarations: list[types.FunctionDeclaration] = []

    async def load(self) -> None:
        tools = (await self.client.list_tools()).tools
        self.declarations = [
            types.FunctionDeclaration(
                name=t.name, description=t.description, parameters_json_schema=t.input_schema
            )
            for t in tools
            if t.name not in HIDDEN_FROM_MODEL
        ] + [ASK_USER]

    async def call(self, name: str, args: dict[str, Any]) -> ToolResult:
        r = await self.client.call_tool(name, args)
        if r.is_error:
            text = " ".join(getattr(c, "text", "") for c in r.content)
            return ToolResult(False, {"error": text.removeprefix(f"Error executing tool {name}: ")})
        return ToolResult(True, dict(r.structured_content or {}))


@asynccontextmanager
async def connect(mcp_url: str, bearer: str) -> AsyncIterator[TwiggyTools]:
    http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {bearer}"}, timeout=30)
    async with http, Client(streamable_http_client(mcp_url, http_client=http)) as client:
        tools = TwiggyTools(client)
        await tools.load()
        yield tools
