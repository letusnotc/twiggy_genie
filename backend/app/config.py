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
    max_body_bytes: int = 64 * 1024
    session_ttl_hours: int = 12
    mcp_token_ttl_days: int = 30
    eval_token_ttl_hours: int = 24
    # order simulator: 1.0 = real time, 10 = ten times faster (demos)
    sim_speed: float = Field(1.0, gt=0, le=600)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-helium"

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
