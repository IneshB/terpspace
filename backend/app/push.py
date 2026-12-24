"""Web push alerts for favourite rooms.

A scheduled run looks a little ahead and announces rooms before they become free, because the
free plan may start a run up to 15 minutes late. An alert names the time, so it stays true
whenever it arrives. Alerts come from the schedule only, never from check-ins.
"""

import base64
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from functools import lru_cache
from hashlib import sha256
from hmac import compare_digest, digest
from urllib.parse import urlsplit

import requests
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid02
from pywebpush import WebPushException, webpush
from sqlalchemy import delete, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.availability.engine import Segment, Status
from app.availability.service import Day
from app.models import PushSubscription
from app.presence import Limiter
from app.timeutils import CAMPUS_TZ, minutes_between

log = logging.getLogger(__name__)
MIN_SECRET_LENGTH = 24
# Runs are planned every 30 minutes and can start 15 late, so two can be 45 apart.
LOOK_AHEAD = timedelta(minutes=45)
# A free time that began longer ago than this isn't news.
GRACE = timedelta(minutes=10)
KEEP = timedelta(days=120)
PER_NETWORK = 60
WORKERS = 20
TIMEOUT_SECONDS = 5
# The server sends requests to these addresses, so only the browsers' own push services are allowed.
PUSH_HOSTS = re.compile(
    r"fcm\.googleapis\.com"
    r"|([a-z0-9-]+\.)*push\.services\.mozilla\.com"
    r"|([a-z0-9-]+\.)*notify\.windows\.com"
    r"|([a-z0-9-]+\.)*push\.apple\.com"
)


class InvalidSubscriptionError(ValueError):
    pass


def enabled(secret: str) -> bool:
    return len(secret) >= MIN_SECRET_LENGTH


def authorized(header: str, secret: str) -> bool:
    return enabled(secret) and compare_digest(header.encode(), f"Bearer {secret}".encode())


@lru_cache(maxsize=2)
def _signing_key(secret: str) -> ec.EllipticCurvePrivateKey:
    # 48 bytes reduced to the curve's range leave no meaningful bias.
    order = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
    seed = digest(secret.encode(), b"terpspace web push key v1", "sha384")
    return ec.derive_private_key(int.from_bytes(seed) % (order - 1) + 1, ec.SECP256R1())


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def public_key(secret: str) -> str | None:
    if not enabled(secret):
        return None
    point = _signing_key(secret).public_key()
    return _encode(point.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint))


def _check(endpoint: str, p256dh: str, auth: str) -> None:
    try:
        url = urlsplit(endpoint)
        ok = (
            url.scheme == "https"
            and url.netloc == url.hostname  # no port, user or password
            and PUSH_HOSTS.fullmatch(url.hostname or "")
            and len(_decode(auth)) == 16
        )
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), _decode(p256dh))
    except ValueError as exc:
        raise InvalidSubscriptionError from exc
    if not ok:
        raise InvalidSubscriptionError


def _key(endpoint: str) -> str:
    return sha256(endpoint.encode()).hexdigest()


def subscribe(
    session: Session,
    endpoint: str,
    p256dh: str,
    auth: str,
    rooms: list[str],
    min_minutes: int,
    now: datetime,
    limiter: Limiter,
) -> None:
    _check(endpoint, p256dh, auth)
    key = _key(endpoint)
    if session.get(PushSubscription, key) is None:
        limiter.count(session, now, (PER_NETWORK, "push"))
    values = {
        "endpoint": endpoint,
        "p256dh": p256dh,
        "auth": auth,
        "rooms": sorted({r.upper() for r in rooms}),
        "min_minutes": min_minutes,
        "expires_at": now + KEEP,
    }
    session.execute(
        insert(PushSubscription)
        .values(key=key, sent_through=now, **values)
        .on_conflict_do_update(index_elements=[PushSubscription.key], set_=values)
    )
    session.commit()


def unsubscribe(session: Session, endpoint: str) -> None:
    session.execute(delete(PushSubscription).where(PushSubscription.key == _key(endpoint)))
    session.commit()


def openings(day: Day, after: datetime, until: datetime) -> dict[str, tuple[str, Segment]]:
    """Rooms whose class or booking ends in (after, until], leaving them free."""
    found = {}
    for item in day.rooms:
        for before, free in zip(item.segments, item.segments[1:], strict=False):
            if (
                before.status is Status.SCHEDULED_OCCUPIED
                and free.status is Status.SCHEDULED_FREE
                and after < free.start <= until
            ):
                found[item.room.slug] = (f"{item.room.building_code} {item.room.number}", free)
    return found


def _clock(at: datetime) -> str:
    return f"{at.astimezone(CAMPUS_TZ):%I:%M %p}".lstrip("0")


def message(rooms: list[tuple[str, str, Segment]]) -> dict[str, str]:
    """One notification for all of a person's rooms in this run."""
    rooms = sorted(rooms, key=lambda r: (r[2].start, r[1]))
    if len(rooms) == 1:
        slug, name, free = rooms[0]
        return {
            "title": f"{name} is free from {_clock(free.start)}",
            "body": f"Scheduled free until {_clock(free.end)}. Based on the class schedule.",
            "url": f"/rooms/{slug}",
        }
    lines = [f"{name}: {_clock(f.start)} to {_clock(f.end)}" for _, name, f in rooms[:4]]
    if len(rooms) > 4:
        lines.append(f"and {len(rooms) - 4} more")
    return {
        "title": f"{len(rooms)} favorite rooms are free soon",
        "body": "\n".join([*lines, "Based on the class schedule."]),
        "url": "/favorites",
    }


def _send(target: PushSubscription, payload: dict[str, str], secret: str, public_url: str) -> str:
    signer = Vapid02()
    signer.private_key = _signing_key(secret)
    try:
        webpush(
            {"endpoint": target.endpoint, "keys": {"p256dh": target.p256dh, "auth": target.auth}},
            json.dumps(payload),
            vapid_private_key=signer,
            vapid_claims={"sub": public_url},
            ttl=1800,
            timeout=TIMEOUT_SECONDS,
        )
        return "sent"
    except WebPushException as exc:
        status = exc.response.status_code if exc.response is not None else 0
        if status in (404, 410):
            return "gone"
        log.warning("push refused status=%d", status)
    except requests.RequestException as exc:
        # Only the type: the message can hold the private endpoint.
        log.warning("push failed type=%s", type(exc).__name__)
    return "failed"


def run(session: Session, day: Day, now: datetime, secret: str, public_url: str) -> dict[str, int]:
    session.execute(delete(PushSubscription).where(PushSubscription.expires_at <= now))
    until = now + LOOK_AHEAD
    upcoming = openings(day, now - GRACE, until)
    due = []
    waiting = select(PushSubscription).where(PushSubscription.sent_through < until)
    for target in session.scalars(waiting):
        rooms = [
            (slug, *upcoming[slug])
            for slug in target.rooms
            if slug in upcoming
            and (free := upcoming[slug][1]).start > target.sent_through
            and minutes_between(free.start, free.end) >= target.min_minutes
        ]
        if rooms:
            due.append((target, message(rooms)))
    # Marked before sending, and only if nobody else has, so overlapping runs can't both send.
    claimed = set(
        session.scalars(
            update(PushSubscription)
            .where(
                tuple_(PushSubscription.key, PushSubscription.sent_through).in_(
                    [(t.key, t.sent_through) for t, _ in due]
                )
            )
            .values(sent_through=until)
            .returning(PushSubscription.key)
            .execution_options(synchronize_session=False)
        )
    )
    for target, _ in due:
        session.expunge(target)
    session.commit()
    due = [(t, m) for t, m in due if t.key in claimed]
    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(lambda x: _send(x[0], x[1], secret, public_url), due))
    gone = [t.key for (t, _), r in zip(due, results, strict=True) if r == "gone"]
    if gone:
        session.execute(delete(PushSubscription).where(PushSubscription.key.in_(gone)))
        session.commit()
    counts = {name: results.count(name) for name in ("sent", "gone", "failed")}
    log.info("push run %s", counts)
    return counts
