"""Demo data: a dated excerpt of real umd.io and registrar responses."""

import json
from datetime import date, datetime
from pathlib import Path

from app.providers.base import (
    ProviderError,
    SectionDates,
    Snapshot,
    SourceBuilding,
    SourceMeeting,
    SourceSection,
)

DEMO_PATH = Path(__file__).parent.parent / "data" / "demo_schedule.json"


class FixtureProvider:
    name = "demo-fixture"

    def __init__(self, path: Path = DEMO_PATH) -> None:
        self._path = path

    def fetch(self, term_id: str) -> Snapshot:
        data = json.loads(self._path.read_text())
        if data["term_id"] != term_id:
            raise ProviderError(f"the demo fixture covers {data['term_id']}, not {term_id}")
        sections = [
            SourceSection(
                code=s["code"],
                course=s["course"],
                title=s["title"],
                meetings=tuple(SourceMeeting(*m) for m in s["meetings"]),
            )
            for s in data["sections"]
        ]
        return Snapshot(
            provider=self.name,
            term_id=term_id,
            captured_at=datetime.fromisoformat(data["captured_at"]),
            sections=sections,
            expected_sections=len(sections),
            buildings=[SourceBuilding(**b) for b in data["buildings"]],
            section_dates={
                code: SectionDates(date.fromisoformat(a), date.fromisoformat(b))
                for code, (a, b) in data["section_dates"].items()
            },
            is_demo=True,
        )
