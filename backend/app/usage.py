"""Daily totals of how the site is used, and nothing about who used it.

Each search adds one to a few separate counters, so a stored row can't link a time, a building and
a person. Typed text and visitor IDs are never sent here. Read them with the usage_report view.
"""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.availability.service import room_query
from app.models import Building, UsageCount
from app.presence import Limiter, TooManyCheckInsError
from app.timeutils import CAMPUS_TZ

# High, because campus Wi-Fi puts many students behind one address.
PER_NETWORK = 3000


def _size(results: int) -> str:
    for least, label in ((50, "50 or more"), (10, "10 to 49"), (1, "1 to 9")):
        if results >= least:
            return label
    return "none"


def record(
    session: Session,
    limiter: Limiter,
    now: datetime,
    *,
    later: bool | None,
    results: int,
    building: str | None,
    favorite: str | None,
) -> None:
    """Count one search, building choice or new favourite. Unknown names are ignored."""
    counts = []
    if later is not None:
        counts = [
            ("search hour", f"{now.astimezone(CAMPUS_TZ):%H}:00"),
            ("search type", "another time" if later else "now"),
            ("search results", _size(results)),
        ]
    if building and session.scalar(select(Building.id).where(Building.code == building)):
        counts.append(("building", building))
    if favorite and favorite in {room.slug for room, _ in session.execute(room_query())}:
        counts.append(("favorite added", favorite))
    if not counts:
        return
    try:
        limiter.count(session, now, (PER_NETWORK, "usage"))
    except TooManyCheckInsError:
        return
    day = now.astimezone(CAMPUS_TZ).date()
    # Always in this order, so two requests can't wait on each other.
    for measure, label in counts:
        session.execute(
            insert(UsageCount)
            .values(day=day, measure=measure, label=label, count=1)
            .on_conflict_do_update(
                index_elements=[UsageCount.day, UsageCount.measure, UsageCount.label],
                set_={"count": UsageCount.count + 1},
            )
        )
    session.commit()
