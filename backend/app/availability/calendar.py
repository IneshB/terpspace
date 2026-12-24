"""Decides whether the weekly timetable can be trusted on a given date."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum


class DayKind(StrEnum):
    REGULAR = "regular"
    OUT_OF_TERM = "out_of_term"
    BREAK = "break"
    CLOSURE = "closure"
    READING_DAY = "reading_day"
    FINALS = "finals"


@dataclass(frozen=True)
class SpecialPeriod:
    kind: DayKind
    name: str
    starts_on: date
    ends_on: date

    def covers(self, day: date) -> bool:
        return self.starts_on <= day <= self.ends_on


@dataclass(frozen=True)
class CalendarDay:
    day: date
    kind: DayKind
    message: str | None = None

    @property
    def timetable_applies(self) -> bool:
        return self.kind is DayKind.REGULAR

    @property
    def classes_suspended(self) -> bool:
        return self.kind in (DayKind.BREAK, DayKind.CLOSURE)


@dataclass(frozen=True)
class TermCalendar:
    term_id: str
    name: str
    starts_on: date
    ends_on: date
    periods: Sequence[SpecialPeriod] = ()

    def classify(self, day: date) -> CalendarDay:
        for period in self.periods:
            if period.covers(day):
                return CalendarDay(day, period.kind, _MESSAGES[period.kind].format(period.name))
        if self.starts_on <= day <= self.ends_on:
            return CalendarDay(day, DayKind.REGULAR)
        return CalendarDay(
            day,
            DayKind.OUT_OF_TERM,
            f"{self.name} classes run {self.starts_on:%B} {self.starts_on.day} to "
            f"{self.ends_on:%B} {self.ends_on.day}. TerpSpace has no schedule for this date, "
            "so it can't tell which rooms are free.",
        )

    def next_class_day(self, after: date) -> date | None:
        """First weekday after the given date on which the timetable applies."""
        day = max(after + timedelta(days=1), self.starts_on)
        while day <= self.ends_on:
            if day.weekday() < 5 and self.classify(day).timetable_applies:
                return day
            day += timedelta(days=1)
        return None


_MESSAGES = {
    DayKind.BREAK: "{}: regular classes don't meet. Rooms may be unused, but buildings can be "
    "locked or running on different hours.",
    DayKind.CLOSURE: "{}: the university is closed.",
    DayKind.READING_DAY: "{}: regular classes don't meet, and rooms may be booked for reviews and "
    "study sessions that TerpSpace can't see.",
    DayKind.FINALS: "{}: rooms are used for exams that aren't in the class schedule, so TerpSpace "
    "can't tell which are free.",
}
