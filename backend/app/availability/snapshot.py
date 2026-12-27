"""One term's schedule as plain data: read from the database in one go, then kept as text.

Everything about rooms, hours and classes is answered from this, so the database is only needed
when a new copy is made.
"""

import base64
import gzip
import json
from datetime import UTC, date, datetime, time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Booking,
    BookingFeed,
    Building,
    BuildingHours,
    CalendarException,
    ClosedDay,
    IngestionRun,
    Meeting,
    Room,
    Section,
    Term,
)

# Part of the stored key. Change it with the layout below, so old copies are ignored.
VERSION = 2


class DatasetUnavailableError(RuntimeError):
    """No successful import exists, so nothing can be said about any room."""


def _plain(value: object) -> object:
    return value.isoformat() if isinstance(value, date | datetime | time) else value


def _rows(result) -> list[list]:
    return [[_plain(value) for value in row] for row in result]


def read(session: Session, term_id: str) -> dict:
    run = session.scalar(
        select(IngestionRun)
        .where(IngestionRun.term_id == term_id, IngestionRun.status == "succeeded")
        .order_by(IngestionRun.finished_at.desc())
        .limit(1)
    )
    term = session.get(Term, term_id)
    if run is None or term is None:
        raise DatasetUnavailableError(f"no schedule has been imported for term {term_id}")
    feed = session.scalar(select(BookingFeed))
    listed = Room.hold_reason.is_(None)
    # Sections that share a slot are counted together.
    slot = (
        Meeting.room_id,
        Meeting.weekday,
        Meeting.starts_at,
        Meeting.ends_at,
        Section.course_code,
        Meeting.starts_on,
        Meeting.ends_on,
        Meeting.kind,
    )
    return {
        "read_at": datetime.now(UTC).isoformat(),
        "run": {
            "id": run.id,
            "provider": run.provider,
            "is_demo": run.is_demo,
            "data_as_of": _plain(run.data_as_of),
            "refreshed_at": _plain(run.finished_at),
            "unassigned": run.stats.get("meetings_room_tba", 0),
        },
        "term": [term.id, term.name, _plain(term.starts_on), _plain(term.ends_on)],
        # First, because the first match counts: a snow day in finals week is a closure.
        "closed": _rows(session.execute(select(ClosedDay.name, ClosedDay.day))),
        "periods": _rows(
            session.execute(
                select(
                    CalendarException.kind,
                    CalendarException.name,
                    CalendarException.starts_on,
                    CalendarException.ends_on,
                )
                .where(CalendarException.term_id == term_id)
                .order_by(CalendarException.starts_on)
            )
        ),
        "rooms": _rows(
            session.execute(
                select(
                    Room.id,
                    Room.slug,
                    Room.display_number,
                    Building.id,
                    Building.code,
                    func.coalesce(Building.name, Building.code),
                    Building.latitude,
                    Building.longitude,
                    Room.room_type,
                    Room.capacity,
                    Room.features,
                )
                .join(Building, Room.building_id == Building.id)
                .where(listed)
                .order_by(Building.name, Room.number)
            )
        ),
        "hours": _rows(
            session.execute(
                select(
                    BuildingHours.building_id,
                    BuildingHours.weekday,
                    BuildingHours.opens,
                    BuildingHours.closes,
                    BuildingHours.effective_from,
                    BuildingHours.effective_to,
                    BuildingHours.confidence,
                    BuildingHours.source_url,
                ).order_by(BuildingHours.weekday, BuildingHours.id)
            )
        ),
        "classes": _rows(
            session.execute(
                select(*slot, func.min(Section.title), func.count())
                .join(Section, Meeting.section_id == Section.id)
                .join(Room, Meeting.room_id == Room.id)
                .where(Meeting.term_id == term_id, Meeting.is_active, listed)
                .group_by(*slot)
                .order_by(*slot)
            )
        ),
        "feed": [_plain(feed.read_at), _plain(feed.covers_from), _plain(feed.covers_to)]
        if feed
        else None,
        "covered": feed.room_ids if feed else [],
        "bookings": _rows(
            session.execute(select(Booking.room_id, Booking.starts_at, Booking.ends_at))
        )
        if feed
        else [],
    }


def pack(data: dict) -> str:
    text = json.dumps(data, separators=(",", ":")).encode()
    return base64.b64encode(gzip.compress(text, mtime=0)).decode()


def unpack(text: str) -> dict:
    return json.loads(gzip.decompress(base64.b64decode(text, validate=True)))
