"""Alembic env: migrations run over the direct (non-pooled) Neon URL."""

from alembic import context
from app.config import get_settings
from app.db import make_engine
from app.models import Base

target_metadata = Base.metadata


def run_migrations_online() -> None:
    s = get_settings()
    url = s.database_url_direct or s.database_url
    if not url:
        raise RuntimeError("Set DATABASE_URL_DIRECT (or DATABASE_URL) to run migrations")
    with make_engine(url).connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise RuntimeError("Offline mode is not supported; run against a database")
run_migrations_online()
