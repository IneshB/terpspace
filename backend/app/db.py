from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Connection, Engine, create_engine, event
from sqlalchemy.orm import Session

from app.config import get_settings


def make_engine(url: str, statement_timeout_ms: int = 30_000) -> Engine:
    engine = create_engine(
        url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        pool_timeout=5,
        # Drop connections a serverless database or pooler has probably closed already.
        pool_recycle=300,
        # Prepared statements belong to one server connection, which a pooler doesn't promise.
        connect_args={"connect_timeout": 5, "prepare_threshold": None},
    )

    # Set per transaction: transaction poolers refuse it as a connection option, and a plain SET
    # would leak to whoever gets the server connection next.
    @event.listens_for(engine, "begin")
    def limit_statements(connection: Connection) -> None:
        connection.exec_driver_sql(f"SET LOCAL statement_timeout = {int(statement_timeout_ms)}")

    return engine


@lru_cache
def get_engine() -> Engine:
    return make_engine(get_settings().database_url)


@lru_cache
def get_api_engine() -> Engine:
    """Requests should fail fast instead of queueing behind a slow database."""
    settings = get_settings()
    return make_engine(
        settings.api_database_url or settings.database_url, statement_timeout_ms=5_000
    )


def get_session() -> Iterator[Session]:
    with Session(get_api_engine()) as session:
        yield session
