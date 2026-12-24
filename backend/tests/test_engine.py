from datetime import date, datetime, time

import pytest

from app.availability.calendar import CalendarDay, DayKind, SpecialPeriod, TermCalendar
from app.availability.engine import (
    Access,
    DayHours,
    EndsBecause,
    MeetingTime,
    Segment,
    Status,
    build_day,
    status_at,
)
from app.timeutils import CAMPUS_TZ, NonexistentLocalTimeError, localize, minutes_between

TERM = TermCalendar(
    "202701",
    "Spring 2027",
    date(2027, 1, 27),
    date(2027, 5, 11),
    (
        SpecialPeriod(DayKind.BREAK, "Spring break", date(2027, 3, 14), date(2027, 3, 21)),
        SpecialPeriod(DayKind.READING_DAY, "Reading Day", date(2027, 5, 12), date(2027, 5, 12)),
        SpecialPeriod(DayKind.FINALS, "Final exams", date(2027, 5, 13), date(2027, 5, 20)),
    ),
)
WED = date(2027, 2, 3)
OPEN = DayHours(time(7), time(22), building_specific=False)
CLOSED = DayHours(None, None, building_specific=False)


def meeting(start: str, end: str, weekday=2, first=TERM.starts_on, last=TERM.ends_on):
    return MeetingTime(weekday, time.fromisoformat(start), time.fromisoformat(end), first, last)


def check(at: str, *meetings, day=WED, hours=OPEN, known=True, calendar=None):
    calendar = calendar or TERM.classify(day)
    segments = build_day(calendar, meetings, hours, schedule_known=known)
    return status_at(segments, calendar, hours, localize(day, time.fromisoformat(at)))


def hhmm(value: datetime | None) -> str | None:
    return f"{value:%H:%M}" if value else None


# --- ordinary days


def test_no_classes_today_is_free_until_closing():
    result = check("10:30", meeting("09:00", "12:00", weekday=1))
    assert result.status is Status.SCHEDULED_FREE
    assert (hhmm(result.interval_start), hhmm(result.interval_end)) == ("07:00", "22:00")
    assert result.available_minutes == 690
    assert result.ends_because is EndsBecause.CLOSING
    assert result.next_class_start is None


def test_class_later_limits_the_free_interval():
    result = check("10:30", meeting("16:00", "16:50"))
    assert result.status is Status.SCHEDULED_FREE
    assert hhmm(result.interval_end) == hhmm(result.next_class_start) == "16:00"
    assert result.available_minutes == 330
    assert result.ends_because is EndsBecause.CLASS


def test_occupied_reports_when_it_next_becomes_free():
    result = check("14:00", meeting("13:30", "14:50"), meeting("19:00", "20:00"))
    assert result.status is Status.SCHEDULED_OCCUPIED
    assert result.available_minutes == 0
    assert (hhmm(result.next_free_start), hhmm(result.next_free_end)) == ("14:50", "19:00")


@pytest.mark.parametrize(
    ("at", "status"),
    [
        ("09:59", Status.SCHEDULED_FREE),
        ("10:00", Status.SCHEDULED_OCCUPIED),
        ("10:49", Status.SCHEDULED_OCCUPIED),
        ("10:50", Status.SCHEDULED_FREE),
    ],
)
def test_intervals_are_half_open(at, status):
    assert check(at, meeting("10:00", "10:50")).status is status


def test_adjacent_classes_leave_no_gap():
    result = check("10:50", meeting("10:00", "10:50"), meeting("10:50", "11:40"))
    assert result.status is Status.SCHEDULED_OCCUPIED
    assert hhmm(result.interval_start) == "10:00"
    assert hhmm(result.next_free_start) == "11:40"


def test_overlapping_and_repeated_meetings_merge():
    lecture = meeting("10:00", "11:15")
    result = check("10:30", lecture, lecture, meeting("11:00", "12:00"), meeting("10:10", "10:20"))
    assert (hhmm(result.interval_start), hhmm(result.interval_end)) == ("10:00", "12:00")


def test_other_weekdays_do_not_count():
    tuesday = meeting("10:00", "11:00", weekday=1)
    assert check("10:30", tuesday).status is Status.SCHEDULED_FREE
    assert check("10:30", tuesday, day=date(2027, 2, 2)).status is Status.SCHEDULED_OCCUPIED


def test_half_semester_course_only_blocks_its_own_weeks():
    first_half = meeting("10:00", "11:00", last=date(2027, 3, 12))
    assert check("10:30", first_half, day=date(2027, 3, 10)).status is Status.SCHEDULED_OCCUPIED
    assert check("10:30", first_half, day=date(2027, 3, 24)).status is Status.SCHEDULED_FREE


def test_segments_cover_the_whole_day_without_gaps_or_overlap():
    day = TERM.classify(WED)
    segments = build_day(day, [meeting("06:30", "07:30"), meeting("21:00", "22:30")], OPEN)
    assert segments[0].start == localize(WED, time(0))
    assert segments[-1].end == localize(date(2027, 2, 4), time(0))
    assert all(a.end == b.start for a, b in zip(segments, segments[1:], strict=False))
    assert [s.status for s in segments] == [
        Status.OUTSIDE_HOURS,
        Status.SCHEDULED_OCCUPIED,
        Status.SCHEDULED_FREE,
        Status.SCHEDULED_OCCUPIED,
        Status.OUTSIDE_HOURS,
    ]


# --- hours


def test_closing_before_the_next_class_ends_the_interval():
    hours = DayHours(time(7), time(16), building_specific=True)
    result = check("15:00", meeting("18:00", "19:00"), hours=hours)
    assert hhmm(result.interval_end) == "16:00"
    assert result.available_minutes == 60
    assert result.ends_because is EndsBecause.CLOSING
    assert result.access is Access.BUILDING_HOURS


@pytest.mark.parametrize("at", ["06:59", "22:00", "23:30"])
def test_outside_published_hours_is_never_free(at):
    result = check(at)
    assert result.status is Status.OUTSIDE_HOURS
    assert result.access is Access.OUTSIDE
    assert result.available_minutes == 0


def test_published_as_closed_all_day():
    assert check("12:00", day=date(2027, 2, 6), hours=CLOSED).status is Status.OUTSIDE_HOURS


def test_unknown_hours_are_not_reported_as_free():
    result = check("12:00", meeting("15:00", "16:00"), hours=None)
    assert result.status is Status.BUILDING_ACCESS_UNKNOWN
    assert result.access is Access.UNKNOWN
    assert result.available_minutes == 0
    assert hhmm(result.interval_end) == "15:00"


def test_general_hours_are_marked_as_general():
    assert check("12:00").access is Access.GENERAL_HOURS


# --- missing data and special dates


def test_missing_schedule_is_unknown_not_free():
    assert check("12:00", known=False).status is Status.UNKNOWN_SCHEDULE


@pytest.mark.parametrize("day", [date(2026, 12, 24), date(2027, 1, 26), date(2027, 5, 21)])
def test_outside_the_term_is_unknown_at_every_hour(day):
    for at in ("03:00", "12:00", "23:00"):
        result = check(at, day=day)
        assert result.status is Status.UNKNOWN_SCHEDULE
        assert result.access is Access.UNKNOWN


def test_term_boundaries_are_inclusive():
    assert check("12:00", day=TERM.starts_on).status is Status.SCHEDULED_FREE
    assert check("12:00", day=TERM.ends_on).status is Status.SCHEDULED_FREE


def test_spring_break_suspends_classes_without_claiming_rooms_are_free():
    for day in (date(2027, 3, 15), date(2027, 3, 19)):
        result = check("10:30", meeting("10:00", "11:00", weekday=day.weekday()), day=day)
        assert result.status is Status.POSSIBLY_AVAILABLE
        assert result.access is Access.UNKNOWN
        assert result.available_minutes == 0


def test_reading_day_is_unverified():
    assert check("12:00", day=date(2027, 5, 12)).status is Status.POSSIBLY_AVAILABLE


def test_finals_are_unknown_but_listed_classes_still_count():
    friday = date(2027, 5, 14)
    late = meeting("10:00", "11:00", weekday=4, last=date(2027, 5, 20))
    assert check("10:30", late, day=friday).status is Status.SCHEDULED_OCCUPIED
    assert check("12:00", late, day=friday).status is Status.UNKNOWN_SCHEDULE


def test_closure_day():
    closure = CalendarDay(WED, DayKind.CLOSURE, "Closed")
    result = check("10:30", meeting("10:00", "11:00"), calendar=closure)
    assert result.status is Status.OUTSIDE_HOURS
    assert result.access is Access.OUTSIDE


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        (date(2026, 12, 24), date(2027, 1, 27)),
        (date(2027, 2, 5), date(2027, 2, 8)),
        (date(2027, 3, 12), date(2027, 3, 22)),
        (date(2027, 5, 11), None),
    ],
)
def test_next_class_day(after, expected):
    assert TERM.next_class_day(after) == expected


# --- daylight saving time


def long_term() -> TermCalendar:
    return TermCalendar("x", "Test", date(2027, 1, 1), date(2027, 12, 31))


def test_spring_forward_day_is_23_hours_and_keeps_wall_clock_times():
    sunday = date(2027, 3, 14)
    calendar = long_term().classify(sunday)
    sunday_class = meeting("10:00", "11:00", weekday=6)
    segments = build_day(calendar, [sunday_class], None)
    assert minutes_between(segments[0].start, segments[-1].end) == 23 * 60
    assert hhmm(segments[1].start) == "10:00"
    assert minutes_between(segments[0].start, segments[0].end) == 9 * 60


def test_fall_back_day_is_25_hours():
    sunday = date(2027, 11, 7)
    segments = build_day(long_term().classify(sunday), [], OPEN)
    assert minutes_between(segments[0].start, segments[-1].end) == 25 * 60


def test_free_minutes_count_elapsed_time_across_a_clock_change():
    sunday = date(2027, 3, 14)
    hours = DayHours(time(1), time(4), building_specific=True)
    result = check("01:30", day=sunday, hours=hours, calendar=long_term().classify(sunday))
    assert result.available_minutes == 90


def test_same_wall_clock_class_on_both_sides_of_the_change():
    before, after = date(2027, 3, 10), date(2027, 3, 24)
    for day in (before, after):
        assert check("10:00", meeting("10:00", "10:50"), day=day).status is (
            Status.SCHEDULED_OCCUPIED
        )
    assert localize(before, time(10)).utcoffset() != localize(after, time(10)).utcoffset()


def test_skipped_local_time_is_rejected():
    with pytest.raises(NonexistentLocalTimeError):
        localize(date(2027, 3, 14), time(2, 30))


def test_repeated_local_time_uses_the_first_occurrence():
    assert localize(date(2027, 11, 7), time(1, 30)).utcoffset().total_seconds() == -4 * 3600


def test_naive_or_wrong_day_timestamps_are_rejected():
    calendar = TERM.classify(WED)
    segments: list[Segment] = build_day(calendar, [], OPEN)
    with pytest.raises(ValueError, match="timezone"):
        status_at(segments, calendar, OPEN, datetime(2027, 2, 3, 10))  # noqa: DTZ001
    with pytest.raises(ValueError, match="not on the day"):
        status_at(segments, calendar, OPEN, datetime(2027, 2, 4, 10, tzinfo=CAMPUS_TZ))
