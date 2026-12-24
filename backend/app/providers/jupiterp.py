"""Jupiterp: used only to cross-check umd.io.

Its API is marked pre-release and its sections endpoint has no documented term
filter, so nothing from it is written to the database.
"""

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from app.providers import http
from app.providers.base import ProviderError, SourceMeeting

BASE_URL = "https://api.jupiterp.com/v1"
PAGE_SIZE = 500
MAX_PAGES = 60


class _Section(BaseModel):
    course_code: str
    sec_code: str
    meetings: list[str] | None = None


_sections = TypeAdapter(list[_Section])


def parse_meeting(text: str) -> SourceMeeting | None:
    """Parse Days-Start-End-Building-Room. Other formats carry no room."""
    parts = text.split("-")
    if len(parts) != 5:
        return None
    days, start, end, building, room = parts
    return SourceMeeting(days, start, end, building, room)


class JupiterpClient:
    name = "jupiterp"

    def __init__(self, client: httpx.Client | None = None, backoff: float = 1.0) -> None:
        self._client = client or http.make_client(BASE_URL)
        self._backoff = backoff

    def fetch_room_meetings(self) -> dict[str, set[SourceMeeting]]:
        result: dict[str, set[SourceMeeting]] = {}
        for page in range(MAX_PAGES):
            response = http.get(
                self._client,
                "/sections",
                {
                    "limit": PAGE_SIZE,
                    "offset": page * PAGE_SIZE,
                    "sortBy": "course_code.asc,sec_code.asc",
                },
                backoff=self._backoff,
            )
            try:
                rows = _sections.validate_json(response.content)
            except ValidationError as exc:
                raise ProviderError("jupiterp: unexpected response shape") from exc
            for row in rows:
                parsed = (parse_meeting(m) for m in row.meetings or [])
                result[f"{row.course_code}-{row.sec_code}"] = {m for m in parsed if m}
            if len(rows) < PAGE_SIZE:
                return result
        raise ProviderError("jupiterp: paging did not finish")
