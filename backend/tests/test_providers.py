import json
from datetime import date

import httpx
import pytest

from app.providers.base import ProviderError
from app.providers.fixture import FixtureProvider
from app.providers.jupiterp import JupiterpClient, parse_meeting
from app.providers.registrar import RegistrarDates, parse_dates
from app.providers.umdio import UmdioProvider

TERM = "202701"
MEETING = {
    "days": "MWF",
    "room": "0104",
    "building": "SKN",
    "classtype": "",
    "start_time": "10:00am",
    "end_time": "10:50am",
}
BUILDING = {"name": "Skinner Building", "code": "SKN", "id": "044", "long": -76.9, "lat": 38.9}
INDEX = """<select name="field_academic_terms_target_id">
<option value="451">Spring 2027</option><option value="446">Fall 2026</option></select>"""


def table(rows: str, label: str = "Spring 2027") -> str:
    return f"<h3>{label} Non-Standard Course Dates and Deadlines</h3><table>{rows}</table>"


ROW = "<tr><td>BCHM661</td><td>0101</td><td>01/27/27 - 03/12/27</td><td>x</td></tr>"


def section(n: int, **changes) -> dict:
    return {
        "course": "AAAS100",
        "section_id": f"AAAS100-{n:04}",
        "semester": TERM,
        "number": f"{n:04}",
        "meetings": [MEETING],
        "instructors": ["Not Stored"],
        **changes,
    }


def client(handler) -> httpx.Client:
    return httpx.Client(base_url="https://test/v1", transport=httpx.MockTransport(handler))


def registrar(status: int = 200, body: str = table(ROW)) -> RegistrarDates:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.query:
            assert request.url.params["field_academic_terms_target_id"] == "451"
            return httpx.Response(status, text=body)
        return httpx.Response(200, text=INDEX)

    return RegistrarDates(client(handler), backoff=0)


def umdio(sections: list[dict], total: int | None = None, dates=None, **overrides):
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v1")
        calls.append(f"{path}?{request.url.params.get('page', '')}")
        if path in overrides.get("replies", {}):
            return overrides["replies"][path](request, calls)
        if path == "/courses/sections":
            page = int(request.url.params["page"])
            return httpx.Response(
                200,
                json=sections[(page - 1) * 100 : page * 100],
                headers={"x-total-count": str(len(sections) if total is None else total)},
            )
        if path == "/courses/list":
            return httpx.Response(200, json=[{"course_id": "AAAS100", "name": "Intro"}])
        return httpx.Response(200, json=[BUILDING])

    return UmdioProvider(client(handler), dates or registrar(), backoff=0), calls


def test_umdio_reads_every_page():
    provider, calls = umdio([section(n) for n in range(250)])
    snapshot = provider.fetch(TERM)
    assert len(snapshot.sections) == snapshot.expected_sections == 250
    assert sum(c.startswith("/courses/sections") for c in calls) == 3
    assert snapshot.sections[0].title == "Intro"
    assert snapshot.section_dates["BCHM661-0101"].ends_on == date(2027, 3, 12)


def test_umdio_never_keeps_instructor_names():
    provider, _ = umdio([section(1)])
    assert "Not Stored" not in repr(provider.fetch(TERM))


@pytest.mark.parametrize(
    "bad", [{"meetings": None}, {"meetings": [{"days": "M"}]}, {"semester": "202608"}]
)
def test_umdio_rejects_unexpected_shapes(bad):
    provider, _ = umdio([section(1, **bad)])
    with pytest.raises(ProviderError):
        provider.fetch(TERM)


def test_umdio_requires_a_total_count():
    replies = {"/courses/sections": lambda *_: httpx.Response(200, json=[section(1)])}
    provider, _ = umdio([], replies=replies)
    with pytest.raises(ProviderError, match="X-Total-Count"):
        provider.fetch(TERM)


def test_transient_errors_are_retried():
    def flaky(_request, calls):
        if sum(c.startswith("/map") for c in calls) < 3:
            return httpx.Response(429, headers={"retry-after": "0"})
        return httpx.Response(200, json=[BUILDING])

    provider, _ = umdio([section(1)], replies={"/map/buildings": flaky})
    assert len(provider.fetch(TERM).buildings) == 1


def test_permanent_errors_are_not_retried():
    seen = []

    def missing(*_):
        seen.append(1)
        return httpx.Response(404)

    provider, _ = umdio([section(1)], replies={"/map/buildings": missing})
    with pytest.raises(ProviderError, match="404"):
        provider.fetch(TERM)
    assert len(seen) == 1


def test_connection_failures_become_provider_errors():
    def down(request, _calls):
        raise httpx.ConnectTimeout("slow", request=request)

    provider, _ = umdio([section(1)], replies={"/courses/sections": down})
    with pytest.raises(ProviderError, match="ConnectTimeout"):
        provider.fetch(TERM)


def test_missing_section_dates_are_reported_as_unknown():
    provider, _ = umdio([section(1)], dates=registrar(status=404))
    snapshot = provider.fetch(TERM)
    assert snapshot.section_dates is None
    assert "non-standard section dates" in snapshot.warnings[0]


def test_registrar_rejects_other_terms_and_changed_layouts():
    assert set(parse_dates(table(ROW), "Spring 2027")) == {"BCHM661-0101"}
    with pytest.raises(ProviderError, match="not for Spring 2027"):
        parse_dates(table(ROW, "Fall 2026"), "Spring 2027")
    with pytest.raises(ProviderError, match="no rows"):
        parse_dates(table("<tr><td>nothing</td></tr>"), "Spring 2027")
    with pytest.raises(ProviderError, match="no date range"):
        parse_dates(table(ROW.replace(" - ", " until ")), "Spring 2027")


def test_jupiterp_meeting_strings():
    meeting = parse_meeting("TuTh-11:00am-12:15pm-CSI-1115")
    assert (meeting.days, meeting.building, meeting.room) == ("TuTh", "CSI", "1115")
    for text in ("OnlineAsync", "Unspecified", "F-2:00pm-2:50pm-OnlineSync"):
        assert parse_meeting(text) is None


def test_jupiterp_pages_until_short_page():
    def handler(request: httpx.Request) -> httpx.Response:
        offset = int(request.url.params["offset"])
        rows = [
            {"course_code": "AAAS100", "sec_code": f"{n:04}", "meetings": ["OnlineAsync"]}
            for n in range(offset, min(offset + 500, 700))
        ]
        return httpx.Response(200, content=json.dumps(rows))

    assert len(JupiterpClient(client(handler), backoff=0).fetch_room_meetings()) == 700


def test_demo_fixture_is_labelled_and_limited_to_its_term():
    snapshot = FixtureProvider().fetch(TERM)
    assert snapshot.is_demo
    with pytest.raises(ProviderError):
        FixtureProvider().fetch("202608")
