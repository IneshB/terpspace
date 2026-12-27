"""Fetch, check and store one term's schedule.

Everything is fetched and validated before the first write, and all writes share
one transaction, so a failed refresh leaves the previous schedule untouched.
"""

import logging
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Engine, delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import reference
from app.closures import ClosureError
from app.ingestion.transform import Transformed, transform
from app.models import (
    Building,
    BuildingHours,
    CalendarException,
    IngestionRun,
    Meeting,
    Room,
    Section,
    Term,
)
from app.providers.base import ProviderError, ScheduleProvider, Snapshot

log = logging.getLogger(__name__)
CHUNK = 1000
MIN_RETAINED = 0.8
MAX_INVALID = 0.05
ADVISORY_LOCK = 7_202_701


class IngestionError(RuntimeError):
    """The refresh was rejected. Existing data is unchanged."""


def safe_message(exc: Exception) -> str:
    """Our own errors in full; others by type, since drivers may include connection details."""
    name = type(exc).__name__
    if isinstance(exc, IngestionError | ProviderError | LookupError | ClosureError):
        return f"{name}: {exc}"[:2000]
    return name


def _chunks(rows: Sequence[dict]) -> Iterable[Sequence[dict]]:
    for i in range(0, len(rows), CHUNK):
        yield rows[i : i + CHUNK]


def _upsert(
    session: Session,
    model: Any,
    rows: Sequence[dict],
    keys: list[str],
    keep: set[str] = frozenset(),
) -> None:
    """Insert or update on the natural key. Columns in keep are only set on insert."""
    for chunk in _chunks(rows):
        stmt = insert(model).values(list(chunk))
        changes = {c: stmt.excluded[c] for c in chunk[0] if c not in keys and c not in keep}
        session.execute(
            stmt.on_conflict_do_update(
                index_elements=keys, set_={**changes, "updated_at": func.now()}
            )
        )


def check_snapshot(snapshot: Snapshot) -> None:
    if snapshot.expected_sections <= 0 or not snapshot.sections:
        raise IngestionError("the provider returned no sections")
    codes = {s.code for s in snapshot.sections}
    if len(codes) != snapshot.expected_sections:
        raise IngestionError(
            f"partial response: {len(codes)} distinct sections of {snapshot.expected_sections}"
        )


def check_result(result: Transformed, previous_meetings: int | None, allow_shrink: bool) -> None:
    placed = len(result.meetings)
    invalid = result.counts["invalid_time"] + result.counts["invalid_room"]
    if placed == 0:
        raise IngestionError("no meeting could be placed in a room")
    if invalid / (placed + invalid) > MAX_INVALID:
        raise IngestionError(f"{invalid} meetings could not be read; the format may have changed")
    if previous_meetings and placed < previous_meetings * MIN_RETAINED and not allow_shrink:
        raise IngestionError(
            f"only {placed} meetings against {previous_meetings} last time; "
            "rerun with --allow-shrink if this is expected"
        )


def last_run(session: Session, term_id: str, is_demo: bool) -> IngestionRun | None:
    return session.scalar(
        select(IngestionRun)
        .where(
            IngestionRun.term_id == term_id,
            IngestionRun.status == "succeeded",
            IngestionRun.is_demo == is_demo,
        )
        .order_by(IngestionRun.finished_at.desc())
        .limit(1)
    )


def _store_reference(session: Session, term_id: str) -> None:
    entry = reference.calendar(term_id)
    starts_on, ends_on = reference.term_dates(term_id)
    _upsert(
        session,
        Term,
        [
            {
                "id": term_id,
                "name": entry["name"],
                "starts_on": starts_on,
                "ends_on": ends_on,
                "source_url": entry["source_url"],
            }
        ],
        ["id"],
    )
    session.execute(delete(CalendarException).where(CalendarException.term_id == term_id))
    session.execute(
        insert(CalendarException),
        [
            {
                "term_id": term_id,
                "kind": e["kind"],
                "name": e["name"],
                "starts_on": datetime.fromisoformat(e["starts_on"]).date(),
                "ends_on": datetime.fromisoformat(e["ends_on"]).date(),
                "source_url": e.get("source_url", entry["source_url"]),
            }
            for e in entry["exceptions"]
        ],
    )


def _store_hours(session: Session, building_ids: dict[str, int]) -> None:
    session.execute(delete(BuildingHours))
    session.execute(
        insert(BuildingHours),
        [
            {
                "building_id": building_ids.get(row["building"]),
                **{k: row[k] for k in ("weekday", "opens", "closes", "confidence", "source_url")},
            }
            for row in reference.hours_rows()
            # A building absent from the schedule must not turn into the campus default.
            if row["building"] is None or row["building"] in building_ids
        ],
    )


def _store(session: Session, term_id: str, result: Transformed, dates_known: bool) -> int:
    """Write everything and return how many meetings were deactivated."""
    _store_reference(session, term_id)
    _upsert(session, Building, list(result.buildings.values()), ["code"])
    building_ids = dict(session.execute(select(Building.code, Building.id)).all())
    _store_hours(session, building_ids)

    # Rooms missing from this schedule stop being listed, but keep their history.
    session.execute(update(Room).values(hold_reason="not_in_schedule", weekly_slots=0))
    _upsert(
        session,
        Room,
        [
            {
                "building_id": building_ids[r["building"]],
                **{k: v for k, v in r.items() if k != "building"},
            }
            for r in result.rooms.values()
        ],
        ["slug"],
    )
    room_ids = dict(session.execute(select(Room.slug, Room.id)).all())

    session.execute(update(Section).where(Section.term_id == term_id).values(is_active=False))
    _upsert(
        session,
        Section,
        [{"term_id": term_id, "is_active": True, **s} for s in result.sections.values()],
        ["term_id", "section_code"],
    )
    section_ids = dict(
        session.execute(
            select(Section.section_code, Section.id).where(Section.term_id == term_id)
        ).all()
    )

    active = select(func.count()).where(Meeting.term_id == term_id, Meeting.is_active)
    before = set(
        session.scalars(select(Meeting.id).where(Meeting.term_id == term_id, Meeting.is_active))
    )
    session.execute(update(Meeting).where(Meeting.term_id == term_id).values(is_active=False))
    _upsert(
        session,
        Meeting,
        [
            {
                "term_id": term_id,
                "section_id": section_ids[m.section],
                "room_id": room_ids[f"{m.building}-{m.room}"],
                "weekday": m.weekday,
                "starts_at": m.starts_at,
                "ends_at": m.ends_at,
                "starts_on": m.starts_on,
                "ends_on": m.ends_on,
                "kind": m.kind,
                "is_active": True,
            }
            for m in result.meetings.values()
        ],
        ["section_id", "room_id", "weekday", "starts_at", "ends_at"],
        # Without the registrar page, keep dates learned on an earlier run.
        keep=frozenset() if dates_known else frozenset({"starts_on", "ends_on"}),
    )
    stored = session.scalar(active)
    if stored != len(result.meetings):
        raise IngestionError(f"stored {stored} meetings, expected {len(result.meetings)}")
    after = set(
        session.scalars(select(Meeting.id).where(Meeting.term_id == term_id, Meeting.is_active))
    )
    return len(before - after)


def run_ingestion(
    engine: Engine,
    provider: ScheduleProvider,
    term_id: str,
    *,
    allow_shrink: bool = False,
    replace_live: bool = False,
) -> IngestionRun:
    with Session(engine, expire_on_commit=False) as session:
        run = IngestionRun(
            term_id=term_id,
            provider=provider.name,
            status="running",
            started_at=datetime.now(UTC),
            stats={},
        )
        session.add(run)
        session.commit()
        try:
            snapshot = provider.fetch(term_id)
            run.is_demo = snapshot.is_demo
            check_snapshot(snapshot)
            result = transform(
                snapshot,
                reference.term_dates(term_id),
                reference.building_aliases(),
                reference.building_holds(),
            )
            # One writer at a time; the lock ends with the transaction.
            session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": ADVISORY_LOCK})
            live = last_run(session, term_id, is_demo=False)
            if snapshot.is_demo and live and not replace_live:
                raise IngestionError("this database holds live data; refusing to load demo data")
            previous = None if snapshot.is_demo or not live else live.stats["meetings"]
            check_result(result, previous, allow_shrink)
            deactivated = _store(session, term_id, result, snapshot.section_dates is not None)
            run.stats = {
                "sections_fetched": len(snapshot.sections),
                "sections_with_rooms": len(result.sections),
                "meetings": len(result.meetings),
                "meetings_deactivated": deactivated,
                "buildings": len(result.buildings),
                "rooms": len(result.rooms),
                **dict(result.counts),
                "warnings": snapshot.warnings,
                "samples": result.samples,
            }
            run.status = "succeeded"
            run.data_as_of = snapshot.captured_at
            run.finished_at = datetime.now(UTC)
            session.commit()
        except Exception as exc:
            session.rollback()
            failed = session.get(IngestionRun, run.id)
            failed.status = "failed"
            failed.error = safe_message(exc)
            failed.finished_at = datetime.now(UTC)
            session.commit()
            log.error("ingestion failed run=%d error=%s", failed.id, failed.error)
            raise
        log.info("ingestion succeeded run=%d stats=%s", run.id, run.stats)
        return run
