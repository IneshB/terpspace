"""Compare stored meetings with a second source. Reports only, never writes."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingestion import normalize as nz
from app.models import Building, Meeting, Room, Section
from app.providers.base import SourceMeeting

type Slot = tuple[str, str, int, str, str]


def _slots(meetings: set[SourceMeeting]) -> set[Slot]:
    slots: set[Slot] = set()
    for m in meetings:
        building, room = nz.normalize_building(m.building), nz.normalize_room(m.room)
        days, start, end = (
            nz.parse_days(m.days),
            nz.parse_time(m.start_time),
            nz.parse_time(m.end_time),
        )
        if building and room and days and start and end:
            slots |= {(building, room, d, f"{start:%H:%M}", f"{end:%H:%M}") for d in days}
    return slots


def crosscheck(session: Session, term_id: str, other: dict[str, set[SourceMeeting]]) -> dict:
    stored: dict[str, set[Slot]] = {}
    rows = session.execute(
        select(
            Section.section_code,
            Building.code,
            Room.number,
            Meeting.weekday,
            Meeting.starts_at,
            Meeting.ends_at,
        )
        .join(Section, Meeting.section_id == Section.id)
        .join(Room, Meeting.room_id == Room.id)
        .join(Building, Room.building_id == Building.id)
        .where(Meeting.term_id == term_id, Meeting.is_active)
    )
    for code, building, room, weekday, start, end in rows:
        stored.setdefault(code, set()).add(
            (building, room, weekday, f"{start:%H:%M}", f"{end:%H:%M}")
        )
    theirs = {code: slots for code, m in other.items() if (slots := _slots(m))}
    shared = stored.keys() & theirs.keys()
    different = sorted(code for code in shared if stored[code] != theirs[code])
    return {
        "sections_compared": len(shared),
        "sections_matching": len(shared) - len(different),
        "sections_different": different[:50],
        "only_in_database": sorted(stored.keys() - theirs.keys())[:50],
        "only_in_other_source": sorted(theirs.keys() - stored.keys())[:50],
    }
