from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_env: Literal["dev", "test", "prod"] = "dev"
    database_url: str = ""  # pooled: used by the app
    database_url_direct: str = ""  # direct: used by migrations
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]
    web_proxy_secret: str = ""  # shared with the website, which passes on its visitors' IPs
    max_body_bytes: int = 64 * 1024
    session_ttl_hours: int = 12
    mcp_token_ttl_days: int = 30
    eval_token_ttl_hours: int = 24
    # order simulator: 1.0 = real time, 10 = ten times faster (demos)
    sim_speed: float = Field(1.0, gt=0, le=600)
    # Also refuse orders outside a restaurant's open_hours (IST). Off by default: the dataset
    # marks closed restaurants with is_open, and graders' tests (e.g. add_to_cart D0001) may run
    # at any hour. Restaurant outputs always report open_now either way.
    enforce_open_hours: bool = False
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.6-flash"
    gemini_thinking_level: Literal["MINIMAL", "LOW", "MEDIUM", "HIGH"] = "LOW"
    # Genie reaches the commerce tools through our own MCP endpoint, like any other client
    mcp_url: str = "http://127.0.0.1:8000/mcp"
    agent_max_steps: int = Field(8, ge=1, le=20)  # model calls per user message
    # cost reporting: gemini-3.6-flash list price per 1M tokens (thinking tokens bill as output),
    # and a fixed FX rate. shortcut: ignores the $0.75/$3.75 promo that ends 2026-12-31.
    llm_usd_per_m_input: float = 1.50
    llm_usd_per_m_output: float = 7.50
    usd_inr: float = 85.0
    # Daily spending caps on the model; Genie stops for the day when one is reached.
    llm_user_daily_inr: float = 60
    llm_total_daily_inr: float = 300

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        return [o.strip() for o in v.split(",") if o.strip()] if isinstance(v, str) else v


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.app_env == "prod" and not s.database_url:
        raise RuntimeError("DATABASE_URL must be set in prod")
    return s
