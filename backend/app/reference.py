"""Curated reference data. Every value carries the page it came from."""

import json
from datetime import date, time
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data"


@lru_cache
def _load(name: str) -> dict:
    return json.loads((DATA / name).read_text())


def calendar(term_id: str) -> dict:
    try:
        return _load("calendar.json")[term_id]
    except KeyError:
        raise LookupError(
            f"No verified academic calendar for term {term_id}. Add it to app/data/calendar.json."
        ) from None


def term_dates(term_id: str) -> tuple[date, date]:
    entry = calendar(term_id)
    return date.fromisoformat(entry["starts_on"]), date.fromisoformat(entry["ends_on"])


def building_aliases() -> dict[str, dict]:
    return _load("buildings.json")["aliases"]


def building_holds() -> dict[str, str]:
    return _load("buildings.json")["holds"]


def hours_rows() -> list[dict]:
    """Expand curated hours to one row per weekday. building None is the default."""
    data = _load("hours.json")
    rows = []
    for code, entry in [(None, data["default"]), *data["buildings"].items()]:
        for weekday in range(7):
            window = entry["weekday"] if weekday < 5 else entry["weekend"]
            rows.append(
                {
                    "building": code,
                    "weekday": weekday,
                    "opens": time.fromisoformat(window[0]) if window else None,
                    "closes": time.fromisoformat(window[1]) if window else None,
                    "confidence": entry["confidence"],
                    "source_url": entry["source_url"],
                }
            )
    return rows
