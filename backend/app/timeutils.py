"""Campus-local time helpers. Recurring meetings are stored as local wall-clock times."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

CAMPUS_TZ = ZoneInfo("America/New_York")


class NonexistentLocalTimeError(ValueError):
    """The wall-clock time is skipped when daylight saving time starts."""


def localize(day: date, at: time) -> datetime:
    """Attach the campus zone. Repeated times in autumn resolve to the first occurrence."""
    local = datetime.combine(day, at, tzinfo=CAMPUS_TZ)
    if local.astimezone(UTC).astimezone(CAMPUS_TZ).replace(tzinfo=None) != local.replace(
        tzinfo=None
    ):
        raise NonexistentLocalTimeError(
            f"{day.isoformat()} {at:%H:%M} does not exist in campus time (clocks move forward)"
        )
    return local


def start_of_day(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=CAMPUS_TZ)


def end_of_day(day: date) -> datetime:
    return start_of_day(day + timedelta(days=1))


def minutes_between(start: datetime, end: datetime) -> int:
    """Elapsed minutes. Goes through UTC because same-zone subtraction ignores DST."""
    return int((end.astimezone(UTC) - start.astimezone(UTC)).total_seconds() // 60)
