"""Pure conversion of a provider snapshot into rows ready to store."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, time

from app.ingestion import normalize as nz
from app.providers.base import Snapshot, SourceBuilding

MAX_SAMPLES = 20


@dataclass(frozen=True)
class MeetingRow:
    section: str
    building: str
    room: str
    weekday: int
    starts_at: time
    ends_at: time
    starts_on: date
    ends_on: date
    kind: str


@dataclass
class Transformed:
    buildings: dict[str, dict] = field(default_factory=dict)
    rooms: dict[tuple[str, str], dict] = field(default_factory=dict)
    sections: dict[str, dict] = field(default_factory=dict)
    meetings: dict[tuple, MeetingRow] = field(default_factory=dict)
    counts: Counter = field(default_factory=Counter)
    samples: list[str] = field(default_factory=list)

    def quarantine(self, reason: str, section: str, detail: object) -> None:
        self.counts[reason] += 1
        if len(self.samples) < MAX_SAMPLES:
            self.samples.append(f"{reason}: {section} {detail}")


def _building_row(
    code: str,
    by_code: dict[str, SourceBuilding],
    by_id: dict[str, SourceBuilding],
    aliases: dict[str, dict],
    holds: dict[str, str],
    source: str,
) -> dict:
    alias = aliases.get(code)
    match = by_id.get(alias["map_id"]) if alias else by_code.get(code)
    name = alias["name"] if alias else (match.name if match else None)
    hold = holds.get(code)
    if hold is None and match and "(Residence Hall)" in match.name:
        hold = "residence_hall"
    if hold is None and match is None:
        hold = "unverified_location"
    return {
        "code": code,
        "name": name,
        "latitude": match.latitude if match else None,
        "longitude": match.longitude if match else None,
        "source": source,
        "source_identifier": match.map_id if match else None,
        "hold_reason": hold,
    }


def transform(
    snapshot: Snapshot,
    term_dates: tuple[date, date],
    aliases: dict[str, dict],
    holds: dict[str, str],
) -> Transformed:
    out = Transformed()
    by_id = {b.map_id: b for b in snapshot.buildings}
    by_code = {b.code: b for b in snapshot.buildings if b.code}
    section_dates = snapshot.section_dates or {}
    incomplete: set[tuple[str, str]] = set()

    for section in snapshot.sections:
        special = section_dates.get(section.code)
        starts_on, ends_on = (special.starts_on, special.ends_on) if special else term_dates
        if special:
            out.counts["sections_with_own_dates"] += 1
        for m in section.meetings:
            building = nz.normalize_building(m.building)
            days, start, end = (
                nz.parse_days(m.days),
                nz.parse_time(m.start_time),
                nz.parse_time(m.end_time),
            )
            timed = bool(days) and start is not None and end is not None
            if building is None:
                if m.building.strip().upper() == "TBA" and timed:
                    out.counts["meetings_room_tba"] += 1
                else:
                    out.counts["meetings_without_room"] += 1
                continue

            number = nz.normalize_room(m.room)
            if number is None:
                out.quarantine("invalid_room", section.code, (m.building, m.room))
                continue
            if building not in out.buildings:
                out.buildings[building] = _building_row(
                    building, by_code, by_id, aliases, holds, snapshot.provider
                )
            key = (building, number)
            out.rooms.setdefault(
                key,
                {
                    "slug": nz.room_slug(building, number),
                    "building": building,
                    "number": number,
                    "display_number": m.room.strip(),
                },
            )
            if not timed or start >= end:
                # The room is used at a time we cannot place, so its gaps mean nothing.
                incomplete.add(key)
                out.quarantine("invalid_time", section.code, (m.days, m.start_time, m.end_time))
                continue

            out.sections[section.code] = {
                "section_code": section.code,
                "course_code": section.course,
                "title": section.title,
                "source": snapshot.provider,
            }
            for weekday in days:
                row = MeetingRow(
                    section=section.code,
                    building=building,
                    room=number,
                    weekday=weekday,
                    starts_at=start,
                    ends_at=end,
                    starts_on=starts_on,
                    ends_on=ends_on,
                    kind=nz.normalize_kind(m.kind),
                )
                unique = (section.code, building, number, weekday, start, end)
                if unique in out.meetings:
                    out.counts["duplicate_meetings"] += 1
                out.meetings[unique] = row

    slots: dict[tuple[str, str], set] = {key: set() for key in out.rooms}
    kinds: dict[tuple[str, str], set[str]] = {key: set() for key in out.rooms}
    for row in out.meetings.values():
        key = (row.building, row.room)
        slots[key].add((row.weekday, row.starts_at, row.ends_at))
        kinds[key].add(row.kind)
    for key, room in out.rooms.items():
        room["weekly_slots"] = len(slots[key])
        room["hold_reason"] = (
            out.buildings[key[0]]["hold_reason"]
            or ("incomplete_schedule" if key in incomplete else None)
            or ("lab_only" if kinds[key] == {"lab"} else None)
        )
        out.counts[f"rooms_{room['hold_reason'] or 'listed'}"] += 1
    return out
