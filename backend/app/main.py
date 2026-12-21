import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.security import HardeningMiddleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def create_app() -> FastAPI:
    settings = get_settings()
    is_prod = settings.app_env == "prod"
    app = FastAPI(
        title="Twiggy Commerce API",
        version="0.1.0",
        # API docs only outside production
        docs_url=None if is_prod else "/docs",
        redoc_url=None,
        openapi_url=None if is_prod else "/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Mcp-Session-Id", "X-Request-ID"],
    )
    app.add_middleware(HardeningMiddleware, max_body_bytes=settings.max_body_bytes)

    @app.get("/healthz", tags=["ops"])
    def healthz() -> dict[str, str]:
        # shortcut: no DB check yet; milestone 2 adds SELECT 1 so pings keep Neon warm too
        return {"status": "ok"}

    return app


app = create_app()
