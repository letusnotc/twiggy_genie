from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


def make_engine(url: str, **connect_args: object) -> Engine:
    # SQLAlchemy wants the psycopg dialect; accept plain postgresql:// too.
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
    return create_engine(
        url,
        pool_pre_ping=True,  # Neon suspends idle computes; drop dead connections
        pool_size=5,
        max_overflow=5,
        # Neon's pooler is PgBouncer in transaction mode: no server-side prepared statements
        connect_args={"prepare_threshold": None, **connect_args},
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    url = get_settings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return sessionmaker(make_engine(url), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    with get_sessionmaker()() as session:
        yield session
