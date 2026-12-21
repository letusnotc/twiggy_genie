from functools import lru_cache
from typing import Annotated, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_env: Literal["dev", "test", "prod"] = "dev"
    database_url: str = ""
    jwt_secret: str = "dev-only-insecure-secret"  # noqa: S105 - dev default; prod refuses it
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]
    max_body_bytes: int = 64 * 1024
    gemini_api_key: str = ""
    gemini_model: str = "gemini-helium"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        return [o.strip() for o in v.split(",") if o.strip()] if isinstance(v, str) else v


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    # Fail fast: never boot production with the dev default secret.
    if s.app_env == "prod" and (s.jwt_secret.startswith("dev-only") or len(s.jwt_secret) < 32):
        raise RuntimeError("JWT_SECRET must be set to a strong value (>=32 chars) in prod")
    return s
