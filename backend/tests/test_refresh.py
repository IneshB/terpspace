from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import cli, closures, push, refresh
from app.api.routes import get_provider
from app.availability import service
from app.availability.service import ClassSlot, Doubt, _doubt
from app.config import Settings, get_settings
from app.db import get_engine
from app.main import app
from app.models import Booking, BookingFeed, ClosedDay, IngestionRun
from app.providers.base import ProviderError
from app.providers.fixture import FixtureProvider
from app.store import get_store
from tests.test_api import WED, codes, error, free_at, use
from tests.upstash import Upstash

SECRET = "s" * 40
OWNER = {"Authorization": f"Bearer {SECRET}"}


@pytest.fixture(autouse=True)
def clean(engine):
    yield
    service.schedules.clear()
    app.dependency_overrides.clear()


class Counting(FixtureProvider):
    calls = 0
    fails = False

    def fetch(self, term_id: str):
        self.calls += 1
        if self.fails:
            raise ProviderError("sections: HTTP 500 after 4 attempts")
        return super().fetch(term_id)


def connect(engine, provider, upstash=None, **settings):
    api = use(engine)
    chosen = Settings(terpspace_fixed_now=f"{WED}T10:30", cron_secret=SECRET, **settings)
    app.dependency_overrides[get_settings] = lambda: chosen
    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_provider] = lambda: provider
    app.dependency_overrides[get_store] = lambda: upstash.store() if upstash else None
    return api


def runs(engine) -> list[str]:
    with Session(engine) as session:
        return list(session.scalars(select(IngestionRun.status).order_by(IngestionRun.id)))


def test_only_the_scheduler_can_refresh(engine):
    provider = Counting()
    api = connect(engine, provider)
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": SECRET}):
        assert error(api.post("/api/v1/refresh", headers=headers)) == (404, "not_found")
    assert provider.calls == 0
    assert runs(engine) == []


def test_the_second_morning_run_only_acts_if_the_first_failed(engine):
    provider, upstash = Counting(), Upstash()
    provider.fails = True
    api = connect(engine, provider, upstash)
    reply = api.post("/api/v1/refresh", headers=OWNER)
    assert error(reply) == (502, "refresh_failed")
    assert runs(engine) == ["failed"]

    provider.fails = False
    assert api.post("/api/v1/refresh", headers=OWNER).json() == {"result": "refreshed"}
    assert api.post("/api/v1/refresh", headers=OWNER).json() == {"result": "already refreshed"}
    assert provider.calls == 2
    assert runs(engine) == ["failed", "succeeded"]

    # The next day it runs again, and visitors get the new schedule from the store.
    with Session(engine) as session:
        session.execute(update(IngestionRun).values(finished_at=datetime.now(UTC) - timedelta(1)))
        session.commit()
        service.schedules.renew(session, upstash.store(), "202701")
    service.schedules.clear()
    assert api.post("/api/v1/refresh", headers=OWNER).json() == {"result": "refreshed"}
    service.schedules.clear()
    refreshed = api.get("/api/v1/metadata").json()["data"]["refreshed_at"]
    assert datetime.now(UTC) - datetime.fromisoformat(refreshed) < timedelta(minutes=1)


def test_bookings_follow_their_setting(engine, monkeypatch):
    asked = []
    monkeypatch.setattr(refresh, "import_bookings", lambda *args: asked.append(args[2]))
    for setting, expected in (("", []), ("on", ["202701"])):
        api = connect(engine, Counting(), bookings=setting)
        monkeypatch.setattr(refresh, "RECENT", timedelta(0))
        assert api.post("/api/v1/refresh", headers=OWNER).status_code == 200
        assert asked == expected
    now = datetime.now(UTC)
    with Session(engine) as session:
        session.add(BookingFeed(id=1, read_at=now, covers_from=WED, covers_to=WED, room_ids=[1]))
        session.add(Booking(room_id=1, starts_at=now, ends_at=now + timedelta(hours=1)))
        session.commit()
    api = connect(engine, Counting(), bookings="off")
    assert api.post("/api/v1/refresh", headers=OWNER).status_code == 200
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Booking)) == 0


def test_the_backup_skips_after_a_recent_refresh(engine, monkeypatch, capsys):
    provider = Counting()
    monkeypatch.setattr(cli, "get_engine", lambda: engine)
    monkeypatch.setattr(cli, "UmdioProvider", lambda: provider)
    assert cli.main(["ingest", "--unless-newer-than", "20"]) == 0
    assert provider.calls == 1
    with Session(engine) as session:
        session.execute(update(IngestionRun).values(is_demo=False))
        session.commit()
    assert cli.main(["ingest", "--unless-newer-than", "20"]) == 0
    assert "already refreshed" in capsys.readouterr().out
    assert provider.calls == 1


def test_a_closed_day_shows_no_free_rooms_and_survives_a_refresh(engine, monkeypatch, capsys):
    monkeypatch.setattr(cli, "get_engine", lambda: engine)
    api = connect(engine, Counting())
    api.post("/api/v1/refresh", headers=OWNER)
    room = free_at(api)["results"][0]["room"]["id"]
    assert cli.main(["close-day", WED, "--reason", "  Snow   day "]) == 0
    assert '"2027-02-03": "Snow day"' in capsys.readouterr().out

    monkeypatch.setattr(refresh, "RECENT", timedelta(0))
    assert api.post("/api/v1/refresh", headers=OWNER).json() == {"result": "refreshed"}
    body = free_at(api)
    assert body["results"] == []
    assert body["meta"]["calendar"]["kind"] == "closure"
    assert body["meta"]["calendar"]["message"] == "Snow day: the university is closed."
    assert body["meta"]["calendar"]["next_class_day"] == "2027-02-04"
    assert "special_date" in codes(body)
    reply = api.put("/api/v1/check-in", json={"room_id": room}, headers={"X-Visitor-Id": "a" * 32})
    assert error(reply) == (409, "room_not_free")
    assert free_at(api, day="2027-02-04")["results"]
    with Session(engine) as session:
        day = service.load_schedule(session, "202701").day(date.fromisoformat(WED))
        start = datetime(2027, 2, 3, 0, tzinfo=UTC)
        assert push.openings(day, start, start + timedelta(hours=28)) == {}

    assert cli.main(["reopen-day", WED]) == 0
    service.schedules.clear()
    assert free_at(api)["results"]
    assert cli.main(["reopen-day", WED]) == 1


def test_closing_checks_the_day_and_the_reason(engine, monkeypatch, caplog):
    monkeypatch.setattr(cli, "get_engine", lambda: engine)
    today = date(2027, 2, 9)
    assert closures.parse_day("Today ", today) == today
    assert closures.parse_day("tomorrow", today) == date(2027, 2, 10)
    for day, reason in (("02/10/2027", ""), ("2026-07-04", ""), (WED, "x" * 61), (WED, "a\x00b")):
        assert cli.main(["close-day", day, "--reason", reason]) == 1
    assert "Write the day as today" in caplog.text
    with Session(engine) as session:
        assert session.scalar(select(ClosedDay)) is None
        # Finals week too: a closure counts before the exam notice.
        closures.close(session, "202701", date(2027, 5, 14), "")
        assert closures.listed(session) == {"2027-05-14": "Campus closure"}
        session.execute(delete(ClosedDay))
        session.commit()


def slots(*classes: tuple[str, str]) -> list[ClassSlot]:
    first, last = date(2027, 1, 27), date(2027, 5, 11)
    return [
        ClassSlot(1, i % 5, time(8 + i // 5), time(9 + i // 5), course, first, last, kind, "", 1)
        for i, (course, kind) in enumerate(classes)
    ]


def test_which_rooms_get_a_label():
    history, biology = ("HIST100", "class"), ("BSCI170", "class")
    lab = ("BSCI170", "lab")
    assert _doubt(slots(history, biology)) is Doubt.FEW_CLASSES
    assert _doubt(slots(*[history] * 5)) is Doubt.ONE_DEPARTMENT
    assert _doubt(slots(*[history] * 6)) is None
    assert _doubt(slots(*[history] * 2, biology)) is None
    assert _doubt(slots(*[lab] * 10, *[history] * 10)) is Doubt.MOSTLY_LABS
    assert _doubt(slots(*[lab] * 4, *[history] * 5)) is None
