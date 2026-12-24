"""The availability engine: pure functions, no database and no clock.

A day is split into consecutive segments, and the status at any moment is read
from the segment containing it. The timeline and the "free now" answer therefore
come from the same calculation. All intervals are half-open: [start, end).
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from enum import StrEnum

from app.availability.calendar import CalendarDay, DayKind
from app.timeutils import CAMPUS_TZ, end_of_day, minutes_between, start_of_day


class Status(StrEnum):
    SCHEDULED_OCCUPIED = "scheduled_occupied"
    SCHEDULED_FREE = "scheduled_free"
    UNKNOWN_SCHEDULE = "unknown_schedule"
    OUTSIDE_HOURS = "outside_hours"
    # No class is listed, but no opening hours are known at all.
    BUILDING_ACCESS_UNKNOWN = "building_access_unknown"
    # No class is listed, but the date is unusual (a break, for example).
    POSSIBLY_AVAILABLE = "possibly_available_unverified"


class Access(StrEnum):
    BUILDING_HOURS = "within_building_hours"  # hours published for this building
    GENERAL_HOURS = "within_general_hours"  # campus-wide classroom hours only
    OUTSIDE = "outside_published_hours"
    UNKNOWN = "unknown"


class OccupiedBy(StrEnum):
    CLASS = "class"
    # In the university's booking system but not in the class schedule.
    BOOKING = "booking"


class EndsBecause(StrEnum):
    CLASS = "class"
    BOOKING = "booking"
    CLOSING = "closing"
    END_OF_DAY = "end_of_day"


@dataclass(frozen=True)
class MeetingTime:
    """A weekly slot, already filtered to one room."""

    weekday: int
    starts_at: time
    ends_at: time
    starts_on: date
    ends_on: date

    def meets_on(self, day: date) -> bool:
        return self.weekday == day.weekday() and self.starts_on <= day <= self.ends_on


@dataclass(frozen=True)
class DayHours:
    """Published hours for one day. opens None means published as closed."""

    opens: time | None
    closes: time | None
    building_specific: bool


@dataclass(frozen=True)
class Segment:
    start: datetime
    end: datetime
    status: Status
    occupied_by: OccupiedBy | None = None


@dataclass(frozen=True)
class Availability:
    at: datetime
    status: Status
    occupied_by: OccupiedBy | None
    access: Access
    interval_start: datetime
    interval_end: datetime
    available_minutes: int  # 0 unless the status is scheduled_free
    ends_because: EndsBecause | None
    next_class_start: datetime | None
    next_free_start: datetime | None  # set while occupied
    next_free_end: datetime | None


def _merge(intervals: Iterable[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    merged: list[tuple[datetime, datetime]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _gap_status(calendar: CalendarDay, hours: DayHours | None, in_hours: bool, known: bool):
    if calendar.kind is DayKind.OUT_OF_TERM or not known:
        return Status.UNKNOWN_SCHEDULE
    if not in_hours or calendar.kind is DayKind.CLOSURE:
        return Status.OUTSIDE_HOURS
    if calendar.kind is DayKind.FINALS:
        return Status.UNKNOWN_SCHEDULE
    if not calendar.timetable_applies:
        return Status.POSSIBLY_AVAILABLE
    return Status.SCHEDULED_FREE if hours else Status.BUILDING_ACCESS_UNKNOWN


def build_day(
    calendar: CalendarDay,
    meetings: Iterable[MeetingTime],
    hours: DayHours | None,
    *,
    bookings: Iterable[tuple[datetime, datetime]] = (),
    schedule_known: bool = True,
) -> list[Segment]:
    """Split the campus-local day into segments covering midnight to midnight."""
    day = calendar.day
    day_start, day_end = start_of_day(day), end_of_day(day)

    def at(value: time) -> datetime:
        return datetime.combine(day, value, tzinfo=CAMPUS_TZ)

    occupied = (
        []
        if calendar.classes_suspended
        else _merge((at(m.starts_at), at(m.ends_at)) for m in meetings if m.meets_on(day))
    )
    booked = _merge(
        (max(start.astimezone(CAMPUS_TZ), day_start), min(end.astimezone(CAMPUS_TZ), day_end))
        for start, end in bookings
        if start < day_end and end > day_start
    )
    if hours is None:
        window = (day_start, day_end)
    elif hours.opens is None or hours.closes is None:
        window = None
    else:
        window = (at(hours.opens), at(hours.closes))

    edges = {
        day_start,
        day_end,
        *(edge for pair in (*occupied, *booked) for edge in pair),
        *(window or ()),
    }
    ordered = sorted(edges)
    segments: list[Segment] = []
    for start, end in zip(ordered, ordered[1:], strict=False):
        occupied_by = None
        if any(a <= start < b for a, b in occupied):
            status, occupied_by = Status.SCHEDULED_OCCUPIED, OccupiedBy.CLASS
        elif any(a <= start < b for a, b in booked):
            status, occupied_by = Status.SCHEDULED_OCCUPIED, OccupiedBy.BOOKING
        else:
            in_hours = window is not None and window[0] <= start < window[1]
            status = _gap_status(calendar, hours, in_hours, schedule_known)
        last = segments[-1] if segments else None
        if last and last.status is status and last.occupied_by is occupied_by:
            segments[-1] = Segment(last.start, end, status, occupied_by)
        else:
            segments.append(Segment(start, end, status, occupied_by))
    return segments


def _access(calendar: CalendarDay, hours: DayHours | None, at: datetime) -> Access:
    if calendar.kind is DayKind.CLOSURE:
        return Access.OUTSIDE
    # Published hours describe normal operation, so they say nothing about a break
    # or a date outside the term.
    if hours is None or calendar.kind in (DayKind.OUT_OF_TERM, DayKind.BREAK):
        return Access.UNKNOWN
    if hours.opens is None or hours.closes is None or not hours.opens <= at.time() < hours.closes:
        return Access.OUTSIDE
    return Access.BUILDING_HOURS if hours.building_specific else Access.GENERAL_HOURS


def status_at(
    segments: Sequence[Segment], calendar: CalendarDay, hours: DayHours | None, at: datetime
) -> Availability:
    """Read the status at one moment from a day built by build_day."""
    if at.tzinfo is None:
        raise ValueError("at must be timezone-aware")
    at = at.astimezone(CAMPUS_TZ)
    index = next((i for i, s in enumerate(segments) if s.start <= at < s.end), None)
    if index is None:
        raise ValueError("at is not on the day covered by these segments")
    current, later = segments[index], segments[index + 1 :]

    next_class = next((s.start for s in later if s.occupied_by is OccupiedBy.CLASS), None)
    next_booking = next((s.start for s in later if s.occupied_by is OccupiedBy.BOOKING), None)
    is_free = current.status is Status.SCHEDULED_FREE
    ends_because = None
    if is_free or current.status is Status.BUILDING_ACCESS_UNKNOWN:
        if next_class == current.end:
            ends_because = EndsBecause.CLASS
        elif next_booking == current.end:
            ends_because = EndsBecause.BOOKING
        elif later:
            ends_because = EndsBecause.CLOSING
        else:
            ends_because = EndsBecause.END_OF_DAY
    next_free = None
    if current.status is Status.SCHEDULED_OCCUPIED:
        next_free = next((s for s in later if s.status is Status.SCHEDULED_FREE), None)
    return Availability(
        at=at,
        status=current.status,
        occupied_by=current.occupied_by,
        access=_access(calendar, hours, at),
        interval_start=current.start,
        interval_end=current.end,
        available_minutes=minutes_between(at, current.end) if is_free else 0,
        ends_because=ends_because,
        next_class_start=next_class,
        next_free_start=next_free.start if next_free else None,
        next_free_end=next_free.end if next_free else None,
    )
