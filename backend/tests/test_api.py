from datetime import UTC, datetime, time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.availability import service
from app.config import Settings, get_settings
from app.db import get_session, make_engine
from app.main import app
from app.models import IngestionRun, Meeting, Room

WED = "2027-02-03"


def use(engine, now: str = f"{WED}T10:30") -> TestClient:
    def session():
        with Session(engine) as s:
            yield s

    # Tests change the database between calls, so each starts without a copy.
    service.schedules.clear()
    app.dependency_overrides[get_session] = session
    app.dependency_overrides[get_settings] = lambda: Settings(terpspace_fixed_now=now)
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def clean():
    service.schedules.clear()
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def api(demo_engine) -> TestClient:
    return use(demo_engine)


def free_at(api, day=WED, at="10:30", **params) -> dict:
    response = api.get("/api/v1/free-at", params={"date": day, "time": at, **params})
    assert response.status_code == 200, response.text
    return response.json()


def codes(body: dict) -> set[str]:
    return {w["code"] for w in body["meta"]["warnings"]}


def error(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def test_free_now_matches_the_stored_timetable(api, demo_engine):
    """Recompute the answer straight from the meetings table."""
    body = api.get("/api/v1/free-now", params={"limit": 1000}).json()
    at = datetime.fromisoformat(f"{WED}T10:30")
    with Session(demo_engine) as session:
        listed = set(session.scalars(select(Room.slug).where(Room.hold_reason.is_(None))))
        busy = set(
            session.scalars(
                select(Room.slug)
                .join(Meeting, Meeting.room_id == Room.id)
                .where(
                    Meeting.weekday == 2,
                    Meeting.starts_at <= time(10, 30),
                    Meeting.ends_at > time(10, 30),
                    Meeting.starts_on <= at.date(),
                    Meeting.ends_on >= at.date(),
                )
            )
        )
    assert busy & listed
    assert {r["room"]["id"] for r in body["results"]} == listed - busy
    assert body["total"] == len(listed - busy)
    assert body["meta"]["eligible_rooms"] == len(listed)


def test_results_carry_evidence_and_uncertainty(api):
    body = api.get("/api/v1/free-now").json()
    assert body["meta"]["timezone"] == "America/New_York"
    assert body["meta"]["data"]["is_demo"] is True
    assert "demo_data" in codes(body)
    for item in body["results"]:
        assert item["status"] == "scheduled_free"
        assert item["interval_start"] <= item["at"] < item["interval_end"]
        assert ("access_not_confirmed" in item["flags"]) == (
            item["room"]["building"]["code"] not in {"ESJ", "CCC"}
        )


def test_longest_first_with_doubtful_rooms_last(api):
    results = free_at(api, limit=1000)["results"]
    keys = [(r["room"]["doubt"] is not None, -r["available_minutes"]) for r in results]
    assert keys == sorted(keys)
    assert any(r["room"]["doubt"] for r in results)
    assert all(
        (r["room"]["doubt"] is not None) == ("may_not_be_usable" in r["flags"]) for r in results
    )


def test_minimum_duration(api):
    results = free_at(api, min_minutes=120, limit=1000)["results"]
    assert results
    assert all(r["available_minutes"] >= 120 for r in results)


def test_building_filter_and_search(api):
    assert {r["room"]["building"]["code"] for r in free_at(api, building="esj")["results"]} == {
        "ESJ"
    }
    assert {r["room"]["building"]["code"] for r in free_at(api, q="iribe")["results"]} == {"IRB"}
    assert free_at(api, q="zzz")["total"] == 0


def test_include_occupied_adds_rooms_free_later(api):
    plain = free_at(api, limit=1000)
    more = free_at(api, limit=1000, include_occupied=True)
    extra = more["results"][plain["total"] :]
    assert more["results"][: plain["total"]] == plain["results"]
    assert extra
    assert all(r["status"] == "scheduled_occupied" and r["next_free_start"] for r in extra)


def test_nearest_sort(api):
    results = free_at(api, sort="nearest", lat=38.98669, lon=-76.94191, limit=1000)["results"]
    distances = [r["distance_meters"] for r in results]
    assert distances == sorted(distances)
    assert results[0]["room"]["building"]["code"] == "ESJ"


def test_pagination(api):
    everything = free_at(api, limit=1000)["results"]
    pages = [free_at(api, limit=7, offset=n)["results"] for n in range(0, len(everything), 7)]
    assert [r for page in pages for r in page] == everything
    assert free_at(api, offset=5000)["results"] == []


@pytest.mark.parametrize(
    ("day", "at", "kind", "warning", "next_day"),
    [
        ("2026-12-24", "12:00", "out_of_term", "special_date", "2027-01-27"),
        ("2027-03-17", "12:00", "break", "special_date", "2027-03-22"),
        ("2027-05-12", "12:00", "reading_day", "special_date", None),
        ("2027-05-14", "12:00", "finals", "special_date", None),
        ("2027-02-06", "12:00", "regular", "outside_hours", None),
        (WED, "23:00", "regular", "outside_hours", None),
    ],
)
def test_no_rooms_are_offered_when_it_cannot_be_known(api, day, at, kind, warning, next_day):
    body = free_at(api, day, at)
    assert body["total"] == 0
    assert body["meta"]["calendar"]["kind"] == kind
    assert body["meta"]["calendar"]["next_class_day"] == next_day
    assert warning in codes(body)


@pytest.mark.parametrize(
    "params",
    [
        {"date": "2027-02-30", "time": "10:00"},
        {"date": WED, "time": "25:00"},
        {"date": WED, "time": "10am"},
        {"date": WED, "time": "10:00-05:00"},
        {"date": WED},
        {"date": WED, "time": "10:00", "min_minutes": -1},
        {"date": WED, "time": "10:00", "min_minutes": "abc"},
        {"date": WED, "time": "10:00", "limit": 0},
        {"date": WED, "time": "10:00", "limit": 1001},
        {"date": WED, "time": "10:00", "offset": -1},
        {"date": WED, "time": "10:00", "lat": 38.9},
        {"date": WED, "time": "10:00", "sort": "nearest"},
        {"date": WED, "time": "10:00", "lat": 100, "lon": 0},
        {"date": "9999-12-31", "time": "10:00"},
    ],
)
def test_invalid_requests(api, params):
    assert error(api.get("/api/v1/free-at", params=params)) == (422, "invalid_request")


def test_skipped_hour_is_explained(api):
    response = api.get("/api/v1/free-at", params={"date": "2027-03-14", "time": "02:30"})
    assert error(response) == (422, "nonexistent_time")


def test_buildings(api):
    body = api.get("/api/v1/buildings").json()
    assert {b["code"] for b in body["results"]} == {"ESJ", "TYD", "IRB", "CCC", "SQH", "SKN"}
    assert api.get("/api/v1/buildings", params={"q": "tydings"}).json()["total"] == 1
    assert api.get("/api/v1/buildings", params={"q": "%"}).json()["total"] == 0
    detail = api.get("/api/v1/buildings/tyd").json()
    assert detail["room_count"] == len(detail["rooms"]) > 0
    assert error(api.get("/api/v1/buildings/NOPE")) == (404, "not_found")


def test_room_search(api):
    body = api.get("/api/v1/rooms", params={"q": "TYD-0130"}).json()
    assert [r["id"] for r in body["results"]] == ["TYD-0130"]
    page = api.get("/api/v1/rooms", params={"limit": 5, "offset": 5}).json()
    assert len(page["results"]) == 5
    assert page["total"] > 10


def test_room_detail_leaves_unknown_facts_empty(api):
    body = api.get("/api/v1/rooms/esj-2208").json()
    room = body["room"]
    assert room["id"] == "ESJ-2208"
    assert room["capacity"] is room["features"] is room["room_type"] is None
    assert len(body["hours"]) == 7
    assert all(h["building_specific"] and h["source_url"] for h in body["hours"])
    assert body["hours"][5]["opens"] is None
    assert body["week"]


def test_timeline_agrees_with_free_at(api):
    timeline = api.get("/api/v1/rooms/TYD-0130/timeline", params={"date": WED}).json()
    segments = timeline["segments"]
    assert all(a["end"] == b["start"] for a, b in zip(segments, segments[1:], strict=False))
    assert timeline["classes"]
    for segment in segments:
        at = datetime.fromisoformat(segment["start"]).strftime("%H:%M")
        found = free_at(api, at=at, q="TYD 0130")["results"]
        assert bool(found) == (segment["status"] == "scheduled_free")
        if found:
            assert found[0]["interval_end"] == segment["end"]


def test_timeline_in_spring_break_lists_no_classes(api):
    body = api.get("/api/v1/rooms/TYD-0130/timeline", params={"date": "2027-03-17"}).json()
    assert body["classes"] == []
    assert "scheduled_free" not in {x["status"] for x in body["segments"]}


def test_unexpected_errors_keep_the_error_shape(api, monkeypatch):
    def explode(*_args, **_kwargs):
        raise RuntimeError("internal detail")

    monkeypatch.setattr(service, "find_rooms", explode)
    response = api.get("/api/v1/free-now")
    assert error(response) == (500, "internal_error")
    assert "internal detail" not in response.text


def test_unknown_room_and_route(api):
    assert error(api.get("/api/v1/rooms/NOPE-1")) == (404, "not_found")
    assert error(api.get("/api/v1/rooms/NOPE-1/timeline")) == (404, "not_found")
    far = api.get("/api/v1/rooms/TYD-0130/timeline", params={"date": "9999-12-31"})
    assert error(far) == (422, "invalid_request")
    assert error(api.get("/nope")) == (404, "not_found")


def test_repeat_requests_do_not_use_the_database(api, demo_engine):
    free_at(api)
    statements = []
    event.listen(
        demo_engine, "before_cursor_execute", lambda *args: statements.append(args[2].lower())
    )
    free_at(api, min_minutes=30)
    assert statements == []


def test_no_import_is_an_error_not_an_empty_list(engine):
    api = use(engine)
    assert error(api.get("/api/v1/free-now")) == (503, "schedule_unavailable")
    assert error(api.get("/api/v1/buildings")) == (503, "schedule_unavailable")
    assert api.get("/api/health").status_code == 200


def test_database_failure_is_reported():
    api = use(make_engine("postgresql+psycopg://nobody:hidden@localhost:1/none"))
    app.dependency_overrides[get_settings] = lambda: Settings(cron_secret="s" * 40)
    owner = {"Authorization": f"Bearer {'s' * 40}"}
    for path in ("/api/v1/free-now", "/api/health"):
        response = api.get(path, headers=owner)
        assert error(response) == (503, "database_unavailable")
        assert "hidden" not in response.text
    # Without the secret it never asks the database.
    for headers in ({}, {"Authorization": "Bearer wrong"}):
        assert api.get("/api/health", headers=headers).json() == {"status": "ok"}


def test_old_live_data_is_flagged_as_stale(engine):
    from app.ingestion.pipeline import run_ingestion
    from app.providers.fixture import FixtureProvider

    run_ingestion(engine, FixtureProvider(), "202701")
    for as_of, stale in [
        (datetime(2027, 2, 1, 12, tzinfo=UTC), True),
        (datetime(2027, 2, 3, 12, tzinfo=UTC), False),
    ]:
        with Session(engine) as session:
            session.execute(update(IngestionRun).values(is_demo=False, data_as_of=as_of))
            session.commit()
        body = use(engine).get("/api/v1/free-now").json()
        assert body["meta"]["data"]["is_stale"] is stale
        assert ("stale_data" in codes(body)) is stale
        assert body["total"] > 0


def test_statements_time_out_in_every_transaction(demo_engine):
    engine = make_engine(demo_engine.url.render_as_string(False), statement_timeout_ms=100)
    with Session(engine) as session:
        for _ in range(2):
            assert session.scalar(text("SHOW statement_timeout")) == "100ms"
            with pytest.raises(OperationalError, match="statement timeout"):
                session.execute(text("SELECT pg_sleep(1)"))
            session.rollback()
    engine.dispose()


@pytest.mark.parametrize(
    "path",
    ["rooms?q=%00", "buildings?q=a%00", "buildings/a%00", "rooms?offset=99999999999999999999"],
)
def test_unusable_input_is_the_callers_error(api, path):
    reply = api.get(f"/api/v1/{path}")
    assert error(reply) == (422, "invalid_request")


def test_every_answer_has_security_headers(api):
    for path in ("/api/health", "/api/v1/nope", "/api/v1/rooms?limit=0", "/api/v1/rooms?q=%00"):
        headers = api.get(path).headers
        assert headers["x-content-type-options"] == "nosniff"
        assert "default-src 'none'" in headers["content-security-policy"]


def test_vercel_allows_no_other_origin():
    assert Settings(vercel="1").cors_origins == []
    assert Settings().cors_origins == ["http://localhost:3000"]
    assert Settings(terpspace_cors_origins="https://a.example").cors_origins == [
        "https://a.example"
    ]


def test_the_restricted_login_can_run_the_api_and_nothing_more(demo_engine):
    script = (Path(__file__).parents[2] / "scripts" / "api-role.sql").read_text()
    with demo_engine.connect() as connection, connection.begin() as transaction:
        if not connection.scalar(
            text("SELECT rolcreaterole OR rolsuper FROM pg_roles WHERE rolname = current_user")
        ):
            pytest.skip("this database user can't create roles")
        connection.exec_driver_sql(script)
        # PostgreSQL 16 doesn't let the creator act as the new role until it is granted.
        connection.exec_driver_sql("GRANT terpspace_api TO CURRENT_USER")
        connection.exec_driver_sql("SET LOCAL ROLE terpspace_api")
        tables = connection.scalars(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ).all()
        writable = set()
        for table in tables:
            for right in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                if connection.scalar(
                    text("SELECT has_table_privilege(:t, :r)"), {"t": table, "r": right}
                ):
                    writable.add((table, right))
        assert writable == {
            (t, r)
            for t in ("check_ins", "check_in_limits", "push_subscriptions")
            for r in ("INSERT", "UPDATE", "DELETE")
        } | {("usage_counts", "INSERT"), ("usage_counts", "UPDATE")}
        assert not connection.scalar(text("SELECT has_schema_privilege('public', 'CREATE')"))
        transaction.rollback()
