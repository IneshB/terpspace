"""Rebuild app/data/demo_schedule.json from live sources.

Keeps every meeting in a few buildings, so those rooms have complete schedules.
Meetings elsewhere are dropped: a partly known room would look free when it isn't.
Instructor names and seat counts are never read.

Usage: uv run python -m scripts.build_demo_fixture
"""

import json

from app.providers.fixture import DEMO_PATH
from app.providers.umdio import UmdioProvider
from app.reference import building_aliases

BUILDINGS = {"ESJ", "TYD", "IRB", "CCC", "SQH", "SKN"}
TERM = "202701"


def main() -> None:
    snapshot = UmdioProvider().fetch(TERM)
    if snapshot.section_dates is None:
        raise SystemExit("section dates unavailable; not writing an incomplete fixture")
    sections = []
    for section in snapshot.sections:
        kept = [m for m in section.meetings if m.building in BUILDINGS]
        if kept:
            sections.append(
                {
                    "code": section.code,
                    "course": section.course,
                    "title": section.title,
                    "meetings": [
                        [m.days, m.start_time, m.end_time, m.building, m.room, m.kind] for m in kept
                    ],
                }
            )
    codes = {s["code"] for s in sections}
    aliases = building_aliases()
    map_ids = {aliases[c]["map_id"] for c in BUILDINGS if c in aliases}
    data = {
        "note": "Excerpt of public umd.io and UMD registrar data, for demo mode and tests.",
        "term_id": TERM,
        "captured_at": snapshot.captured_at.isoformat(timespec="seconds"),
        "buildings": [
            vars(b) for b in snapshot.buildings if b.code in BUILDINGS or b.map_id in map_ids
        ],
        "section_dates": {
            code: [d.starts_on.isoformat(), d.ends_on.isoformat()]
            for code, d in sorted(snapshot.section_dates.items())
            if code in codes
        },
    }
    head = json.dumps(data, indent=1)[:-2]
    rows = ",\n".join("  " + json.dumps(s) for s in sections)
    DEMO_PATH.write_text(f'{head},\n "sections": [\n{rows}\n ]\n}}\n')
    print(f"{len(sections)} sections written to {DEMO_PATH}")


if __name__ == "__main__":
    main()
