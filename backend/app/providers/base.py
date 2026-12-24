"""Source-neutral records. Adapters translate a provider's format into these and nothing more."""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol


class ProviderError(RuntimeError):
    """The source could not be read, or its response was not in the expected shape."""


@dataclass(frozen=True)
class SourceMeeting:
    days: str
    start_time: str
    end_time: str
    building: str
    room: str
    kind: str = ""


@dataclass(frozen=True)
class SourceSection:
    code: str  # e.g. CMSC131-0101
    course: str
    meetings: tuple[SourceMeeting, ...]
    title: str | None = None


@dataclass(frozen=True)
class SourceBuilding:
    map_id: str
    code: str
    name: str
    latitude: float
    longitude: float


@dataclass(frozen=True)
class SectionDates:
    starts_on: date
    ends_on: date


@dataclass
class Snapshot:
    provider: str
    term_id: str
    captured_at: datetime
    sections: list[SourceSection]
    buildings: list[SourceBuilding]
    expected_sections: int
    # Dates for sections that do not run the full term. None: the source was unavailable.
    section_dates: dict[str, SectionDates] | None = field(default_factory=dict)
    is_demo: bool = False
    warnings: list[str] = field(default_factory=list)


class ScheduleProvider(Protocol):
    name: str

    def fetch(self, term_id: str) -> Snapshot: ...
