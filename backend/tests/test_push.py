import base64
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import http_ece
import pytest
import requests
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid02
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import push
from app.availability import service
from app.config import Settings, get_settings
from app.main import app
from app.models import CheckInLimit, PushSubscription
from app.store import get_store
from app.timeutils import CAMPUS_TZ
from tests.test_api import WED, error, use
from tests.upstash import Upstash

SECRET = "test-only-secret-that-is-long-enough"
BROWSER = ec.generate_private_key(ec.SECP256R1())
AUTH = b"0123456789abcdef"
b64 = push._encode
KEYS = {
    "p256dh": b64(BROWSER.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)),
    "auth": b64(AUTH),
}
ENDPOINT = "https://web.push.apple.com/one"


@pytest.fixture(autouse=True)
def clean(demo_engine):
    service.schedules.clear()
    yield
    app.dependency_overrides.clear()
    with Session(demo_engine) as session:
        session.execute(delete(PushSubscription))
        session.execute(delete(CheckInLimit))
        session.commit()


def client(engine, now: str = f"{WED}T10:20", secret: str = SECRET):
    api = use(engine)
    settings = Settings(terpspace_fixed_now=now, cron_secret=secret)
    app.dependency_overrides[get_settings] = lambda: settings
    return api


@pytest.fixture
def sent(monkeypatch) -> list[tuple[str, dict, dict]]:
    """Stands in for the push services. Reads each message as the browser would."""
    calls = []

    def post(url, data=None, headers=None, timeout=None, **_):
        assert timeout
        plain = http_ece.decrypt(data, private_key=BROWSER, auth_secret=AUTH, version="aes128gcm")
        calls.append((url, json.loads(plain), headers))
        response = requests.Response()
        response.status_code = 410 if url.endswith("gone") else 500 if "bad" in url else 201
        return response

    monkeypatch.setattr(requests, "post", post)
    return calls


def subscribe(api, rooms, endpoint: str = ENDPOINT, keys=KEYS, **more):
    body = {"endpoint": endpoint, "keys": keys, "rooms": rooms, **more}
    return api.put("/api/v1/push-subscription", json=body)


def run(api, secret: str = SECRET):
    return api.post("/api/v1/push-run", headers={"Authorization": f"Bearer {secret}"})


def opening(api, engine, now: str = f"{WED}T10:20", least: int = 45) -> dict[str, tuple]:
    at = datetime.fromisoformat(now).replace(tzinfo=CAMPUS_TZ)
    with Session(engine) as session:
        day = service.load_schedule(session, "202701").day(at.date())
    found = push.openings(day, at, at + push.LOOK_AHEAD)
    return {k: v for k, v in found.items() if v[1].end - v[1].start >= timedelta(minutes=least)}


def test_a_favourite_room_is_announced_once(demo_engine, sent):
    api = client(demo_engine)
    slug, (name, free) = next(iter(opening(api, demo_engine).items()))
    assert subscribe(api, [slug.lower()]).status_code == 204
    assert run(api).json() == {"sent": 1, "gone": 0, "failed": 0}
    url, body, headers = sent[0]
    assert url == ENDPOINT
    assert body["title"] == f"{name} is free from {free.start:%I:%M %p}".replace("from 0", "from ")
    assert "Based on the class schedule" in body["body"]
    assert body["url"] == f"/rooms/{slug}"
    # Signed with the key the browser was given.
    token, key = headers["Authorization"].removeprefix("vapid ").split(",")
    assert key.strip() == f"k={api.get('/api/v1/push').json()['public_key']}"
    assert Vapid02.verify(headers["Authorization"])
    claims = json.loads(push._decode(token.removeprefix("t=").split(".")[1]))
    assert claims["aud"] == "https://web.push.apple.com"

    # The same run again, and the next one 30 minutes later, don't repeat it.
    assert run(api).json()["sent"] == 0
    run(client(demo_engine, f"{WED}T10:50"))
    assert not any(b["url"] == f"/rooms/{slug}" and b == body for _, b, _ in sent[1:])


def test_overlapping_runs_send_one_message(demo_engine, sent):
    api = client(demo_engine)
    subscribe(api, [next(iter(opening(api, demo_engine)))])
    with ThreadPoolExecutor(6) as pool:
        replies = [r.json()["sent"] for r in pool.map(lambda _: run(api), range(6))]
    assert sum(replies) == len(sent) == 1


def test_no_opening_is_missed_when_runs_start_late(demo_engine, sent):
    """Runs are planned at :05 and :35 and may start up to 15 minutes after."""
    start = datetime.fromisoformat(f"{WED}T07:05").replace(tzinfo=CAMPUS_TZ)
    with Session(demo_engine) as session:
        day = service.load_schedule(session, "202701").day(start.date())
    everything = push.openings(day, start + timedelta(minutes=1), start + timedelta(hours=15))
    slug = max((r.room.slug for r in day.rooms), key=lambda s: sum(k == s for k in everything))
    room = next(r for r in day.rooms if r.room.slug == slug)
    expected = {
        push._clock(free.start)
        for before, free in zip(room.segments, room.segments[1:], strict=False)
        if before.occupied_by
        and free.status == "scheduled_free"
        and (free.end - free.start) >= timedelta(minutes=45)
    }
    assert expected
    subscribe(client(demo_engine, f"{WED}T07:00"), [slug])
    for n in range(30):
        late = timedelta(minutes=15 * (n % 2))
        moment = start + timedelta(minutes=30 * n) + late
        run(client(demo_engine, f"{moment:%Y-%m-%dT%H:%M}"))
    announced = [b["title"].split(" from ")[1] for _, b, _ in sent]
    assert sorted(announced) == sorted(expected)


def test_several_rooms_make_one_message(demo_engine, sent):
    api = client(demo_engine)
    rooms = list(opening(api, demo_engine))[:6]
    assert len(rooms) == 6
    subscribe(api, rooms)
    run(api)
    assert len(sent) == 1
    assert sent[0][1]["title"] == "6 favorite rooms are free soon"
    assert "and 2 more" in sent[0][1]["body"]
    assert sent[0][1]["url"] == "/favorites"


def test_each_person_chooses_the_shortest_free_time(demo_engine, sent):
    api = client(demo_engine)
    lengths = {
        slug: (free.end - free.start) // timedelta(minutes=1)
        for slug, (_, free) in opening(api, demo_engine, least=15).items()
    }
    slug = min(lengths, key=lengths.get)
    assert subscribe(api, [slug], min_minutes=lengths[slug] + 1).status_code == 204
    assert run(api).json()["sent"] == 0
    subscribe(api, [slug], "https://web.push.apple.com/two", min_minutes=15)
    assert run(api).json()["sent"] == 1
    # A page opened before this choice existed sends none, and gets the usual 45.
    subscribe(api, [slug])
    with Session(demo_engine) as session:
        assert session.get(PushSubscription, push._key(ENDPOINT)).min_minutes == 45
    for bad in (0, 14, 481, "long"):
        assert subscribe(api, [slug], min_minutes=bad).status_code == 422


def test_stopping_deletes_everything_kept(demo_engine, sent):
    api = client(demo_engine)
    rooms = list(opening(api, demo_engine))[:1]
    subscribe(api, rooms)
    subscribe(api, rooms, "https://fcm.googleapis.com/fcm/send/gone")
    subscribe(api, rooms, "https://fcm.googleapis.com/fcm/send/bad")
    reply = api.request("DELETE", "/api/v1/push-subscription", json={"endpoint": ENDPOINT})
    assert reply.status_code == 204
    # A browser that is gone is forgotten. A failing service is tried again another time.
    assert run(api).json() == {"sent": 0, "gone": 1, "failed": 1}
    with Session(demo_engine) as session:
        assert session.scalar(select(func.count()).select_from(PushSubscription)) == 1
    later = client(demo_engine, "2027-07-01T10:20")
    run(later)
    with Session(demo_engine) as session:
        assert session.scalar(select(func.count()).select_from(PushSubscription)) == 0


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://web.push.apple.com/x",
        "https://169.254.169.254/latest/meta-data",
        "https://localhost/x",
        "https://evil.example/web.push.apple.com",
        "https://web.push.apple.com.evil.example/x",
        "https://evilpush.apple.com/x",
        "https://web.push.apple.com:8443/x",
        "https://web.push.apple.com@evil.example/x",
        "https://user@web.push.apple.com/x",
        "https://[::1]/x",
        "file:///etc/passwd",
    ],
)
def test_only_real_push_services_are_ever_contacted(demo_engine, endpoint):
    assert error(subscribe(client(demo_engine), [], endpoint)) == (422, "invalid_request")


def test_bad_keys_and_long_lists_are_refused(demo_engine):
    api = client(demo_engine)
    for keys in ({**KEYS, "p256dh": "AAAA"}, {**KEYS, "auth": "AAAA"}, {**KEYS, "auth": "é"}):
        assert subscribe(api, [], keys=keys).status_code == 422
    assert subscribe(api, ["ESJ-0202"] * 31).status_code == 422


def test_sign_ups_are_limited_per_network(demo_engine, monkeypatch):
    monkeypatch.setattr(push, "PER_NETWORK", 2)
    api = client(demo_engine)
    codes = [subscribe(api, [], f"{ENDPOINT}{n}").status_code for n in (1, 2, 3, 1)]
    assert codes == [204, 204, 429, 204]


def test_only_the_scheduler_can_start_a_run(demo_engine, sent):
    api = client(demo_engine)
    for value in ("", "wrong", SECRET + "x"):
        assert run(api, value).status_code == 404
    assert api.post("/api/v1/push-run").status_code == 404
    # Without a long enough secret everything stays off.
    for weak in ("", "short"):
        off = client(demo_engine, secret=weak)
        assert run(off, weak).status_code == 404
        assert off.get("/api/v1/push").json() == {"public_key": None}
        assert error(subscribe(off, [])) == (503, "notifications_off")
    assert sent == []


def test_the_signing_key_is_stable_and_not_the_secret():
    assert push.public_key(SECRET) == push.public_key(SECRET)
    assert push.public_key(SECRET) != push.public_key(SECRET + "2")
    assert len(base64.urlsafe_b64decode(push.public_key(SECRET) + "=")) == 65


@pytest.mark.parametrize("with_store", [False, True])
def test_turning_off_has_an_hourly_limit(demo_engine, monkeypatch, with_store):
    monkeypatch.setattr(push, "PER_NETWORK", 2)
    upstash = Upstash()
    api = client(demo_engine)
    app.dependency_overrides[get_store] = lambda: upstash.store() if with_store else None

    def stop() -> int:
        return api.request(
            "DELETE", "/api/v1/push-subscription", json={"endpoint": ENDPOINT}
        ).status_code

    assert [stop() for _ in range(3)] == [204, 204, 429]
    if with_store:
        # Refused without waking the database. If the store fails, the database counts.
        with Session(demo_engine) as session:
            assert session.scalar(select(CheckInLimit)) is None
        upstash.down = True
        assert stop() == 204
