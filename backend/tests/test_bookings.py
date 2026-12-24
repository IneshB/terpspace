"""The sample is a trimmed copy of what 25Live returned for Thursday, February 4, 2027."""

from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.availability import service
from app.availability.calendar import CalendarDay, DayKind
from app.availability.engine import (
    DayHours,
    EndsBecause,
    MeetingTime,
    OccupiedBy,
    Status,
    build_day,
    status_at,
)
from app.ingestion import bookings as importer
from app.ingestion.bookings import clear_bookings, import_bookings
from app.ingestion.pipeline import IngestionError
from app.main import app
from app.models import Booking, BookingFeed
from app.providers.base import ProviderError
from app.providers.live25 import Live25, parse_bookings, parse_rooms
from app.timeutils import CAMPUS_TZ
from tests.conftest import TERM
from tests.test_api import use

DATA = Path(__file__).parent / "data"
SPACES = (DATA / "25live_spaces.xml").read_text()
RESERVATIONS = (DATA / "25live_reservations.xml").read_text()
THU = date(2027, 2, 4)
NOW = datetime(2027, 2, 4, 6, 0, tzinfo=CAMPUS_TZ)


def at(hour: int, minute: int = 0, day: date = THU) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=CAMPUS_TZ)


def reservation(space: str, start: str, end: str, state: str = "1") -> str:
    return (
        f"<r25:reservation><r25:reservation_state>{state}</r25:reservation_state>"
        f"<r25:reservation_start_dt>{start}</r25:reservation_start_dt>"
        f"<r25:reservation_end_dt>{end}</r25:reservation_end_dt>"
        f"<r25:space_reservation><r25:space_id>{space}</r25:space_id></r25:space_reservation>"
        "</r25:reservation>"
    )


def with_extra(*extra: str) -> str:
    return RESERVATIONS.replace("</r25:reservations>", "".join(extra) + "</r25:reservations>")


def live25(reservations: str = RESERVATIONS, spaces: str = SPACES, status: int = 200) -> Live25:
    empty = '<r25:reservations xmlns:r25="http://www.collegenet.com/r25"/>'

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("spaces.xml"):
            return httpx.Response(status, text=spaces)
        assert request.url.params["scope"] == "minimal"
        first = request.url.params["start_dt"] == "20270204"
        return httpx.Response(status, text=reservations if first else empty)

    transport = httpx.MockTransport(handler)
    return Live25(httpx.Client(base_url="https://test/run", transport=transport), backoff=0)


@pytest.fixture(autouse=True)
def clean(demo_engine, monkeypatch):
    # The sample is one day long.
    monkeypatch.setattr(importer, "DAYS", 1)
    service.day_cache.clear()
    yield
    app.dependency_overrides.clear()
    clear_bookings(demo_engine)


def timeline(engine, room: str, day: date = THU) -> dict:
    api = use(engine, f"{THU}T06:00")
    return api.get(f"/api/v1/rooms/{room}/timeline", params={"date": str(day)}).json()


def test_the_sample_agrees_with_the_class_schedule(demo_engine):
    stats = import_bookings(demo_engine, live25(), TERM, NOW)
    assert stats["rooms"] > 0
    assert stats["classes_expected"] >= 20
    assert stats["classes_found"] == stats["classes_expected"]


def test_a_booked_room_is_not_shown_as_free(demo_engine):
    rooms = {slug: number for number, slug in parse_rooms(SPACES).items()}
    results = use(demo_engine, f"{THU}T18:00").get("/api/v1/free-now?limit=1000").json()["results"]
    room = next(r["room"]["id"] for r in results if r["room"]["id"] in rooms)
    booked = [
        reservation(rooms[room], "2027-02-04T17:30:00-05:00", "2027-02-04T19:00:00-05:00"),
        reservation(rooms[room], "2027-02-04T20:00:00-05:00", "2027-02-04T21:00:00-05:00", "99"),
    ]
    import_bookings(demo_engine, live25(with_extra(*booked)), TERM, NOW)

    api = use(demo_engine, f"{THU}T18:00")
    body = api.get("/api/v1/free-now?limit=1000").json()
    assert room not in {r["room"]["id"] for r in body["results"]}
    assert body["meta"]["bookings"]["includes_date"] is True
    now = api.get(f"/api/v1/rooms/{room}").json()["now"]
    assert (now["status"], now["occupied_by"]) == ("scheduled_occupied", "booking")
    # The cancelled booking at 8 PM takes nothing.
    assert now["next_free_start"] == "2027-02-04T19:00:00-05:00"
    assert now["next_free_end"] == "2027-02-04T22:00:00-05:00"
    refused = api.put(
        "/api/v1/check-in", json={"room_id": room}, headers={"X-Visitor-Id": "a" * 32}
    )
    assert refused.status_code == 409


def test_what_is_not_covered_is_said(demo_engine):
    import_bookings(demo_engine, live25(), TERM, NOW)
    covered = next(iter(parse_rooms(SPACES).values()))
    assert timeline(demo_engine, covered)["bookings_checked"] is True
    later = timeline(demo_engine, covered, THU + timedelta(days=1))
    assert later["bookings_checked"] is False
    assert later["meta"]["bookings"]["includes_date"] is False
    clear_bookings(demo_engine)
    assert timeline(demo_engine, covered)["meta"]["bookings"] is None


HEAD = '<r25:reservations xmlns:r25="http://www.collegenet.com/r25">'


@pytest.mark.parametrize(
    ("source", "reason"),
    [
        (live25(status=404), "HTTP 404"),
        (live25(status=503), "after 3 attempts"),
        (live25("<html>Sign in</html>"), "expected reservations"),
        (live25("not xml"), "isn't XML"),
        (live25(f"{HEAD}</r25:reservations>"), "no bookings"),
        (live25(spaces='<r25:spaces xmlns:r25="http://www.collegenet.com/r25"/>'), "no bookings"),
        # A cut-off answer has bookings, but lacks most known classes.
        (
            live25(
                HEAD
                + reservation(
                    next(iter(parse_rooms(SPACES))),
                    "2027-02-04T08:00:00-05:00",
                    "2027-02-04T09:00:00-05:00",
                )
                + "</r25:reservations>"
            ),
            "known classes",
        ),
    ],
)
def test_a_failed_read_keeps_the_last_good_bookings(demo_engine, source, reason):
    import_bookings(demo_engine, live25(), TERM, NOW)
    with Session(demo_engine) as session:
        before = session.scalar(select(func.count()).select_from(Booking))
    with pytest.raises((IngestionError, ProviderError), match=reason):
        import_bookings(demo_engine, source, TERM, NOW + timedelta(hours=1))
    with Session(demo_engine) as session:
        assert session.scalar(select(func.count()).select_from(Booking)) == before > 0
        assert session.scalar(select(BookingFeed)).read_at == NOW


def test_losing_many_rooms_is_refused(demo_engine):
    import_bookings(demo_engine, live25(), TERM, NOW)
    lines = SPACES.splitlines()
    half = "\n".join([lines[0], *lines[1 : len(lines) // 2], lines[-1]])
    with pytest.raises(IngestionError, match="of our rooms"):
        import_bookings(demo_engine, live25(spaces=half), TERM, NOW)


def test_only_times_are_stored():
    assert {c.name for c in Booking.__table__.columns} == {"room_id", "starts_at", "ends_at"}


def test_unreadable_times_stop_the_import():
    bad = HEAD + reservation("1", "soon", "later") + "</r25:reservations>"
    with pytest.raises(ProviderError, match="unreadable"):
        parse_bookings(bad, {"1": "AAA-1"})


def test_bookings_and_classes_share_a_day():
    calendar = CalendarDay(THU, DayKind.REGULAR, None)
    hours = DayHours(at(7).time(), at(22).time(), True)
    lecture = MeetingTime(3, at(10).time(), at(11).time(), THU, THU)
    day = build_day(
        calendar,
        [lecture],
        hours,
        bookings=[(at(10), at(11)), (at(10, 30), at(12)), (at(23, day=date(2027, 2, 3)), at(1))],
    )
    seen = [(s.start.hour, s.status, s.occupied_by) for s in day]
    assert seen == [
        (0, Status.SCHEDULED_OCCUPIED, OccupiedBy.BOOKING),
        (1, Status.OUTSIDE_HOURS, None),
        (7, Status.SCHEDULED_FREE, None),
        (10, Status.SCHEDULED_OCCUPIED, OccupiedBy.CLASS),
        (11, Status.SCHEDULED_OCCUPIED, OccupiedBy.BOOKING),
        (12, Status.SCHEDULED_FREE, None),
        (22, Status.OUTSIDE_HOURS, None),
    ]
    morning = status_at(day, calendar, hours, at(9))
    assert morning.ends_because is EndsBecause.CLASS
    only_booked = build_day(calendar, [], hours, bookings=[(at(18), at(19))])
    assert status_at(only_booked, calendar, hours, at(17)).ends_because is EndsBecause.BOOKING


def test_clearing_removes_everything(demo_engine):
    import_bookings(demo_engine, live25(), TERM, NOW)
    clear_bookings(demo_engine)
    with Session(demo_engine) as session:
        assert session.scalar(select(func.count()).select_from(Booking)) == 0
        assert session.scalar(select(BookingFeed)) is None
        session.execute(delete(Booking))
