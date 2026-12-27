"""Self-reported check-ins. Kept apart from the schedule: they never change what is "free".

A visitor is a random ID made in the browser, stored only as a hash. The hash is the table's
primary key, so the database itself allows each visitor one room at a time.

IDs are free to make, so new check-ins are also limited per network each hour. Campus Wi-Fi puts
many students behind one address, so the limits only stop one source inventing a crowd.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from hmac import digest
from ipaddress import IPv6Address, ip_address, ip_network

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Building, CheckIn, CheckInLimit, Room

MAX_STAY = timedelta(hours=2)
WINDOW = timedelta(hours=1)
PER_NETWORK = 300
PER_NETWORK_AND_ROOM = 30


class TooManyCheckInsError(RuntimeError):
    """This network has used up its new check-ins or subscriptions for the hour."""


@dataclass(frozen=True)
class Limiter:
    """Counts by a keyed hash, so stored rows can't be turned back into addresses.

    The key comes from the database address, which holds a password and isn't in the database. The
    hour is part of the hash, so one network's rows can't be linked over time.
    """

    address: str
    secret: str

    def _hash(self, *parts: object) -> str:
        message = "|".join(map(str, parts)).encode()
        return digest(sha256(self.secret.encode()).digest(), message, "sha256").hex()

    def keys(self, now: datetime, *subjects: tuple) -> list[str]:
        """One key per subject for this network and hour."""
        hour = int(now.replace(minute=0, second=0, microsecond=0).timestamp())
        return [self._hash(hour, _network(self.address), *parts) for parts in subjects]

    def count_check_in(self, session: Session, room_id: int, now: datetime) -> None:
        self.count(session, now, (PER_NETWORK,), (PER_NETWORK_AND_ROOM, room_id))

    def count(self, session: Session, now: datetime, *limits: tuple) -> None:
        """Use up one of each (limit, *what it applies to), or raise if any has run out."""
        start = now.replace(minute=0, second=0, microsecond=0)
        # Always in this order, so two requests can't wait on each other.
        for limit, *parts in limits:
            used = session.scalar(
                insert(CheckInLimit)
                .values(key=self.keys(now, tuple(parts))[0], used=1, expires_at=start + WINDOW)
                .on_conflict_do_update(
                    index_elements=[CheckInLimit.key], set_={"used": CheckInLimit.used + 1}
                )
                .returning(CheckInLimit.used)
            )
            if used > limit:
                session.rollback()
                raise TooManyCheckInsError


def _network(address: str) -> str:
    """One IPv6 household or phone has a whole /64 to pick addresses from."""
    try:
        ip = ip_address(address)
    except ValueError:
        return address
    if isinstance(ip, IPv6Address):
        return str(ip.ipv4_mapped or ip_network((ip, 64), strict=False))
    return str(ip)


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
    session: Session,
    visitor: str,
    room_id: int,
    now: datetime,
    free_until: datetime,
    limiter: Limiter,
) -> None:
    """Put the visitor in a room, moving them out of any other. Ends before the next class."""
    already_here = session.scalar(
        select(CheckIn.visitor_hash).where(
            CheckIn.visitor_hash == _key(visitor),
            CheckIn.room_id == room_id,
            CheckIn.expires_at > now,
        )
    )
    if not already_here:
        limiter.count_check_in(session, room_id, now)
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
    delete_expired(session, now)


def delete_expired(session: Session, now: datetime) -> None:
    """Old rows have no further use. Skipping locked rows keeps two cleanups from deadlocking."""
    for table, key in ((CheckIn, CheckIn.visitor_hash), (CheckInLimit, CheckInLimit.key)):
        expired = select(key).where(table.expires_at <= now).with_for_update(skip_locked=True)
        session.execute(delete(table).where(key.in_(expired)))
    session.commit()


def leave(session: Session, visitor: str) -> None:
    session.execute(delete(CheckIn).where(CheckIn.visitor_hash == _key(visitor)))
    session.commit()
