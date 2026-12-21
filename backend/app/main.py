import logging

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import auth, commerce, eval
from app.config import get_settings
from app.db import get_db
from app.security import HardeningMiddleware, limiter
from app.services.errors import CommerceError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def create_app() -> FastAPI:
    settings = get_settings()
    is_prod = settings.app_env == "prod"
    app = FastAPI(
        title="Twiggy Commerce API",
        version="0.2.0",
        # API docs only outside production
        docs_url=None if is_prod else "/docs",
        redoc_url=None,
        openapi_url=None if is_prod else "/openapi.json",
    )
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]
    app.add_middleware(SlowAPIMiddleware)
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

    @app.exception_handler(CommerceError)
    def _commerce_error(_: Request, exc: CommerceError) -> JSONResponse:
        return JSONResponse({"error": exc.code, "detail": exc.message}, status_code=exc.status)

    @app.get("/healthz", tags=["ops"])
    def healthz(db: Session = Depends(get_db)) -> dict[str, str]:
        db.execute(text("SELECT 1"))  # keep-alive pings also keep Neon's compute warm
        return {"status": "ok"}

    return app


app = create_app()
