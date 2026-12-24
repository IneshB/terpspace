"""Self-reported check-ins. Kept apart from the schedule: they never change what is "free".

A visitor is a random ID made in the browser, stored only as a hash. The hash is the table's
primary key, so the database itself allows each visitor one room at a time.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Building, CheckIn, Room

MAX_STAY = timedelta(hours=2)


@dataclass(frozen=True)
class Mine:
    room_id: str
    room_name: str
    expires_at: datetime


def _key(visitor: str) -> str:
    return sha256(visitor.encode()).hexdigest()


def counts(session: Session, now: datetime) -> dict[str, int]:
    """Active check-ins by room slug. Rooms with none are left out."""
    rows = session.execute(
        select(Room.slug, func.count())
        .join(CheckIn, CheckIn.room_id == Room.id)
        .where(CheckIn.expires_at > now)
        .group_by(Room.slug)
    )
    return {slug: count for slug, count in rows}


def find(session: Session, visitor: str, now: datetime) -> Mine | None:
    row = session.execute(
        select(Room.slug, Building.code, Room.display_number, CheckIn.expires_at)
        .join(Room, CheckIn.room_id == Room.id)
        .join(Building, Room.building_id == Building.id)
        .where(CheckIn.visitor_hash == _key(visitor), CheckIn.expires_at > now)
    ).one_or_none()
    return Mine(row[0], f"{row[1]} {row[2]}", row[3]) if row else None


def check_in(
    session: Session, visitor: str, room_id: int, now: datetime, free_until: datetime
) -> None:
    """Put the visitor in a room, moving them out of any other. Ends before the next class."""
    values = {
        "room_id": room_id,
        "checked_in_at": now,
        "expires_at": min(now + MAX_STAY, free_until),
    }
    session.execute(
        insert(CheckIn)
        .values(visitor_hash=_key(visitor), **values)
        .on_conflict_do_update(index_elements=[CheckIn.visitor_hash], set_=values)
    )
    session.commit()
    # Old check-ins have no further use. Skipping locked rows keeps two cleanups from deadlocking.
    expired = select(CheckIn.visitor_hash).where(CheckIn.expires_at <= now)
    session.execute(
        delete(CheckIn).where(CheckIn.visitor_hash.in_(expired.with_for_update(skip_locked=True)))
    )
    session.commit()


def leave(session: Session, visitor: str) -> None:
    session.execute(delete(CheckIn).where(CheckIn.visitor_hash == _key(visitor)))
    session.commit()
