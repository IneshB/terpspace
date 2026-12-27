"""Check-ins kept in the shared store instead of the database.

The rules are the same as in app.presence. All check-ins are in one hash: a visitor's hashed ID is
the field, so the store itself allows each visitor one room at a time. Reading is one command, and
its answer is shared by everyone who asks this process within SHARED_FOR.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Lock
from time import monotonic

from app import presence
from app.availability.service import RoomInfo
from app.presence import MAX_STAY, WINDOW, Limiter, Mine, TooManyCheckInsError
from app.store import PREFIX, MemoryLimit, Store, StoreError
from app.timeutils import CAMPUS_TZ

KEY = f"{PREFIX}check-ins"
SHARED_FOR = 15.0
# With nobody checking in, the whole hash deletes itself.
KEEP_SECONDS = int(MAX_STAY.total_seconds()) + 3600
# Requests per network and hour that go to the store every time: changes, and reads straight after
# one. High, for campus Wi-Fi. It keeps one source from using up the store's monthly commands.
DIRECT_PER_NETWORK = 2000
_direct = MemoryLimit()

# One step, so two requests can't both pass a limit or put one visitor in two rooms.
CHECK_IN = """
local now = tonumber(ARGV[2])
local rows = redis.call('HGETALL', KEYS[1])
local kept, old, here = {}, {}, false
for i = 1, #rows, 2 do
  local slug, ends = string.match(rows[i + 1], '^(.-)|(%d+)|')
  if ends == nil or tonumber(ends) <= now then
    old[#old + 1] = rows[i]
  elseif rows[i] == ARGV[1] then
    here = slug == ARGV[3]
  else
    kept[#kept + 1] = rows[i]
    kept[#kept + 1] = rows[i + 1]
  end
end
if not here then
  local used = redis.call('MGET', KEYS[2], KEYS[3])
  for i = 1, 2 do
    if tonumber(used[i] or '0') >= tonumber(ARGV[5 + i]) then return 'limited' end
  end
  for i = 2, 3 do
    if redis.call('INCR', KEYS[i]) == 1 then redis.call('EXPIRE', KEYS[i], ARGV[5]) end
  end
end
if #old > 0 then redis.call('HDEL', KEYS[1], unpack(old, 1, math.min(#old, 5000))) end
local value = ARGV[3] .. '|' .. ARGV[4] .. '|' .. ARGV[9]
redis.call('HSET', KEYS[1], ARGV[1], value)
redis.call('EXPIRE', KEYS[1], ARGV[8])
kept[#kept + 1] = ARGV[1]
kept[#kept + 1] = value
return kept
"""


@dataclass(frozen=True)
class CheckIns:
    """Everyone's room, the time each check-in ends and the room's name."""

    rows: dict[str, tuple[str, float, str]]
    # Includes every change made before this moment.
    read_at: datetime

    @classmethod
    def parse(cls, reply: list | dict, read_at: datetime) -> "CheckIns":
        flat = [x for p in reply.items() for x in p] if isinstance(reply, dict) else reply
        rows = {}
        for visitor, value in zip(flat[::2], flat[1::2], strict=True):
            slug, ends, name = value.split("|", 2)
            rows[visitor] = (slug, float(ends), name)
        return cls(rows, read_at)

    def counts(self, now: datetime) -> dict[str, int]:
        found: dict[str, int] = {}
        for slug, ends, _ in self.rows.values():
            if ends > now.timestamp():
                found[slug] = found.get(slug, 0) + 1
        return found

    def find(self, visitor: str, now: datetime) -> Mine | None:
        slug, ends, name = self.rows.get(presence._key(visitor), ("", 0.0, ""))
        if ends <= now.timestamp():
            return None
        return Mine(slug, name, datetime.fromtimestamp(ends, CAMPUS_TZ))


_shared: dict[str, tuple[float, CheckIns | None]] = {}
_lock = Lock()


def _share(store: Store, value: CheckIns | None) -> None:
    _shared[store.url] = (monotonic(), value)


def read(store: Store, limiter: Limiter, now: datetime, since: datetime | None = None) -> CheckIns:
    """Everyone's check-ins, at most SHARED_FOR old and never from before `since`.

    A browser that just checked in or left passes the time of that, because another process may
    still be sharing an answer from before it.
    """
    with _lock:
        held = _shared.get(store.url)
        outdated = since and held and held[1] and held[1].read_at < since
        if not held or monotonic() - held[0] >= SHARED_FOR or (outdated and _allowed(limiter, now)):
            asked = datetime.now(UTC)
            try:
                value = CheckIns.parse(store.run("HGETALL", KEY), asked)
            except (StoreError, ValueError, TypeError):
                # Remembered too, so a broken store isn't asked by every open page.
                value = None
            _share(store, value)
            held = _shared[store.url]
    if held[1] is None:
        raise StoreError("check-ins can't be read")
    return held[1]


def _allowed(limiter: Limiter, now: datetime) -> bool:
    return _direct.allows(limiter.keys(now, ("direct",))[0], DIRECT_PER_NETWORK)


def check_in(
    store: Store,
    visitor: str,
    info: RoomInfo,
    now: datetime,
    free_until: datetime,
    limiter: Limiter,
) -> CheckIns:
    """Put the visitor in a room, moving them out of any other. Ends before the next class."""
    if not _allowed(limiter, now):
        raise TooManyCheckInsError
    ends = min(now + MAX_STAY, free_until)
    network, room = limiter.keys(now, (), (info.id,))
    reply = store.run(
        "EVAL",
        CHECK_IN,
        3,
        KEY,
        f"{PREFIX}limit:{network}",
        f"{PREFIX}limit:{room}",
        presence._key(visitor),
        int(now.timestamp()),
        info.slug,
        int(ends.timestamp()),
        int(WINDOW.total_seconds()),
        presence.PER_NETWORK,
        presence.PER_NETWORK_AND_ROOM,
        KEEP_SECONDS,
        f"{info.building_code} {info.number}",
    )
    if reply == "limited":
        raise TooManyCheckInsError
    return _keep(store, reply)


def count(store: Store, limiter: Limiter, now: datetime, limit: int, *parts: str) -> None:
    """Use up one of this network's hourly limit for something, or raise."""
    key = f"{PREFIX}limit:{limiter.keys(now, parts)[0]}"
    used, _ = store.run_all(["INCR", key], ["EXPIRE", key, int(WINDOW.total_seconds())])
    if used > limit:
        raise TooManyCheckInsError


def leave(store: Store, visitor: str, now: datetime, limiter: Limiter) -> CheckIns:
    if not _allowed(limiter, now):
        raise TooManyCheckInsError
    _, rows = store.run_all(["HDEL", KEY, presence._key(visitor)], ["HGETALL", KEY])
    return _keep(store, rows)


def _keep(store: Store, reply: list | dict) -> CheckIns:
    value = CheckIns.parse(reply, datetime.now(UTC))
    with _lock:
        _share(store, value)
    return value


def clear() -> None:
    with _lock:
        _shared.clear()
    _direct.clear()
