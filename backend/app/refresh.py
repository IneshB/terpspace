"""The daily schedule refresh, run by Vercel's scheduler. GitHub Actions is the backup."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app import presence
from app.availability import service
from app.availability.snapshot import DatasetUnavailableError
from app.ingestion.bookings import clear_bookings, import_bookings
from app.ingestion.pipeline import run_ingestion
from app.providers.base import ScheduleProvider
from app.providers.live25 import Live25
from app.store import Store

log = logging.getLogger(__name__)
# Runs aren't retried, so there are two an hour apart. The second only acts if the first failed.
RECENT = timedelta(hours=3)


def run(
    engine: Engine,
    session: Session,
    store: Store | None,
    provider: ScheduleProvider,
    term_id: str,
    bookings: str,
) -> str:
    now = datetime.now(UTC)
    try:
        last = service.schedules.get(session, store, term_id).dataset.refreshed_at
        if now - last < RECENT:
            return "already refreshed"
    except DatasetUnavailableError:
        pass
    run_ingestion(engine, provider, term_id)
    with Session(engine) as writer:
        presence.delete_expired(writer, now)
    try:
        if bookings == "on":
            import_bookings(engine, Live25(), term_id, now)
        elif bookings == "off":
            clear_bookings(engine)
    finally:
        # The new classes count even if the bookings failed.
        service.schedules.renew(session, store, term_id)
    return "refreshed"
