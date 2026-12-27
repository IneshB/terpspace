"""Daily totals of how the site is used, and nothing about who used it.

Each search adds one to a few separate counters, so a stored row can't link a time, a building and
a person. Typed text and visitor IDs are never sent here. Read them with the usage_report view.

With a shared store, counters collect there so that a search doesn't wake the database. Alert runs,
which use the database anyway, move them over.
"""

from collections import Counter
from datetime import date, datetime

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import UsageCount
from app.presence import Limiter, TooManyCheckInsError
from app.store import PREFIX, MemoryLimit, Store
from app.timeutils import CAMPUS_TZ

# High, because campus Wi-Fi puts many students behind one address.
PER_NETWORK = 3000
KEY = f"{PREFIX}usage"
MOVING = f"{KEY}:moving"
SEARCH = ("search hour", "search type", "search results")


def _size(results: int) -> str:
    for least, label in ((50, "50 or more"), (10, "10 to 49"), (1, "1 to 9")):
        if results >= least:
            return label
    return "none"


def record(
    session: Session,
    store: Store | None,
    limiter: Limiter,
    now: datetime,
    *,
    later: bool | None,
    results: int,
    building: str | None,
    favorite: str | None,
) -> None:
    """Count one search, building choice or new favourite. The names must already be checked."""
    now = now.astimezone(CAMPUS_TZ)
    search = (f"{now:%H}:00", "another time" if later else "now", _size(results))
    counts = list(zip(SEARCH, search, strict=True)) if later is not None else []
    if building:
        counts.append(("building", building))
    if favorite:
        counts.append(("favorite added", favorite))
    if not counts:
        return
    if store:
        if _memory_limit.allows(limiter.keys(now, ("usage",))[0], PER_NETWORK):
            _collect(store, now.date(), search if later is not None else None, building, favorite)
        return
    try:
        limiter.count(session, now, (PER_NETWORK, "usage"))
    except TooManyCheckInsError:
        return
    _add(session, Counter({(now.date(), *c): 1 for c in counts}))
    session.commit()


def _add(session: Session, counts: Counter) -> None:
    # Always in the same order, so two requests can't wait on each other.
    for (day, measure, label), count in sorted(counts.items()):
        session.execute(
            insert(UsageCount)
            .values(day=day, measure=measure, label=label, count=count)
            .on_conflict_do_update(
                index_elements=[UsageCount.day, UsageCount.measure, UsageCount.label],
                set_={"count": UsageCount.count + count},
            )
        )


# In memory, because it only has to stop one source filling the totals.
_memory_limit = MemoryLimit()


def _collect(
    store: Store,
    day: date,
    search: tuple[str, str, str] | None,
    building: str | None,
    favorite: str | None,
) -> None:
    # A search is one counter until it is moved. The building stays apart from it.
    fields = [
        "|".join((day.isoformat(), kind, *labels))
        for kind, labels in (
            ("search", search),
            ("building", (building,) if building else None),
            ("favorite added", (favorite,) if favorite else None),
        )
        if labels
    ]
    store.run_all(*(["HINCRBY", KEY, field, 1] for field in fields))


def move(session: Session, store: Store) -> int:
    """Add what the store collected to the database, then forget it there."""
    # Set aside first, so counters that arrive meanwhile wait for the next run. An earlier run
    # that failed halfway left its own aside, and that goes first.
    if not store.run("EXISTS", MOVING):
        if not store.run("EXISTS", KEY):
            return 0
        store.run("RENAME", KEY, MOVING)
    reply = store.run("HGETALL", MOVING)
    pairs = reply.items() if isinstance(reply, dict) else zip(reply[::2], reply[1::2], strict=True)
    counts: Counter = Counter()
    for field, count in pairs:
        day, kind, *labels = field.split("|")
        measures = SEARCH if kind == "search" else (kind,)
        for measure, label in zip(measures, labels, strict=True):
            counts[date.fromisoformat(day), measure, label] += int(count)
    _add(session, counts)
    session.commit()
    store.run("DEL", MOVING)
    return len(counts)
