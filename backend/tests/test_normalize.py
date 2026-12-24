from datetime import time

import pytest

from app.ingestion import normalize as nz


@pytest.mark.parametrize(
    ("text", "days"),
    [
        ("MWF", [0, 2, 4]),
        ("TuTh", [1, 3]),
        ("MTuWTh", [0, 1, 2, 3]),
        ("SaSu", [5, 6]),
        ("Th", [3]),
        ("", None),
        ("TBA", None),
        ("MX", None),
        ("T", None),
    ],
)
def test_days(text, days):
    assert nz.parse_days(text) == days


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("9:30am", time(9, 30)),
        ("12:00pm", time(12)),
        ("12:15am", time(0, 15)),
        ("1:05PM", time(13, 5)),
        ("", None),
        ("TBA", None),
        ("25:00pm", None),
        ("10:75am", None),
    ],
)
def test_times(text, value):
    assert nz.parse_time(text) == value


@pytest.mark.parametrize(
    ("text", "room"),
    [
        ("0130", "0130"),
        (" 0302j ", "0302J"),
        ("B0423", "B0423"),
        ("2234CC", "2234CC"),
        ("B0170E", "B0170E"),
        ("", None),
        ("TBA", None),
        ("ONLINE", None),
    ],
)
def test_rooms_keep_leading_zeros(text, room):
    assert nz.normalize_room(text) == room


@pytest.mark.parametrize("text", ["", "TBA", " online "])
def test_placeholders_are_not_buildings(text):
    assert nz.normalize_building(text) is None


def test_building_code_is_upper_case():
    assert nz.normalize_building(" esj ") == "ESJ"
