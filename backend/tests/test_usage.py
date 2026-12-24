import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app import usage
from app.main import app
from app.models import CheckInLimit, UsageCount
from tests.test_api import WED, use


@pytest.fixture(autouse=True)
def clean(demo_engine):
    yield
    app.dependency_overrides.clear()
    with Session(demo_engine) as session:
        session.execute(delete(UsageCount))
        session.execute(delete(CheckInLimit))
        session.commit()


def send(engine, **body) -> int:
    return use(engine, f"{WED}T14:20").post("/api/v1/usage", json=body).status_code


def totals(engine) -> dict[tuple[str, str], int]:
    with Session(engine) as session:
        rows = session.scalars(select(UsageCount)).all()
        assert {str(r.day) for r in rows} <= {str(WED)}
        return {(r.measure, r.label): r.count for r in rows}


def test_searches_become_separate_totals(demo_engine):
    assert send(demo_engine, search={"later": False, "results": 12}, building="TYD") == 204
    assert send(demo_engine, search={"later": True, "results": 0}) == 204
    assert send(demo_engine, favorite="TYD-1102") == 204
    assert totals(demo_engine) == {
        ("search hour", "14:00"): 2,
        ("search type", "now"): 1,
        ("search type", "another time"): 1,
        ("search results", "10 to 49"): 1,
        ("search results", "none"): 1,
        ("building", "TYD"): 1,
        ("favorite added", "TYD-1102"): 1,
    }
    with Session(demo_engine) as session:
        report = session.execute(text("SELECT * FROM usage_report")).all()
    assert ("search hour", "14:00", 2) in {(r.measure, r.label, r.all_time) for r in report}


def test_nothing_a_visitor_makes_up_is_stored(demo_engine):
    assert send(demo_engine, building="my name", favorite="call 555-0100") == 204
    assert send(demo_engine) == 204
    for extra in ({"query": "tydings"}, {"visitor": "a" * 32}, {"building": "x" * 11}):
        assert send(demo_engine, **extra) == 422
    assert send(demo_engine, search={"later": False, "results": -1}) == 422
    assert totals(demo_engine) == {}


def test_one_network_cannot_swamp_the_totals(demo_engine, monkeypatch):
    monkeypatch.setattr(usage, "PER_NETWORK", 2)
    # Over the limit it is dropped quietly: no one is waiting for the answer.
    assert [send(demo_engine, building="TYD") for _ in range(4)] == [204] * 4
    assert totals(demo_engine) == {("building", "TYD"): 2}
