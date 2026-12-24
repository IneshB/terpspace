"""Registrar page listing sections that do not run the full term.

The schedule APIs omit meeting dates, so this page is the only source found for
half-semester and 12-week classes. It is HTML, so parsing is strict: an
unrecognized layout raises instead of returning a short list.
"""

import re
from datetime import datetime

import httpx
from bs4 import BeautifulSoup

from app.providers import http
from app.providers.base import ProviderError, SectionDates

BASE_URL = "https://registrar.umd.edu"
PATH = "/non-standard-dates"
FIELD = "field_academic_terms_target_id"
SEASONS = {"01": "Spring", "08": "Fall", "12": "Winter"}
_RANGE = re.compile(r"(\d\d/\d\d/\d\d)\s*-\s*(\d\d/\d\d/\d\d)")
_COURSE = re.compile(r"[A-Z]{4}\d{3}[A-Z]{0,2}")


def _term_label(term_id: str) -> str:
    season = SEASONS.get(term_id[4:])
    if season is None:
        raise ProviderError(f"registrar: no page for term {term_id}")
    year = int(term_id[:4]) + (1 if season == "Winter" else 0)
    return f"{season} {year}"


def _day(text: str):
    return datetime.strptime(text, "%m/%d/%y").date()  # noqa: DTZ007


def parse_dates(html: str, label: str) -> dict[str, SectionDates]:
    soup = BeautifulSoup(html, "html.parser")
    if f"{label} Non-Standard Course Dates" not in re.sub(r"\s+", " ", soup.get_text(" ")):
        raise ProviderError(f"registrar: page is not for {label}")
    found: dict[str, SectionDates] = {}
    for row in soup.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th"])]
        if len(cells) < 3 or not _COURSE.fullmatch(cells[0]):
            continue
        match = _RANGE.search(cells[2])
        if match is None:
            raise ProviderError(f"registrar: no date range for {cells[0]}-{cells[1]}")
        dates = SectionDates(_day(match[1]), _day(match[2]))
        if dates.ends_on < dates.starts_on:
            raise ProviderError(f"registrar: reversed dates for {cells[0]}-{cells[1]}")
        found[f"{cells[0]}-{cells[1]}"] = dates
    if not found:
        raise ProviderError("registrar: no rows recognized")
    return found


class RegistrarDates:
    def __init__(self, client: httpx.Client | None = None, backoff: float = 1.0) -> None:
        self._client = client or http.make_client(BASE_URL)
        self._backoff = backoff

    def fetch(self, term_id: str) -> dict[str, SectionDates]:
        label = _term_label(term_id)
        index = http.get(self._client, PATH, backoff=self._backoff)
        option = next(
            (
                o
                for o in BeautifulSoup(index.text, "html.parser").select(
                    f'select[name="{FIELD}"] option'
                )
                if o.get_text(strip=True) == label
            ),
            None,
        )
        if option is None:
            raise ProviderError(f"registrar: {label} is not offered")
        page = http.get(self._client, PATH, {FIELD: str(option["value"])}, backoff=self._backoff)
        return parse_dates(page.text, label)
