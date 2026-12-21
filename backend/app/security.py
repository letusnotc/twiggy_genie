"""HTTP hardening: request ids, security headers, request body size cap."""

import hashlib
import logging
import re
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.middleware.base import BaseHTTPMiddleware

log = logging.getLogger("twiggy.http")

_SAFE_ID = re.compile(r"^[A-Za-z0-9-]{1,64}$")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cross-Origin-Opener-Policy": "same-origin",
}

Next = Callable[[Request], Awaitable[Response]]


class HardeningMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: object, max_body_bytes: int) -> None:
        super().__init__(app)  # type: ignore[arg-type]
        self.max_body_bytes = max_body_bytes

    async def dispatch(self, request: Request, call_next: Next) -> Response:
        # Accept a caller's id only if it is short and plain, so it can't inject into logs.
        incoming = request.headers.get("x-request-id", "")
        rid = incoming if _SAFE_ID.match(incoming) else uuid.uuid4().hex
        request.state.request_id = rid

        # shortcut: checks Content-Length only; chunked bodies pass. Cap at the proxy if abused.
        length = request.headers.get("content-length")
        if length is not None and (not length.isdigit() or int(length) > self.max_body_bytes):
            response: Response = JSONResponse({"detail": "request body too large"}, 413)
        else:
            response = await call_next(request)

        response.headers.update(SECURITY_HEADERS)
        response.headers["X-Request-ID"] = rid
        log.info("%s %s %s rid=%s", request.method, request.url.path, response.status_code, rid)
        return response


# shortcut: in-memory rate limits, per process; move to Redis if we run more than one instance.
# Client IP comes from X-Forwarded-For only when uvicorn runs with --proxy-headers (Render).
def ip_key(request: Request) -> str:
    """For unauthenticated endpoints (signup, login, eval token): a made-up bearer header
    must not buy a fresh rate-limit bucket."""
    return "ip:" + get_remote_address(request)


def _rate_key(request: Request) -> str:
    """Per token when there is one (many users can share an IP, e.g. Genie's own MCP calls
    or a grader's test runner), else per client IP."""
    scheme, _, raw = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and raw:
        return "tok:" + hashlib.sha256(raw.strip().encode()).hexdigest()[:16]
    return ip_key(request)


limiter = Limiter(key_func=_rate_key, default_limits=["120/minute"])
