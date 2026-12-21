"""The model behind Genie. Production: Gemini via google-genai. Tests: a scripted fake."""

from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Protocol

from google import genai
from google.genai import types

from app.config import get_settings


class LLM(Protocol):
    def stream(
        self, contents: list[types.Content], config: types.GenerateContentConfig
    ) -> AsyncIterator[types.GenerateContentResponse]: ...


class GeminiLLM:
    def __init__(self, api_key: str, model: str) -> None:
        self.model = model
        self.client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=60_000,  # ms
                # transient errors and rate limits: back off and retry, then give up
                retry_options=types.HttpRetryOptions(
                    attempts=3, initial_delay=1.0, max_delay=8.0, http_status_codes=[429, 500, 503]
                ),
            ),
        )

    async def stream(
        self, contents: list[types.Content], config: types.GenerateContentConfig
    ) -> AsyncIterator[types.GenerateContentResponse]:
        response = await self.client.aio.models.generate_content_stream(
            model=self.model, contents=contents, config=config
        )
        async for chunk in response:
            yield chunk


@lru_cache
def _gemini() -> GeminiLLM:
    s = get_settings()
    if not s.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    return GeminiLLM(s.gemini_api_key, s.gemini_model)


def get_llm() -> LLM:
    """Looked up per request, so tests can replace it."""
    return _gemini()
