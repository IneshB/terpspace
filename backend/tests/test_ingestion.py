from dataclasses import replace
from datetime import UTC, date, datetime, time

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ingestion.crosscheck import crosscheck
from app.ingestion.pipeline import IngestionError, run_ingestion
from app.ingestion.transform import transform
from app.models import Building, BuildingHours, IngestionRun, Meeting, Room, Section
from app.providers.base import (
    ProviderError,
    SectionDates,
    Snapshot,
    SourceBuilding,
    SourceMeeting,
    SourceSection,
)

TERM = "202701"
TERM_DATES = (date(2027, 1, 27), date(2027, 5, 11))
SKN = SourceBuilding("044", "SKN", "Skinner Building", 38.98, -76.94)
DORM = SourceBuilding("259", "LPA", "LaPlata Hall (Residence Hall)", 38.99, -76.94)


def m(building="SKN", room="0104", days="MWF", start="10:00am", end="10:50am", kind=""):
    return SourceMeeting(days, start, end, building, room, kind)


def s(code: str, *meetings: SourceMeeting) -> SourceSection:
    return SourceSection(code, code.split("-")[0], meetings, "A course")


def snap(*sections: SourceSection, **changes) -> Snapshot:
    base = Snapshot(
        "test", TERM, datetime(2026, 12, 24, tzinfo=UTC), list(sections), [SKN, DORM], len(sections)
    )
    return replace(base, **changes)


class Provider:
    name = "test"

    def __init__(self, result: Snapshot | Exception) -> None:
        self.result = result

    def fetch(self, term_id: str) -> Snapshot:
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def ingest(engine, *sections, allow_shrink=False, **changes):
    return run_ingestion(
        engine, Provider(snap(*sections, **changes)), TERM, allow_shrink=allow_shrink
    )


def active(engine) -> list[tuple]:
    with Session(engine) as session:
        return sorted(
            session.execute(
                select(Section.section_code, Room.slug, Meeting.weekday)
                .join(Section, Meeting.section_id == Section.id)
                .join(Room, Meeting.room_id == Room.id)
                .where(Meeting.is_active)
            ).all()
        )


def holds(engine) -> dict[str, str | None]:
    with Session(engine) as session:
        return dict(session.execute(select(Room.slug, Room.hold_reason)).all())


def rows(engine, model) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(model))


# --- transform


def test_multiple_patterns_and_placeholders():
    result = transform(
        snap(
            s(
                "AAAS100-0101",
                m(days="MW"),
                m(days="F", room="1112", kind="Discussion"),
                m(building="", room="ONLINE"),
                m(building="TBA", room=""),
            )
        ),
        TERM_DATES,
        {},
        {},
    )
    assert {(r.room, r.weekday, r.kind) for r in result.meetings.values()} == {
        ("0104", 0, "class"),
        ("0104", 2, "class"),
        ("1112", 4, "discussion"),
    }
    assert result.counts["meetings_without_room"] == 1
    assert result.counts["meetings_room_tba"] == 1


def test_section_dates_override_the_term():
    dates = {"BCHM661-0101": SectionDates(date(2027, 1, 27), date(2027, 3, 12))}
    result = transform(
        snap(s("BCHM661-0101", m()), s("AAAS100-0101", m()), section_dates=dates),
        TERM_DATES,
        {},
        {},
    )
    ends = {r.section: r.ends_on for r in result.meetings.values()}
    assert ends == {"BCHM661-0101": date(2027, 3, 12), "AAAS100-0101": date(2027, 5, 11)}


# --- storing


def test_repeat_ingestion_changes_nothing(engine):
    sections = (s("AAAS100-0101", m()), s("AAAS100-0102", m(), m(days="Tu", room="1112")))
    ingest(engine, *sections)
    before = active(engine), [rows(engine, t) for t in (Building, Room, Section, Meeting)]
    hours = rows(engine, BuildingHours)
    second = ingest(engine, *sections)
    assert (active(engine), [rows(engine, t) for t in (Building, Room, Section, Meeting)]) == before
    assert rows(engine, BuildingHours) == hours
    assert second.stats["meetings_deactivated"] == 0


def test_duplicate_meetings_in_one_section_are_stored_once(engine):
    run = ingest(engine, s("AAAS100-0101", m(days="M"), m(days="M")))
    assert len(active(engine)) == 1
    assert run.stats["duplicate_meetings"] == 1


def test_room_change_moves_the_class(engine):
    ingest(engine, s("AAAS100-0101", m(days="M")))
    run = ingest(engine, s("AAAS100-0101", m(days="M", room="1112")))
    assert active(engine) == [("AAAS100-0101", "SKN-1112", 0)]
    assert run.stats["meetings_deactivated"] == 1
    assert holds(engine) == {"SKN-0104": "not_in_schedule", "SKN-1112": None}


def test_returning_meeting_is_reactivated(engine):
    first, other = s("AAAS100-0101", m(days="M")), s("AAAS100-0102", m(days="Tu"))
    ingest(engine, first, other)
    ingest(engine, other, allow_shrink=True)
    ingest(engine, first, other)
    assert len(active(engine)) == rows(engine, Meeting) == 2


def test_rooms_are_held_back_with_a_reason(engine):
    ingest(
        engine,
        s("A-1", m(room="0001")),
        s("A-2", m(room="0002", kind="Lab")),
        s("A-3", m(room="0003"), m(room="0003", kind="Lab", days="Tu")),
        s("A-4", m(building="LPA")),
        s("A-5", m(building="ZZZ")),
        s("A-6", m(building="DC")),
        *(s(f"B-{n}", m(room=f"1{n:03}")) for n in range(10)),
        s("A-7", m(room="0007"), m(room="0007", days="TBA", start="", end="")),
    )
    result = holds(engine)
    assert {k: v for k, v in result.items() if not k.startswith("SKN-1")} == {
        "SKN-0001": None,
        "SKN-0002": "lab_only",
        "SKN-0003": None,
        "LPA-0104": "residence_hall",
        "ZZZ-0104": "unverified_location",
        "DC-0104": "off_campus",
        "SKN-0007": "incomplete_schedule",
    }


def test_registrar_outage_keeps_known_dates(engine):
    section = s("BCHM661-0101", m(days="M"))
    dates = {"BCHM661-0101": SectionDates(date(2027, 1, 27), date(2027, 3, 12))}
    ingest(engine, section, section_dates=dates)
    ingest(engine, section, section_dates=None)
    with Session(engine) as session:
        assert session.scalar(select(Meeting.ends_on)) == date(2027, 3, 12)
    ingest(engine, section, section_dates={})
    with Session(engine) as session:
        assert session.scalar(select(Meeting.ends_on)) == date(2027, 5, 11)


# --- refusing bad refreshes

GOOD = tuple(s(f"AAAS100-{n:04}", m(days="M", room=f"{n:04}")) for n in range(1, 11))
BAD_TIMES = tuple(s(f"AAAS100-{n:04}", m(days="M", start="later")) for n in range(1, 11))


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        (snap(expected_sections=0), "no sections"),
        (snap(*GOOD[:5], expected_sections=10), "partial response"),
        (snap(*GOOD[:5], *GOOD[:5]), "partial response"),
        (snap(*GOOD[:7]), "allow-shrink"),
        (snap(*GOOD[:9], *BAD_TIMES[9:]), "could not be read"),
        (snap(s("X-1", m(building="", room="ONLINE"))), "no meeting"),
        (ProviderError("upstream down"), "upstream down"),
    ],
)
def test_bad_refresh_keeps_existing_data(engine, bad, message):
    ingest(engine, *GOOD)
    before = active(engine), holds(engine)
    with pytest.raises((IngestionError, ProviderError), match=message):
        run_ingestion(engine, Provider(bad), TERM)
    assert (active(engine), holds(engine)) == before
    with Session(engine) as session:
        last = session.scalars(select(IngestionRun).order_by(IngestionRun.id.desc())).first()
        assert last.status == "failed"
        assert message in last.error


def test_failure_while_writing_rolls_back(engine, monkeypatch):
    ingest(engine, *GOOD)
    before = active(engine), holds(engine)

    def explode(*_args):
        raise RuntimeError("secret connection detail")

    monkeypatch.setattr("app.ingestion.pipeline.transform", transform)
    monkeypatch.setattr("app.ingestion.pipeline._store_hours", explode)
    with pytest.raises(RuntimeError):
        ingest(engine, *GOOD[:9])
    assert (active(engine), holds(engine)) == before
    with Session(engine) as session:
        last = session.scalars(select(IngestionRun).order_by(IngestionRun.id.desc())).first()
        assert last.error == "RuntimeError"


def test_demo_data_never_replaces_live_data(engine):
    ingest(engine, *GOOD)
    with pytest.raises(IngestionError, match="live data"):
        ingest(engine, *GOOD, is_demo=True)


def test_live_data_replaces_demo_data(engine):
    ingest(engine, *GOOD, is_demo=True)
    ingest(engine, GOOD[0])
    assert len(active(engine)) == 1


def test_crosscheck_reports_differences(engine):
    ingest(engine, s("A-1", m(days="M")), s("A-2", m(days="Tu")), s("A-3", m(days="W")))
    other = {"A-1": {m(days="M")}, "A-2": {m(days="Tu", room="9999")}, "A-4": {m()}}
    with Session(engine) as session:
        report = crosscheck(session, TERM, other)
    assert report["sections_matching"] == 1
    assert report["sections_different"] == ["A-2"]
    assert report["only_in_database"] == ["A-3"]
    assert report["only_in_other_source"] == ["A-4"]


def test_meeting_times_are_wall_clock(engine):
    ingest(engine, s("A-1", m(days="M", start="12:30pm", end="1:45pm")))
    with Session(engine) as session:
        row = session.scalar(select(Meeting))
        assert (row.starts_at, row.ends_at) == (time(12, 30), time(13, 45))
