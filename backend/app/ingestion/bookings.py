"""Replaces the stored room bookings. Any failure leaves the last good ones in place."""

import logging
from datetime import date, datetime, timedelta

from sqlalchemy import Engine, delete, insert, select, text
from sqlalchemy.orm import Session

from app.availability.engine import MeetingTime, _merge
from app.availability.service import load_dataset, room_query
from app.ingestion.pipeline import ADVISORY_LOCK, IngestionError
from app.models import Booking, BookingFeed, Meeting
from app.providers.live25 import Interval, Live25
from app.timeutils import CAMPUS_TZ

log = logging.getLogger(__name__)
DAYS = 14
MIN_ROOMS_RETAINED = 0.9
# Classes appear in both sources, so they show whether the bookings can be believed.
MIN_AGREEMENT = 0.9
MIN_CLASSES_TO_COMPARE = 20


def _agreement(
    session: Session,
    term_id: str,
    calendar,
    room_ids: set[int],
    taken: dict[int, list[Interval]],
    days: list[date],
) -> tuple[int, int]:
    """How many of the known classes the bookings contain, and how many there are."""
    meetings: dict[tuple[int, MeetingTime], None] = {}
    for m in session.scalars(
        select(Meeting).where(
            Meeting.term_id == term_id, Meeting.is_active, Meeting.room_id.in_(room_ids)
        )
    ):
        slot = MeetingTime(m.weekday, m.starts_at, m.ends_at, m.starts_on, m.ends_on)
        meetings[m.room_id, slot] = None
    found = total = 0
    for day in days:
        if not calendar.classify(day).timetable_applies:
            continue
        for room_id, slot in meetings:
            if slot.meets_on(day):
                total += 1
                start = datetime.combine(day, slot.starts_at, tzinfo=CAMPUS_TZ)
                end = datetime.combine(day, slot.ends_at, tzinfo=CAMPUS_TZ)
                found += any(a <= start and end <= b for a, b in taken.get(room_id, ()))
    return found, total


def import_bookings(
    engine: Engine, provider: Live25, term_id: str, now: datetime
) -> dict[str, int | str]:
    first = now.astimezone(CAMPUS_TZ).date()
    days = [first + timedelta(days=n) for n in range(DAYS)]
    known, found = provider.fetch(days[0], days[-1])
    if not found:
        raise IngestionError("25Live returned no bookings")
    with Session(engine) as session:
        session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": ADVISORY_LOCK})
        dataset = load_dataset(session, term_id)
        ids = {room.slug: room.id for room, _ in session.execute(room_query())}
        covered = {ids[slug] for slug in known if slug in ids}
        previous = session.scalar(select(BookingFeed))
        if not covered or (previous and len(covered) < len(previous.room_ids) * MIN_ROOMS_RETAINED):
            raise IngestionError(f"25Live lists only {len(covered)} of our rooms")
        taken = {ids[slug]: _merge(times) for slug, times in found.items() if slug in ids}
        matched, classes = _agreement(session, term_id, dataset.term, covered, taken, days)
        if classes >= MIN_CLASSES_TO_COMPARE and matched < classes * MIN_AGREEMENT:
            raise IngestionError(f"25Live has only {matched} of {classes} known classes")
        rows = [
            {"room_id": room_id, "starts_at": start, "ends_at": end}
            for room_id, times in taken.items()
            for start, end in times
        ]
        session.execute(delete(Booking))
        session.execute(delete(BookingFeed))
        for at in range(0, len(rows), 5000):
            session.execute(insert(Booking), rows[at : at + 5000])
        session.add(
            BookingFeed(
                id=1,
                read_at=now,
                covers_from=days[0],
                covers_to=days[-1],
                room_ids=sorted(covered),
            )
        )
        session.commit()
    stats = {
        "rooms": len(covered),
        "booked_times": len(rows),
        "classes_found": matched,
        "classes_expected": classes,
        "covers_to": days[-1].isoformat(),
    }
    log.info("bookings imported %s", stats)
    return stats


def clear_bookings(engine: Engine) -> None:
    with Session(engine) as session:
        session.execute(delete(Booking))
        session.execute(delete(BookingFeed))
        session.commit()
