import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text

from app.db import make_engine
from app.ingestion.pipeline import run_ingestion
from app.models import Base
from app.providers.fixture import FixtureProvider

TERM = "202701"
TEST_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://terpspace:terpspace@localhost:5432/terpspace_test",
)


@pytest.fixture(scope="session")
def migrated_engine() -> Engine:
    if "test" not in TEST_URL.rsplit("/", 1)[-1]:
        pytest.exit("TEST_DATABASE_URL must name a test database: tests erase its contents")
    config = Config(str(Path(__file__).parent.parent / "alembic.ini"))
    config.attributes["url"] = TEST_URL
    command.upgrade(config, "head")
    engine = make_engine(TEST_URL)
    yield engine
    engine.dispose()


def _wipe(engine: Engine) -> None:
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def engine(migrated_engine: Engine) -> Engine:
    """An empty database."""
    _wipe(migrated_engine)
    return migrated_engine


@pytest.fixture(scope="module")
def demo_engine(migrated_engine: Engine) -> Engine:
    """A database holding the demo schedule. Treat as read-only."""
    _wipe(migrated_engine)
    run_ingestion(migrated_engine, FixtureProvider(), TERM)
    return migrated_engine
