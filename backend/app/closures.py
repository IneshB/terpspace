"""Days the campus is closed, such as snow days. Set by the site owner, kept across refreshes."""

from datetime import date, timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import reference
from app.models import ClosedDay

MAX_NAME = 60


class ClosureError(ValueError):
    """The day or name can't be used. The message says why."""


def parse_day(text: str, today: date) -> date:
    words = {"": today, "today": today, "tomorrow": today + timedelta(days=1)}
    text = text.strip().lower()
    try:
        return words[text] if text in words else date.fromisoformat(text)
    except ValueError:
        raise ClosureError("Write the day as today, tomorrow or YYYY-MM-DD.") from None


def close(session: Session, term_id: str, day: date, name: str) -> None:
    name = " ".join(name.split()) or "Campus closure"
    if len(name) > MAX_NAME or not name.isprintable():
        raise ClosureError(f"Use a plain reason of up to {MAX_NAME} characters.")
    first, last = reference.term_dates(term_id)
    # Finals and Reading Day come after the last class.
    if not first <= day <= last + timedelta(days=14):
        raise ClosureError(f"{day} is outside the term, so the site shows no rooms then anyway.")
    session.execute(
        insert(ClosedDay)
        .values(day=day, name=name)
        .on_conflict_do_update(index_elements=[ClosedDay.day], set_={"name": name})
    )
    session.commit()


def reopen(session: Session, day: date) -> bool:
    """False if the day wasn't marked as closed."""
    found = session.scalar(delete(ClosedDay).where(ClosedDay.day == day).returning(ClosedDay.day))
    session.commit()
    return found is not None


def listed(session: Session) -> dict[str, str]:
    rows = session.scalars(select(ClosedDay).order_by(ClosedDay.day))
    return {row.day.isoformat(): row.name for row in rows}
