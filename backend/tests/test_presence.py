from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import presence as store
from app.availability import service
from app.config import Settings, get_settings
from app.main import app
from app.models import CheckIn, CheckInLimit
from tests.test_api import WED, error, use

ANA, BEN = "a" * 32, "b" * 32


@pytest.fixture(autouse=True)
def clean(demo_engine):
    service.day_cache.clear()
    yield
    app.dependency_overrides.clear()
    with Session(demo_engine) as session:
        session.execute(delete(CheckIn))
        session.execute(delete(CheckInLimit))
        session.commit()


@pytest.fixture
def api(demo_engine) -> TestClient:
    return use(demo_engine)


@pytest.fixture
def free(api) -> list[dict]:
    """Rooms free at 10:30, longest first."""
    results = api.get("/api/v1/free-now", params={"limit": 1000}).json()["results"]
    return sorted(results, key=lambda r: -r["available_minutes"])


def enter(api, visitor: str, room: str, **headers: str):
    return api.put(
        "/api/v1/check-in", json={"room_id": room}, headers={"X-Visitor-Id": visitor, **headers}
    )


def presence(api, visitor: str | None = None) -> dict:
    headers = {"X-Visitor-Id": visitor} if visitor else {}
    return api.get("/api/v1/presence", headers=headers).json()


def test_counts_students_per_room(api, free):
    first, second = free[0]["room"]["id"], free[1]["room"]["id"]
    assert presence(api)["counts"] == {}
    enter(api, ANA, first)
    body = enter(api, BEN, first.lower()).json()
    assert body["counts"] == {first: 2}
    enter(api, "c" * 32, second)
    assert presence(api)["counts"] == {first: 2, second: 1}
    assert presence(api)["mine"] is None
    assert presence(api, ANA)["mine"]["room_id"] == first


def test_a_student_is_in_one_room_at_a_time(api, free, demo_engine):
    first, second = free[0]["room"]["id"], free[1]["room"]["id"]
    enter(api, ANA, first)
    enter(api, ANA, first)
    assert presence(api)["counts"] == {first: 1}
    body = enter(api, ANA, second).json()
    assert body["counts"] == {second: 1}
    assert body["mine"]["room_id"] == second

    rooms = [r["room"]["id"] for r in free[:8]]
    with ThreadPoolExecutor(8) as pool:
        replies = list(pool.map(lambda room: enter(api, ANA, room).status_code, rooms))
    assert set(replies) == {200}
    with Session(demo_engine) as session:
        assert session.scalar(select(func.count()).select_from(CheckIn)) == 1


def test_leaving(api, free):
    room = free[0]["room"]["id"]
    enter(api, ANA, room)
    enter(api, BEN, room)
    for _ in range(2):
        reply = api.delete("/api/v1/check-in", headers={"X-Visitor-Id": ANA})
        assert reply.status_code == 200
        assert reply.json()["counts"] == {room: 1}
        assert reply.json()["mine"] is None


def test_ends_after_two_hours_and_is_then_deleted(api, free, demo_engine):
    long = free[0]
    assert long["available_minutes"] > 180
    enter(api, ANA, long["room"]["id"])
    ends = datetime.fromisoformat(presence(api, ANA)["mine"]["expires_at"])
    assert ends == datetime.fromisoformat(f"{WED}T12:30-05:00")
    assert presence(use(demo_engine, f"{WED}T12:29"), ANA)["mine"]
    later = use(demo_engine, f"{WED}T12:30")
    assert presence(later, ANA)["counts"] == {}
    assert presence(later, ANA)["mine"] is None
    assert enter(later, BEN, long["room"]["id"]).status_code == 200
    with Session(demo_engine) as session:
        assert session.scalar(select(func.count()).select_from(CheckIn)) == 1


def test_ends_when_the_next_class_starts(api, free):
    short = next(r for r in reversed(free) if r["ends_because"] == "class")
    assert short["available_minutes"] < 120
    mine = enter(api, ANA, short["room"]["id"]).json()["mine"]
    assert datetime.fromisoformat(mine["expires_at"]) == datetime.fromisoformat(
        short["interval_end"]
    )


def test_only_rooms_scheduled_free_now(api, free, demo_engine):
    everything = api.get(
        "/api/v1/free-now", params={"limit": 1000, "include_occupied": True}
    ).json()["results"]
    busy = next(r for r in everything if r["status"] == "scheduled_occupied")
    assert error(enter(api, ANA, busy["room"]["id"])) == (409, "room_not_free")
    assert error(enter(api, ANA, "ESJ-9999")) == (404, "not_found")
    room = free[0]["room"]["id"]
    for closed in (f"{WED}T23:00", "2027-02-06T12:00", "2027-03-17T12:00", "2026-12-24T12:00"):
        assert error(enter(use(demo_engine, closed), ANA, room)) == (409, "room_not_free")
    assert presence(api)["counts"] == {}


def test_a_refused_move_keeps_the_current_room(api, free):
    room = free[0]["room"]["id"]
    enter(api, ANA, room)
    enter(api, ANA, "ESJ-9999")
    assert presence(api, ANA)["mine"]["room_id"] == room


@pytest.mark.parametrize("visitor", ["", "short", "A" * 32, "a" * 33, "a" * 31 + "'"])
def test_rejects_malformed_visitor_ids(api, visitor):
    assert error(enter(api, visitor, "ESJ-2208")) == (422, "invalid_request")


def test_needs_a_visitor_id(api):
    assert error(api.put("/api/v1/check-in", json={"room_id": "x"})) == (422, "invalid_request")
    assert error(api.delete("/api/v1/check-in")) == (422, "invalid_request")


def test_stores_only_a_hash_and_never_changes_availability(api, free, demo_engine):
    before = api.get("/api/v1/free-now").json()["results"]
    reply = enter(api, ANA, free[0]["room"]["id"])
    assert reply.headers["cache-control"] == "no-store"
    assert ANA not in reply.text
    with Session(demo_engine) as session:
        assert ANA not in session.scalar(select(CheckIn.visitor_hash))
    assert api.get("/api/v1/free-now").json()["results"] == before


def test_the_website_may_send_check_ins(api):
    def preflight(origin: str):
        return api.options(
            "/api/v1/check-in",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "PUT",
                "Access-Control-Request-Headers": "content-type,x-visitor-id",
            },
        )

    assert preflight("http://localhost:3000").status_code == 200
    assert preflight("https://elsewhere.example").status_code == 400


def on_vercel(vercel: bool = True) -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(
        terpspace_fixed_now=f"{WED}T10:30", vercel=vercel
    )


def test_one_network_cannot_invent_a_crowd(api, free, demo_engine, monkeypatch):
    monkeypatch.setattr(store, "PER_NETWORK", 5)
    monkeypatch.setattr(store, "PER_NETWORK_AND_ROOM", 3)
    on_vercel()
    first, second = free[0]["room"]["id"], free[1]["room"]["id"]
    here, elsewhere = {"x-vercel-forwarded-for": "192.0.2.7"}, {"x-forwarded-for": "198.51.100.9"}

    with ThreadPoolExecutor(8) as pool:
        replies = pool.map(lambda n: enter(api, f"{n:032x}", first, **here).status_code, range(12))
    assert sorted(replies) == [200] * 3 + [429] * 9
    reply = enter(api, ANA, first, **here)
    assert error(reply) == (429, "too_many_check_ins")
    assert reply.headers["retry-after"] == "600"
    assert presence(api)["counts"] == {first: 3}

    assert enter(api, ANA, second, **here).status_code == 200
    # Repeating a check-in is not a new one, so it is never refused or counted.
    assert {enter(api, ANA, second, **here).status_code for _ in range(9)} == {200}
    assert enter(api, BEN, second, **here).status_code == 200
    assert enter(api, "c" * 32, second, **here).status_code == 429
    assert enter(api, "d" * 32, second, **elsewhere).status_code == 200

    # No address is stored.
    with Session(demo_engine) as session:
        rows = session.scalars(select(CheckInLimit)).all()
        assert all(len(r.key) == 64 for r in rows)
        store.delete_expired(session, max(r.expires_at for r in rows))
        assert session.scalar(select(func.count()).select_from(CheckInLimit)) == 0


def test_forged_address_headers_are_ignored_off_vercel(api, free, monkeypatch):
    monkeypatch.setattr(store, "PER_NETWORK_AND_ROOM", 1)
    room = free[0]["room"]["id"]
    assert enter(api, ANA, room, **{"x-forwarded-for": "192.0.2.1"}).status_code == 200
    assert enter(api, BEN, room, **{"x-forwarded-for": "192.0.2.2"}).status_code == 429


def test_an_ipv6_network_counts_as_one():
    assert store._network("2001:db8:1:2::5") == store._network("2001:db8:1:2:ffff::9")
    assert store._network("2001:db8:1:2::5") != store._network("2001:db8:1:3::5")
    assert store._network("::ffff:192.0.2.1") == store._network("192.0.2.1")
