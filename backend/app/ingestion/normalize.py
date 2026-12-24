"""Turn source text into canonical days, times, buildings and rooms."""

import re
from datetime import datetime, time

_DAY_TOKENS = {"M": 0, "Tu": 1, "W": 2, "Th": 3, "F": 4, "Sa": 5, "Su": 6}
_DAY = re.compile(r"Tu|Th|Sa|Su|M|W|F")
_DAYS = re.compile(r"(?:Tu|Th|Sa|Su|M|W|F)+")
_ROOM = re.compile(r"[A-Z]{0,2}\d{1,4}[A-Z]{0,2}")
_KINDS = {"": "class", "lab": "lab", "discussion": "discussion"}
NOT_A_BUILDING = {"", "TBA", "ONLINE"}


def parse_days(text: str) -> list[int] | None:
    text = text.strip()
    if not _DAYS.fullmatch(text):
        return None
    return sorted({_DAY_TOKENS[token] for token in _DAY.findall(text)})


def parse_time(text: str) -> time | None:
    try:
        return datetime.strptime(text.strip().upper(), "%I:%M%p").time()  # noqa: DTZ007
    except ValueError:
        return None


def normalize_building(text: str) -> str | None:
    code = text.strip().upper()
    return None if code in NOT_A_BUILDING else code


def normalize_room(text: str) -> str | None:
    number = re.sub(r"\s+", "", text).upper()
    return number if _ROOM.fullmatch(number) else None


def normalize_kind(text: str) -> str:
    return _KINDS.get(text.strip().lower(), "class")


def room_slug(building: str, number: str) -> str:
    return f"{building}-{number}"
