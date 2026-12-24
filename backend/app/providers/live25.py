"""25Live, the university's classroom booking system, as a guest sees it.

The guest view needs no login. The "minimal" form of the data is requested because it leaves out
event titles and people, so they are never received.
"""

import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from xml.etree import ElementTree

import httpx

from app.providers import http
from app.providers.base import ProviderError

BASE_URL = "https://25live.collegenet.com/25live/data/umd/run"
NS = {"r": "http://www.collegenet.com/r25"}
# Every other state counts as taken, so an unfamiliar one never makes a room look free.
CANCELLED = "99"

Interval = tuple[datetime, datetime]


def _rows(xml: str, root_name: str, name: str) -> list[ElementTree.Element]:
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as exc:
        raise ProviderError(f"25live: {root_name} isn't XML") from exc
    if root.tag != f"{{{NS['r']}}}{root_name}":
        raise ProviderError(f"25live: expected {root_name}")
    return root.findall(f"r:{name}", NS)


def _text(row: ElementTree.Element, name: str) -> str:
    value = row.findtext(f"r:{name}", None, NS)
    if not value:
        raise ProviderError(f"25live: {name} is missing")
    return value


def parse_rooms(xml: str) -> dict[str, str]:
    """25Live's room number to TerpSpace's room slug, e.g. "2984": "AJC-2119"."""
    return {
        _text(row, "space_id"): re.sub(r"\s+", "-", _text(row, "space_name").strip()).upper()
        for row in _rows(xml, "spaces", "space")
    }


def parse_bookings(xml: str, rooms: dict[str, str]) -> dict[str, list[Interval]]:
    found: dict[str, list[Interval]] = defaultdict(list)
    for row in _rows(xml, "reservations", "reservation"):
        if _text(row, "reservation_state") == CANCELLED:
            continue
        try:
            # These include any time booked for setting up and clearing away.
            start = datetime.fromisoformat(_text(row, "reservation_start_dt"))
            end = datetime.fromisoformat(_text(row, "reservation_end_dt"))
            reversed_or_empty = end <= start
        except (ValueError, TypeError) as exc:
            raise ProviderError("25live: unreadable booking time") from exc
        if start.tzinfo is None or reversed_or_empty:
            continue
        for space in row.findall("r:space_reservation", NS):
            slug = rooms.get(space.findtext("r:space_id", "", NS))
            if slug:
                found[slug].append((start, end))
    return found


class Live25:
    name = "25live"

    def __init__(self, client: httpx.Client | None = None, backoff: float = 5.0) -> None:
        self._client = client or http.make_client(BASE_URL)
        self._client.timeout = httpx.Timeout(90.0, connect=10.0)
        self._backoff = backoff

    def _get(self, path: str, params: dict[str, str | int] | None = None) -> str:
        return http.get(self._client, path, params, attempts=3, backoff=self._backoff).text

    def fetch(self, first: date, last: date) -> tuple[set[str], dict[str, list[Interval]]]:
        """The rooms 25Live knows, and when each is taken. One request per week, in turn."""
        rooms = parse_rooms(self._get("/spaces.xml"))
        found: dict[str, list[Interval]] = defaultdict(list)
        while first <= last:
            until = min(first + timedelta(days=6), last)
            params = {
                "start_dt": f"{first:%Y%m%d}",
                "end_dt": f"{until:%Y%m%d}",
                "scope": "minimal",
            }
            week = parse_bookings(self._get("/reservations.xml", params), rooms)
            for slug, times in week.items():
                found[slug] += times
            first = until + timedelta(days=1)
        return set(rooms.values()), found
