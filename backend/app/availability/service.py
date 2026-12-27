"""Keeps the term's schedule in memory and runs the engine over one day of it.

Requests are answered from a copy, not from the database. A new import reaches the copy with the
next alert run (every 30 minutes in the day) and this process within CHECK_EVERY after that.
"""

import logging
import math
import zlib
from collections import OrderedDict, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from threading import Lock
from time import monotonic

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.availability import snapshot
from app.availability.calendar import CalendarDay, DayKind, SpecialPeriod, TermCalendar
from app.availability.engine import (
    Availability,
    DayHours,
    MeetingTime,
    Segment,
    Status,
    build_day,
    status_at,
)
from app.store import PREFIX, Store, StoreError
from app.timeutils import CAMPUS_TZ, end_of_day, start_of_day

log = logging.getLogger(__name__)
# Signs that a room belongs to one department or is a lab. See RoomInfo.doubt.
VERY_FEW_CLASSES = 2
FEW_CLASSES = 5
CACHED_DAYS = 32
# How long this process answers from memory before looking for a newer copy.
CHECK_EVERY = timedelta(minutes=10)
# Alert runs renew the stored copy. Without them, an older one than this is read again.
MAX_AGE = timedelta(hours=6)


@dataclass(frozen=True)
class Bookings:
    """Which rooms and dates the stored bookings cover."""

    read_at: datetime
    covers_from: date
    covers_to: date
    room_ids: frozenset[int]

    def covers(self, day: date) -> bool:
        return self.covers_from <= day <= self.covers_to


@dataclass(frozen=True)
class Dataset:
    run_id: int
    term: TermCalendar
    provider: str
    is_demo: bool
    data_as_of: datetime
    refreshed_at: datetime
    unassigned_meetings: int
    bookings: Bookings | None = None

    def is_stale(self, now: datetime, max_age_hours: int) -> bool:
        return not self.is_demo and now - self.data_as_of > timedelta(hours=max_age_hours)


class Doubt(StrEnum):
    MOSTLY_LABS = "mostly_labs"
    FEW_CLASSES = "few_classes"
    ONE_DEPARTMENT = "one_department"


@dataclass(frozen=True)
class RoomInfo:
    # In the order snapshot.read lists them.
    id: int
    slug: str
    number: str
    building_id: int
    building_code: str
    building_name: str
    latitude: float | None
    longitude: float | None
    room_type: str | None
    capacity: int | None
    features: tuple[str, ...] | None
    # Why students may not be able to use the room, guessed from its classes. No source says which
    # rooms are open to everyone, so this is never shown as a fact.
    doubt: Doubt | None

    def matches(self, query: str) -> bool:
        text = f"{self.building_code} {self.building_name} {self.number}".casefold()
        return all(word in text for word in query.casefold().replace("-", " ").split())


@dataclass(frozen=True)
class RoomDay:
    room: RoomInfo
    segments: tuple[Segment, ...]
    hours: DayHours | None
    bookings_checked: bool = False


@dataclass(frozen=True)
class Day:
    calendar: CalendarDay
    rooms: tuple[RoomDay, ...]


@dataclass(frozen=True)
class Match:
    room: RoomInfo
    availability: Availability
    distance_meters: int | None


@dataclass(frozen=True)
class ClassSlot:
    """One weekly slot of a course in a room, counting the sections that share it."""

    room_id: int
    weekday: int
    starts_at: time
    ends_at: time
    course: str
    starts_on: date
    ends_on: date
    kind: str
    title: str
    section_count: int


@dataclass(frozen=True)
class HoursRow:
    building_id: int | None
    weekday: int
    opens: time | None
    closes: time | None
    effective_from: date | None
    effective_to: date | None
    confidence: str
    source_url: str

    def applies_on(self, day: date) -> bool:
        return (
            self.weekday == day.weekday()
            and (self.effective_from is None or self.effective_from <= day)
            and (self.effective_to is None or self.effective_to >= day)
        )


def _day(text: str | None) -> date | None:
    return date.fromisoformat(text) if text else None


def _time(text: str | None) -> time | None:
    return time.fromisoformat(text) if text else None


def _doubt(classes: Sequence[ClassSlot]) -> Doubt | None:
    slots = {(c.weekday, c.starts_at, c.ends_at) for c in classes}
    labs = {(c.weekday, c.starts_at, c.ends_at) for c in classes if c.kind == "lab"}
    # Course codes start with a four-letter subject, as in CMSC131.
    subjects = {c.course[:4] for c in classes}
    if len(labs) * 2 >= len(slots):
        return Doubt.MOSTLY_LABS
    if len(slots) <= VERY_FEW_CLASSES:
        return Doubt.FEW_CLASSES
    if len(slots) <= FEW_CLASSES and len(subjects) == 1:
        return Doubt.ONE_DEPARTMENT
    return None


class Schedule:
    """Everything known about one term. Never changes, apart from the days it has worked out."""

    def __init__(self, data: dict) -> None:
        run, feed = data["run"], data["feed"]
        self.read_at = datetime.fromisoformat(data["read_at"])
        term_id, name, starts_on, ends_on = data["term"]
        self.dataset = Dataset(
            run_id=run["id"],
            term=TermCalendar(
                term_id,
                name,
                date.fromisoformat(starts_on),
                date.fromisoformat(ends_on),
                tuple(
                    SpecialPeriod(DayKind.CLOSURE, n, date.fromisoformat(d), date.fromisoformat(d))
                    for n, d in data["closed"]
                )
                + tuple(
                    SpecialPeriod(DayKind(k), n, date.fromisoformat(a), date.fromisoformat(b))
                    for k, n, a, b in data["periods"]
                ),
            ),
            provider=run["provider"],
            is_demo=run["is_demo"],
            data_as_of=datetime.fromisoformat(run["data_as_of"]),
            refreshed_at=datetime.fromisoformat(run["refreshed_at"]),
            unassigned_meetings=run["unassigned"],
            bookings=Bookings(
                datetime.fromisoformat(feed[0]),
                date.fromisoformat(feed[1]),
                date.fromisoformat(feed[2]),
                frozenset(data["covered"]),
            )
            if feed
            else None,
        )
        self.hours = tuple(
            HoursRow(building, weekday, _time(a), _time(b), _day(c), _day(d), confidence, source)
            for building, weekday, a, b, c, d, confidence, source in data["hours"]
        )
        self.classes: dict[int, list[ClassSlot]] = defaultdict(list)
        for room, weekday, a, b, course, first, last, kind, title, count in data["classes"]:
            self.classes[room].append(
                ClassSlot(
                    room,
                    weekday,
                    time.fromisoformat(a),
                    time.fromisoformat(b),
                    course,
                    date.fromisoformat(first),
                    date.fromisoformat(last),
                    kind,
                    title,
                    count,
                )
            )
        self.rooms = tuple(
            RoomInfo(
                *row[:10], tuple(row[10]) if row[10] else None, _doubt(self.classes.get(row[0], ()))
            )
            for row in data["rooms"]
        )
        self._bookings: dict[int, list[tuple[datetime, datetime]]] = defaultdict(list)
        for room, start, end in data["bookings"]:
            self._bookings[room].append(
                (datetime.fromisoformat(start), datetime.fromisoformat(end))
            )
        self._days: OrderedDict[date, Day] = OrderedDict()
        self._lock = Lock()

    def day(self, day: date) -> Day:
        with self._lock:
            if day in self._days:
                self._days.move_to_end(day)
                return self._days[day]
        built = self._build(day)
        with self._lock:
            self._days[day] = built
            while len(self._days) > CACHED_DAYS:
                self._days.popitem(last=False)
        return built

    def _build(self, day: date) -> Day:
        calendar = self.dataset.term.classify(day)
        hours = {
            h.building_id: DayHours(h.opens, h.closes, h.confidence == "building")
            for h in self.hours
            if h.applies_on(day)
        }
        bookings = self.dataset.bookings
        covered = bookings.room_ids if bookings and bookings.covers(day) else frozenset()
        first, last = start_of_day(day), end_of_day(day)
        rooms = []
        for info in self.rooms:
            meetings = {
                MeetingTime(c.weekday, c.starts_at, c.ends_at, c.starts_on, c.ends_on)
                for c in self.classes.get(info.id, ())
                if c.weekday == day.weekday() and c.starts_on <= day <= c.ends_on
            }
            booked = [
                (a, b)
                for a, b in (self._bookings.get(info.id, ()) if covered else ())
                if a < last and b > first
            ]
            room_hours = hours.get(info.building_id, hours.get(None))
            segments = build_day(calendar, meetings, room_hours, bookings=booked)
            rooms.append(RoomDay(info, tuple(segments), room_hours, info.id in covered))
        return Day(calendar, tuple(rooms))


def load_schedule(session: Session, term_id: str) -> Schedule:
    """Straight from the database."""
    return Schedule(snapshot.read(session, term_id))


class ScheduleCache:
    """The copy in this process, then the copy in the store, then the database."""

    def __init__(self) -> None:
        self._held: dict[tuple, tuple[float, Schedule]] = {}
        self._lock = Lock()

    def get(self, session: Session, store: Store | None, term_id: str) -> Schedule:
        key = self._key(session, store, term_id)
        # One request looks for a new copy while the others wait for it.
        with self._lock:
            held = self._held.get(key)
            if held and monotonic() - held[0] < CHECK_EVERY.total_seconds():
                return held[1]
            schedule = self._load(session, store, term_id, held[1] if held else None)
            self._held[key] = (monotonic(), schedule)
            return schedule

    def _load(
        self, session: Session, store: Store | None, term_id: str, held: Schedule | None
    ) -> Schedule:
        kept = _from_store(store, term_id) if store else None
        if kept and datetime.now(UTC) - kept.read_at < MAX_AGE:
            return kept
        try:
            return self._read(session, store, term_id)
        except SQLAlchemyError:
            # An older copy still says when it was read, and gets the old-data notice in time.
            if older := kept or held:
                log.warning("database unavailable, using an older schedule copy")
                return older
            raise

    @staticmethod
    def _key(session: Session, store: Store | None, term_id: str) -> tuple:
        # The addresses keep separate databases apart.
        return str(session.get_bind().url), store.url if store else None, term_id

    def renew(self, session: Session, store: Store | None, term_id: str) -> Schedule:
        """Read the database and replace the copies here and in the store."""
        schedule = self._read(session, store, term_id)
        with self._lock:
            self._held[self._key(session, store, term_id)] = (monotonic(), schedule)
        return schedule

    @staticmethod
    def _read(session: Session, store: Store | None, term_id: str) -> Schedule:
        data = snapshot.read(session, term_id)
        if store:
            try:
                store.run("SET", _store_key(term_id), snapshot.pack(data), "EX", 7 * 86400)
            except StoreError:
                log.warning("schedule copy not stored")
        return Schedule(data)

    def clear(self) -> None:
        with self._lock:
            self._held.clear()


def _store_key(term_id: str) -> str:
    return f"{PREFIX}schedule:{snapshot.VERSION}:{term_id}"


def _from_store(store: Store, term_id: str) -> Schedule | None:
    try:
        text = store.run("GET", _store_key(term_id))
        return Schedule(snapshot.unpack(text)) if text else None
    except StoreError:
        return None
    except (ValueError, LookupError, TypeError, EOFError, OSError, zlib.error) as exc:
        log.warning("stored schedule copy unreadable type=%s", type(exc).__name__)
        return None


schedules = ScheduleCache()


def distance_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> int:
    """Great-circle distance (haversine). Walking distance is longer."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return round(2 * 6_371_000 * math.asin(math.sqrt(a)))


def evaluate(day: Day, room_day: RoomDay, at: datetime) -> Availability:
    return status_at(room_day.segments, day.calendar, room_day.hours, at.astimezone(CAMPUS_TZ))


def find_rooms(
    day: Day,
    at: datetime,
    *,
    query: str | None = None,
    building: str | None = None,
    min_minutes: int = 0,
    sort: str = "longest",
    origin: tuple[float, float] | None = None,
    include_occupied: bool = False,
) -> list[Match]:
    """Rooms scheduled to be free at a moment, then (optionally) those free later that day."""
    matches: list[Match] = []
    for room_day in day.rooms:
        room = room_day.room
        if building and room.building_code != building.upper():
            continue
        if query and not room.matches(query):
            continue
        result = evaluate(day, room_day, at)
        if result.status is Status.SCHEDULED_FREE:
            minutes = result.available_minutes
        elif include_occupied and result.next_free_start and result.next_free_end:
            minutes = int((result.next_free_end - result.next_free_start).total_seconds() // 60)
        else:
            continue
        if minutes < min_minutes:
            continue
        distance = (
            distance_meters(*origin, room.latitude, room.longitude)
            if origin and room.latitude is not None and room.longitude is not None
            else None
        )
        matches.append(Match(room, result, distance))

    def order(match: Match) -> tuple:
        result, room = match.availability, match.room
        occupied = result.status is not Status.SCHEDULED_FREE
        wait = result.next_free_start.timestamp() if occupied else 0
        name = (room.building_name, room.number)
        # Rooms with one or two classes a week are often department rooms, so they
        # follow regular classrooms instead of topping the list with all-day gaps.
        longest = (room.doubt is not None, -result.available_minutes, *name)
        if sort == "nearest":
            far = match.distance_meters is None
            return (occupied, far, match.distance_meters or 0, wait, *longest)
        if sort == "building":
            return (occupied, *name)
        return (occupied, wait, *longest)

    return sorted(matches, key=order)
