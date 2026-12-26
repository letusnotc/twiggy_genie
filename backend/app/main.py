import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app import db as db_module
from app.api import auth, chat, commerce, eval, insights
from app.config import get_settings
from app.db import get_db
from app.mcp_server import McpBearerGate, build_mcp, transport_security
from app.security import HardeningMiddleware, limiter
from app.services.errors import CommerceError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def create_app() -> FastAPI:
    settings = get_settings()
    is_prod = settings.app_env == "prod"

    # Resolved per call (not captured), so tests can point it at their own database.
    def sessions() -> sessionmaker[Session]:
        return db_module.get_sessionmaker()

    mcp = build_mcp(sessions)
    mcp_app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,  # no server-side MCP sessions: any instance can serve any call
        json_response=True,
        transport_security=transport_security(settings.cors_origins),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with mcp.session_manager.run():
            yield

    app = FastAPI(
        lifespan=lifespan,
        title="Twiggy Commerce API",
        version="0.4.0",
        # API docs only outside production
        docs_url=None if is_prod else "/docs",
        redoc_url=None,
        openapi_url=None if is_prod else "/openapi.json",
    )
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,  # bearer tokens only, no cookies
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Mcp-Session-Id", "X-Request-ID"],
    )
    app.add_middleware(HardeningMiddleware, max_body_bytes=settings.max_body_bytes)

    app.include_router(auth.router)
    app.include_router(eval.router)
    app.include_router(commerce.router)
    app.include_router(chat.router)
    app.include_router(insights.router)

    @app.exception_handler(CommerceError)
    def _commerce_error(_: Request, exc: CommerceError) -> JSONResponse:
        return JSONResponse({"error": exc.code, "detail": exc.message}, status_code=exc.status)

    @app.api_route("/livez", methods=["GET", "HEAD"], tags=["ops"])
    def livez() -> dict[str, str]:
        """For the keep-alive pinger. No database query: every 5 minutes would keep Neon awake
        all month, and its free plan covers about 400 hours."""
        return {"status": "ok"}

    @app.get("/healthz", tags=["ops"])
    def healthz(db: Session = Depends(get_db)) -> dict[str, str]:
        db.execute(text("SELECT 1"))
        return {"status": "ok"}

    # Last, so the API routes above win; everything else (i.e. /mcp) goes to the MCP app.
    app.mount("/", McpBearerGate(mcp_app, sessions))
    return app


app = create_app()
