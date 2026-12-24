"""Loads one day's schedule and runs the engine over it.

A day is read with one indexed query and cached per ingestion run, so repeated
requests do no schedule work and a new import is picked up immediately.
"""

import math
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from threading import Lock

from sqlalchemy import select
from sqlalchemy.orm import Session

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
from app.models import (
    Booking,
    BookingFeed,
    Building,
    BuildingHours,
    CalendarException,
    IngestionRun,
    Meeting,
    Room,
    Term,
)
from app.timeutils import CAMPUS_TZ, end_of_day, start_of_day

RARELY_SCHEDULED_SLOTS = 2
CACHED_DAYS = 32


class DatasetUnavailableError(RuntimeError):
    """No successful import exists, so nothing can be said about any room."""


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


@dataclass(frozen=True)
class RoomInfo:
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
    weekly_slots: int

    @property
    def rarely_scheduled(self) -> bool:
        return self.weekly_slots <= RARELY_SCHEDULED_SLOTS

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


def load_dataset(session: Session, term_id: str) -> Dataset:
    run = session.scalar(
        select(IngestionRun)
        .where(IngestionRun.term_id == term_id, IngestionRun.status == "succeeded")
        .order_by(IngestionRun.finished_at.desc())
        .limit(1)
    )
    term = session.get(Term, term_id)
    if run is None or term is None:
        raise DatasetUnavailableError(f"no schedule has been imported for term {term_id}")
    periods = session.scalars(
        select(CalendarException)
        .where(CalendarException.term_id == term_id)
        .order_by(CalendarException.starts_on)
    )
    feed = session.scalar(select(BookingFeed))
    return Dataset(
        run_id=run.id,
        term=TermCalendar(
            term.id,
            term.name,
            term.starts_on,
            term.ends_on,
            tuple(SpecialPeriod(DayKind(p.kind), p.name, p.starts_on, p.ends_on) for p in periods),
        ),
        provider=run.provider,
        is_demo=run.is_demo,
        data_as_of=run.data_as_of,
        refreshed_at=run.finished_at,
        unassigned_meetings=run.stats.get("meetings_room_tba", 0),
        bookings=Bookings(feed.read_at, feed.covers_from, feed.covers_to, frozenset(feed.room_ids))
        if feed
        else None,
    )


def room_query():
    return (
        select(Room, Building)
        .join(Building, Room.building_id == Building.id)
        .where(Room.hold_reason.is_(None))
        .order_by(Building.name, Room.number)
    )


def room_info(room: Room, building: Building) -> RoomInfo:
    return RoomInfo(
        id=room.id,
        slug=room.slug,
        number=room.display_number,
        building_id=building.id,
        building_code=building.code,
        building_name=building.name or building.code,
        latitude=building.latitude,
        longitude=building.longitude,
        room_type=room.room_type,
        capacity=room.capacity,
        features=tuple(room.features) if room.features else None,
        weekly_slots=room.weekly_slots,
    )


def _load_hours(session: Session, day: date) -> dict[int | None, DayHours]:
    rows = session.scalars(
        select(BuildingHours).where(
            BuildingHours.weekday == day.weekday(),
            (BuildingHours.effective_from.is_(None)) | (BuildingHours.effective_from <= day),
            (BuildingHours.effective_to.is_(None)) | (BuildingHours.effective_to >= day),
        )
    )
    return {r.building_id: DayHours(r.opens, r.closes, r.confidence == "building") for r in rows}


def load_day(session: Session, dataset: Dataset, day: date) -> Day:
    calendar = dataset.term.classify(day)
    hours = _load_hours(session, day)
    meetings: dict[int, list[MeetingTime]] = defaultdict(list)
    rows = session.execute(
        select(
            Meeting.room_id, Meeting.starts_at, Meeting.ends_at, Meeting.starts_on, Meeting.ends_on
        )
        .where(
            Meeting.term_id == dataset.term.term_id,
            Meeting.is_active,
            Meeting.weekday == day.weekday(),
            Meeting.starts_on <= day,
            Meeting.ends_on >= day,
        )
        .distinct()
    )
    for room_id, starts_at, ends_at, starts_on, ends_on in rows:
        meetings[room_id].append(MeetingTime(day.weekday(), starts_at, ends_at, starts_on, ends_on))
    booked: dict[int, list[tuple[datetime, datetime]]] = defaultdict(list)
    covered = frozenset()
    if dataset.bookings and dataset.bookings.covers(day):
        covered = dataset.bookings.room_ids
        for booking in session.scalars(
            select(Booking).where(
                Booking.starts_at < end_of_day(day), Booking.ends_at > start_of_day(day)
            )
        ):
            booked[booking.room_id].append((booking.starts_at, booking.ends_at))
    rooms = []
    for room, building in session.execute(room_query()):
        info = room_info(room, building)
        room_hours = hours.get(info.building_id, hours.get(None))
        rooms.append(
            RoomDay(
                info,
                tuple(
                    build_day(
                        calendar,
                        meetings.get(info.id, ()),
                        room_hours,
                        bookings=booked.get(info.id, ()),
                    )
                ),
                room_hours,
                info.id in covered,
            )
        )
    return Day(calendar, tuple(rooms))


class DayCache:
    def __init__(self, size: int = CACHED_DAYS) -> None:
        self._size = size
        self._days: OrderedDict[tuple, Day] = OrderedDict()
        self._lock = Lock()

    def get(self, session: Session, dataset: Dataset, day: date) -> Day:
        # The database URL keeps separate databases apart.
        read_at = dataset.bookings.read_at if dataset.bookings else None
        key = (str(session.get_bind().url), dataset.run_id, read_at, day)
        with self._lock:
            if key in self._days:
                self._days.move_to_end(key)
                return self._days[key]
        loaded = load_day(session, dataset, day)
        with self._lock:
            self._days[key] = loaded
            while len(self._days) > self._size:
                self._days.popitem(last=False)
        return loaded

    def clear(self) -> None:
        with self._lock:
            self._days.clear()


day_cache = DayCache()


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
        longest = (room.rarely_scheduled, -result.available_minutes, *name)
        if sort == "nearest":
            far = match.distance_meters is None
            return (occupied, far, match.distance_meters or 0, wait, *longest)
        if sort == "building":
            return (occupied, *name)
        return (occupied, wait, *longest)

    return sorted(matches, key=order)
