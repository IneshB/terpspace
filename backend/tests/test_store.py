"""The shared store: the same rules as the database, without keeping the database awake."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, event, select
from sqlalchemy.orm import Session

from app import presence, presence_store, usage
from app import store as store_module
from app.availability import service, snapshot
from app.config import Settings, get_settings
from app.main import app
from app.models import CheckIn, IngestionRun, UsageCount
from app.store import StoreError, get_store
from tests.test_api import WED, error, free_at, use
from tests.test_presence import ANA, BEN, enter
from tests.upstash import Upstash

SECRET = "s" * 40


@pytest.fixture
def upstash() -> Upstash:
    return Upstash()


@pytest.fixture(autouse=True)
def clean(demo_engine):
    forget()
    yield
    forget()
    app.dependency_overrides.clear()
    with Session(demo_engine) as session:
        session.execute(delete(UsageCount))
        session.commit()


def forget() -> None:
    """What another server process would know: nothing."""
    service.schedules.clear()
    presence_store.clear()
    usage._memory_limit.clear()


def connect(engine, upstash: Upstash, now: str = f"{WED}T10:30", **settings):
    api = use(engine, now)
    chosen = Settings(terpspace_fixed_now=now, cron_secret=SECRET, **settings)
    app.dependency_overrides[get_settings] = lambda: chosen
    app.dependency_overrides[get_store] = upstash.store
    return api


@pytest.fixture
def api(demo_engine, upstash):
    return connect(demo_engine, upstash)


@pytest.fixture
def free(api) -> list[dict]:
    results = api.get("/api/v1/free-now", params={"limit": 1000}).json()["results"]
    return sorted(results, key=lambda r: -r["available_minutes"])


@pytest.fixture
def statements(demo_engine):
    seen = []

    def listen(*args) -> None:
        seen.append(args[2])

    event.listen(demo_engine, "before_cursor_execute", listen)
    yield seen
    event.remove(demo_engine, "before_cursor_execute", listen)


def counts(api, visitor: str | None = None, **params) -> dict:
    headers = {"X-Visitor-Id": visitor} if visitor else {}
    return api.get("/api/v1/presence", headers=headers, params=params).json()


def test_open_pages_never_use_the_database(api, free, statements):
    forget()  # A process that just started, with a copy already in the store.
    statements.clear()
    room = free[0]["room"]["id"]
    for path in (
        "/free-now",
        f"/free-at?date={WED}&time=14:00",
        "/free-at?date=2027-03-01&time=09:00",
        "/metadata",
        "/buildings",
        f"/buildings/{room.split('-')[0]}",
        "/rooms?q=1",
        f"/rooms/{room}",
        f"/rooms/{room}/timeline",
        "/presence",
    ):
        assert api.get(f"/api/v1{path}").status_code == 200, path
    assert enter(api, ANA, room).status_code == 200
    assert counts(api, ANA)["mine"]["room_id"] == room
    assert api.delete("/api/v1/check-in", headers={"X-Visitor-Id": ANA}).status_code == 200
    assert api.post("/api/v1/usage", json={"building": "TYD"}).status_code == 204
    assert statements == []


def test_answers_are_the_same_as_without_the_store(demo_engine, upstash, free):
    room = free[0]["room"]["id"]
    paths = [
        "/free-now?limit=1000&include_occupied=true",
        "/metadata",
        "/buildings",
        "/rooms",
        f"/rooms/{room}",
        f"/rooms/{room}/timeline?date=2027-02-05",
    ]
    api = connect(demo_engine, upstash)
    api.get("/api/v1/metadata")
    forget()
    kept = [api.get(f"/api/v1{p}").json() for p in paths]
    api = use(demo_engine)
    app.dependency_overrides[get_store] = lambda: None
    assert [api.get(f"/api/v1{p}").json() for p in paths] == kept


def test_open_pages_share_one_reading(api, upstash):
    upstash.commands.clear()
    for _ in range(20):
        counts(api, ANA)
    assert upstash.commands == ["HGETALL"]


def test_one_room_at_a_time_and_exact_counts(api, free, upstash, demo_engine):
    first, second = free[0]["room"]["id"], free[1]["room"]["id"]
    enter(api, ANA, first)
    assert enter(api, BEN, first.lower()).json()["counts"] == {first: 2}
    body = enter(api, ANA, second).json()
    assert body["counts"] == {first: 1, second: 1}
    assert body["mine"]["room_id"] == second
    assert body["mine"]["room_name"] == second.replace("-", " ")
    for _ in range(2):
        left = api.delete("/api/v1/check-in", headers={"X-Visitor-Id": ANA}).json()
        assert left["counts"] == {first: 1} and left["mine"] is None

    rooms = [r["room"]["id"] for r in free[:8]]
    with ThreadPoolExecutor(8) as pool:
        replies = list(pool.map(lambda room: enter(api, ANA, room).status_code, rooms))
    assert set(replies) == {200}
    assert upstash.redis.hlen(presence_store.KEY) == 2
    # Nothing in the store shows a visitor's ID or address, and the database holds no copy.
    assert ANA not in str(upstash.redis.hgetall(presence_store.KEY))
    with Session(demo_engine) as session:
        assert session.scalar(select(CheckIn)) is None


def test_ends_after_two_hours_or_at_the_next_class(demo_engine, api, free, upstash):
    long = free[0]
    short = next(r for r in reversed(free) if r["ends_because"] == "class")
    mine = enter(api, ANA, long["room"]["id"]).json()["mine"]
    assert datetime.fromisoformat(mine["expires_at"]) == datetime.fromisoformat(
        f"{WED}T12:30-05:00"
    )
    mine = enter(api, BEN, short["room"]["id"]).json()["mine"]
    assert datetime.fromisoformat(mine["expires_at"]) == datetime.fromisoformat(
        short["interval_end"]
    )
    # A shared answer doesn't outlive the check-ins in it.
    later = connect(demo_engine, upstash, f"{WED}T12:30")
    assert counts(later, ANA)["counts"] == {}
    assert counts(later, ANA)["mine"] is None
    room = later.get("/api/v1/free-now").json()["results"][0]["room"]["id"]
    assert enter(later, "c" * 32, room).json()["counts"] == {room: 1}
    assert upstash.redis.hlen(presence_store.KEY) == 1
    assert 0 < upstash.redis.ttl(presence_store.KEY) <= presence_store.KEEP_SECONDS


def test_your_own_change_shows_in_every_process(api, free, upstash):
    room = free[0]["room"]["id"]
    assert counts(api)["counts"] == {}
    before = dict(presence_store._shared)
    changed = enter(api, ANA, room).json()["counted_at"]
    # Another process still shares the answer from before the check-in.
    presence_store._shared.update(before)
    assert counts(api, ANA)["mine"] is None
    assert counts(api, ANA, since=changed)["mine"]["room_id"] == room
    upstash.commands.clear()
    assert counts(api, ANA, since=changed)["mine"]
    assert upstash.commands == []
    assert "error" in counts(api, since="2027-02-03T10:30")


def test_limits_per_network(demo_engine, api, free, upstash, monkeypatch):
    monkeypatch.setattr(presence, "PER_NETWORK", 5)
    monkeypatch.setattr(presence, "PER_NETWORK_AND_ROOM", 3)
    api = connect(demo_engine, upstash, vercel=True)
    first, second = free[0]["room"]["id"], free[1]["room"]["id"]
    here, elsewhere = {"x-vercel-forwarded-for": "192.0.2.7"}, {"x-forwarded-for": "198.51.100.9"}
    with ThreadPoolExecutor(8) as pool:
        replies = pool.map(lambda n: enter(api, f"{n:032x}", first, **here).status_code, range(12))
    assert sorted(replies) == [200] * 3 + [429] * 9
    assert error(enter(api, ANA, first, **here)) == (429, "too_many_check_ins")
    assert {enter(api, ANA, second, **here).status_code for _ in range(9)} == {200}
    assert enter(api, BEN, second, **here).status_code == 200
    assert enter(api, "c" * 32, second, **here).status_code == 429
    assert enter(api, "d" * 32, second, **elsewhere).status_code == 200
    keys = [k for k in upstash.redis.scan_iter() if ":limit:" in k]
    assert keys and not any("192.0.2" in k for k in keys)
    assert all(0 < upstash.redis.ttl(k) <= 3600 for k in keys)

    # Repeats are free of that limit, but can't use up the store.
    monkeypatch.setattr(presence_store, "DIRECT_PER_NETWORK", 1)
    leave = {"X-Visitor-Id": ANA, **here}
    upstash.commands.clear()
    assert api.delete("/api/v1/check-in", headers=leave).status_code == 429
    assert enter(api, ANA, second, **here).status_code == 429
    assert upstash.commands == []


def test_a_broken_store_hides_counts_but_not_rooms(demo_engine, upstash, free):
    forget()
    upstash.down = True
    api = connect(demo_engine, upstash)
    assert free_at(api)["results"]
    assert error(api.get("/api/v1/presence")) == (503, "check_ins_unavailable")
    room = free[0]["room"]["id"]
    assert error(enter(api, ANA, room)) == (503, "check_ins_unavailable")
    assert "store.example" not in enter(api, ANA, room).text
    upstash.down = False
    assert enter(api, ANA, room).status_code == 200
    assert counts(api)["counts"] == {room: 1}


def test_old_or_damaged_copies_are_read_again(demo_engine, api, upstash, statements):
    key = service._store_key("202701")
    for damage in ("not a copy", snapshot.pack({"run": 1}), None):
        api.get("/api/v1/metadata")
        good = upstash.redis.get(key)
        if damage is None:
            data = snapshot.unpack(good)
            data["read_at"] = (datetime.now(UTC) - service.MAX_AGE).isoformat()
            damage = snapshot.pack(data)
        upstash.redis.set(key, damage)
        forget()
        statements.clear()
        assert api.get("/api/v1/metadata").status_code == 200
        assert statements
        assert upstash.redis.get(key) != damage


def test_an_alert_run_passes_on_a_new_import(demo_engine, api):
    before = api.get("/api/v1/metadata").json()["data"]["data_as_of"]
    with Session(demo_engine) as session:
        run = session.scalar(select(IngestionRun))
        old, run.data_as_of = run.data_as_of, run.data_as_of + timedelta(days=1)
        session.commit()
        try:
            forget()
            assert api.get("/api/v1/metadata").json()["data"]["data_as_of"] == before
            headers = {"Authorization": f"Bearer {SECRET}"}
            assert api.post("/api/v1/push-run", headers=headers).status_code == 200
            forget()
            assert api.get("/api/v1/metadata").json()["data"]["data_as_of"] > before
        finally:
            run.data_as_of = old
            session.commit()


def totals(engine) -> dict[tuple[str, str], int]:
    with Session(engine) as session:
        return {(r.measure, r.label): r.count for r in session.scalars(select(UsageCount))}


def test_usage_totals_move_to_the_database_once(demo_engine, api, upstash, monkeypatch):
    def send(**body):
        assert api.post("/api/v1/usage", json=body).status_code == 204

    send(search={"later": False, "results": 12}, building="TYD")
    send(search={"later": True, "results": 0}, favorite="TYD-1102")
    send(building="my name", favorite="call 555-0100")
    assert totals(demo_engine) == {}
    expected = {
        ("search hour", "10:00"): 2,
        ("search type", "now"): 1,
        ("search type", "another time"): 1,
        ("search results", "10 to 49"): 1,
        ("search results", "none"): 1,
        ("building", "TYD"): 1,
        ("favorite added", "TYD-1102"): 1,
    }
    with Session(demo_engine) as session:
        # A run that fails before the database has them leaves them for the next one.
        with monkeypatch.context() as patch:
            patch.setattr(usage, "_add", lambda *_: 1 / 0)
            with pytest.raises(ZeroDivisionError):
                usage.move(session, upstash.store())
        send(building="TYD")
        assert usage.move(session, upstash.store()) == 7
        assert totals(demo_engine) == expected
        assert usage.move(session, upstash.store()) == 1
        assert usage.move(session, upstash.store()) == 0
    assert totals(demo_engine) == expected | {("building", "TYD"): 2}


def test_usage_limit(demo_engine, api, upstash, monkeypatch):
    monkeypatch.setattr(usage, "PER_NETWORK", 2)
    for _ in range(4):
        assert api.post("/api/v1/usage", json={"building": "TYD"}).status_code == 204
    assert upstash.redis.hvals(usage.KEY) == ["2"]


def test_settings_and_errors(upstash, caplog):
    assert get_store(Settings()) is None
    assert get_store(Settings(kv_rest_api_url="https://store.example")) is None
    pair = {"upstash_redis_rest_url": "https://b.example/", "upstash_redis_rest_token": "t"}
    assert get_store(Settings(**pair)).url == "https://b.example"
    vercel = {"kv_rest_api_url": "https://a.example", "kv_rest_api_token": "t"}
    assert get_store(Settings(**pair, **vercel)).url == "https://a.example"

    store = upstash.store()
    assert store.run("SET", "a", "b") == "OK"
    with pytest.raises(StoreError):
        store.run("HGETALL", "a")
    with pytest.raises(StoreError):
        store.run_all(["GET", "a"], ["HGETALL", "a"])
    wrong = store_module.Store("https://store.example", "wrong", store._client)
    with pytest.raises(StoreError):
        wrong.run("GET", "a")
    upstash.down = True
    with pytest.raises(StoreError):
        store.run("GET", "a")
    assert "store.example" not in caplog.text
