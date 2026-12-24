from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.config import get_settings


def make_engine(url: str, statement_timeout_ms: int = 30_000) -> Engine:
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        pool_timeout=5,
        connect_args={
            "connect_timeout": 5,
            "options": f"-c statement_timeout={statement_timeout_ms}",
        },
    )


@lru_cache
def get_engine() -> Engine:
    return make_engine(get_settings().database_url)


@lru_cache
def get_api_engine() -> Engine:
    """Requests should fail fast instead of queueing behind a slow database."""
    return make_engine(get_settings().database_url, statement_timeout_ms=5_000)


def get_session() -> Iterator[Session]:
    with Session(get_api_engine()) as session:
        yield session
