"""umd.io: the primary source for sections, meetings and building coordinates."""

import logging
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from app.providers import http
from app.providers.base import (
    ProviderError,
    Snapshot,
    SourceBuilding,
    SourceMeeting,
    SourceSection,
)
from app.providers.registrar import RegistrarDates

log = logging.getLogger(__name__)
BASE_URL = "https://api.umd.io/v1"
PAGE_SIZE = 100
MAX_CONCURRENCY = 4


class _Meeting(BaseModel):
    days: str
    room: str
    building: str
    classtype: str
    start_time: str
    end_time: str


class _Section(BaseModel):
    course: str
    section_id: str
    semester: str
    meetings: list[_Meeting]


class _Building(BaseModel):
    name: str
    code: str
    id: str
    long: float
    lat: float


class _Course(BaseModel):
    course_id: str
    name: str


_sections = TypeAdapter(list[_Section])
_buildings = TypeAdapter(list[_Building])
_courses = TypeAdapter(list[_Course])


def _parse[T](adapter: TypeAdapter[T], response: httpx.Response, what: str) -> T:
    try:
        return adapter.validate_json(response.content)
    except ValidationError as exc:
        raise ProviderError(
            f"{what}: unexpected response shape ({exc.error_count()} errors)"
        ) from (exc)


class UmdioProvider:
    name = "umd.io"

    def __init__(
        self,
        client: httpx.Client | None = None,
        dates: RegistrarDates | None = None,
        backoff: float = 1.0,
    ) -> None:
        self._client = client or http.make_client(BASE_URL)
        self._dates = dates or RegistrarDates(backoff=backoff)
        self._backoff = backoff

    def _page(self, term_id: str, page: int) -> tuple[list[_Section], int]:
        response = http.get(
            self._client,
            "/courses/sections",
            {"semester": term_id, "per_page": PAGE_SIZE, "page": page},
            backoff=self._backoff,
        )
        try:
            total = int(response.headers["x-total-count"])
        except (KeyError, ValueError) as exc:
            raise ProviderError("sections: missing X-Total-Count, cannot judge completeness") from (
                exc
            )
        return _parse(_sections, response, f"sections page {page}"), total

    def _titles(self, term_id: str, warnings: list[str]) -> dict[str, str]:
        try:
            response = http.get(
                self._client, "/courses/list", {"semester": term_id}, backoff=self._backoff
            )
            return {c.course_id: c.name for c in _parse(_courses, response, "course list")}
        except ProviderError as exc:
            warnings.append(f"course titles unavailable: {exc}")
            return {}

    def fetch(self, term_id: str) -> Snapshot:
        captured_at = datetime.now(UTC)
        warnings: list[str] = []
        first, total = self._page(term_id, 1)
        pages = math.ceil(total / PAGE_SIZE)
        batches = [(first, total)]
        with ThreadPoolExecutor(MAX_CONCURRENCY) as pool:
            batches += pool.map(lambda n: self._page(term_id, n), range(2, pages + 1))
        if len({count for _, count in batches}) != 1:
            raise ProviderError("sections: the total changed while paging, retry later")

        titles = self._titles(term_id, warnings)
        raw = [section for batch, _ in batches for section in batch]
        if any(section.semester != term_id for section in raw):
            raise ProviderError("sections: response contains another semester")
        buildings = _parse(
            _buildings,
            http.get(self._client, "/map/buildings", backoff=self._backoff),
            "buildings",
        )
        try:
            section_dates = self._dates.fetch(term_id)
        except ProviderError as exc:
            warnings.append(f"non-standard section dates unavailable: {exc}")
            section_dates = None

        log.info("fetched provider=%s sections=%d expected=%d", self.name, len(raw), total)
        return Snapshot(
            provider=self.name,
            term_id=term_id,
            captured_at=captured_at,
            expected_sections=total,
            sections=[
                SourceSection(
                    code=s.section_id,
                    course=s.course,
                    title=titles.get(s.course),
                    meetings=tuple(
                        SourceMeeting(
                            days=m.days,
                            start_time=m.start_time,
                            end_time=m.end_time,
                            building=m.building,
                            room=m.room,
                            kind=m.classtype,
                        )
                        for m in s.meetings
                    ),
                )
                for s in raw
            ],
            buildings=[
                SourceBuilding(
                    map_id=b.id, code=b.code, name=b.name, latitude=b.lat, longitude=b.long
                )
                for b in buildings
            ],
            section_dates=section_dates,
            warnings=warnings,
        )
