"""HTTP hardening: request ids, security headers, request body size cap."""

import hashlib
import logging
import re
import secrets
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from limits import parse
from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import get_settings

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

        if await self._too_large(request):
            response: Response = JSONResponse({"detail": "request body too large"}, 413)
        elif _over_general_limit(request):
            response = JSONResponse(
                {"detail": "too many requests"}, 429, headers={"Retry-After": "60"}
            )
        else:
            response = await call_next(request)

        response.headers.update(SECURITY_HEADERS)
        response.headers["X-Request-ID"] = rid
        log.info("%s %s %s rid=%s", request.method, request.url.path, response.status_code, rid)
        return response

    async def _too_large(self, request: Request) -> bool:
        length = request.headers.get("content-length")
        if length is not None:
            return not length.isdigit() or int(length) > self.max_body_bytes
        if "transfer-encoding" not in request.headers:
            return False
        body = b""  # chunked: no declared size, so count while reading
        async for chunk in request.stream():
            body += chunk
            if len(body) > self.max_body_bytes:
                return True
        request._body = body  # what request.body() does; the app then reads it from here
        return False


# shortcut: in-memory rate limits, per process; move to Redis if we run more than one instance.
def client_ip(request: Request) -> str:
    """The caller's IP address. Never X-Forwarded-For: callers can put anything in it.

    Render is behind Cloudflare, which overwrites CF-Connecting-IP. On a host without Cloudflare
    a caller could fake that header too. Logins from our website all come from its server, so it
    passes the visitor's address on, with a secret to prove who is asking.
    """
    h, secret = request.headers, get_settings().web_proxy_secret
    visitor = h.get("x-visitor-ip")
    if secret and visitor:
        if secrets.compare_digest(h.get("x-web-secret", "").encode(), secret.encode()):
            return visitor
    return h.get("cf-connecting-ip") or get_remote_address(request)


def ip_key(request: Request) -> str:
    """For unauthenticated endpoints (signup, login, eval token): a made-up bearer header
    must not buy a fresh rate-limit bucket."""
    return "ip:" + client_ip(request)


def _rate_key(request: Request) -> str:
    """Per token when there is one (many users can share an IP, e.g. Genie's own MCP calls
    or a grader's test runner), else per client IP."""
    scheme, _, raw = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and raw:
        return "tok:" + hashlib.sha256(raw.strip().encode()).hexdigest()[:16]
    return ip_key(request)


limiter = Limiter(key_func=_rate_key)  # for the stricter limits on single endpoints

# On every request. Not slowapi's middleware: it can't see routes added with include_router
# (or the mounted /mcp) and lets them all through without a word.
GENERAL = parse("120/minute")
MCP = parse("300/minute")  # one Genie turn makes a dozen or so MCP requests


def _over_general_limit(request: Request) -> bool:
    limit = MCP if request.url.path.startswith("/mcp") else GENERAL
    return limiter.enabled and not limiter.limiter.hit(limit, "all", _rate_key(request))


# Per account, on top of the per-IP limit: guessing one password from many addresses.
FAILED_LOGINS = parse("20/hour")


def _account_key(email: str) -> str:
    return hashlib.sha256(email.encode()).hexdigest()


def login_blocked(email: str) -> bool:
    return not limiter.limiter.test(FAILED_LOGINS, "login", _account_key(email))


def failed_login(email: str) -> None:
    limiter.limiter.hit(FAILED_LOGINS, "login", _account_key(email))
