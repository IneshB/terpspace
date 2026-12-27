from datetime import date, datetime, time

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    MetaData,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class Updated:
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Building(Updated, Base):
    __tablename__ = "buildings"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)
    name: Mapped[str | None] = mapped_column(String(200))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(40))
    source_identifier: Mapped[str | None] = mapped_column(String(40))
    # Set when no room in this building may be listed, with the reason.
    hold_reason: Mapped[str | None] = mapped_column(String(40))

    rooms: Mapped[list["Room"]] = relationship(back_populates="building")


class Room(Updated, Base):
    __tablename__ = "rooms"
    __table_args__ = (
        UniqueConstraint("building_id", "number"),
        Index("ix_rooms_listed", "building_id", postgresql_where=text("hold_reason IS NULL")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(40), unique=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id"))
    number: Mapped[str] = mapped_column(String(16))
    display_number: Mapped[str] = mapped_column(String(16))
    room_type: Mapped[str | None] = mapped_column(String(40))
    capacity: Mapped[int | None]
    features: Mapped[list[str] | None] = mapped_column(JSONB)
    # NULL means the room is eligible for public listing.
    hold_reason: Mapped[str | None] = mapped_column(String(40))
    weekly_slots: Mapped[int] = mapped_column(server_default="0")

    building: Mapped[Building] = relationship(back_populates="rooms")


class Term(Updated, Base):
    __tablename__ = "terms"
    __table_args__ = (CheckConstraint("ends_on >= starts_on", name="term_dates"),)

    id: Mapped[str] = mapped_column(String(6), primary_key=True)
    name: Mapped[str] = mapped_column(String(40))
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    source_url: Mapped[str] = mapped_column(Text)


class CalendarException(Updated, Base):
    __tablename__ = "calendar_exceptions"
    __table_args__ = (
        UniqueConstraint("term_id", "kind", "starts_on"),
        CheckConstraint("ends_on >= starts_on", name="exception_dates"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    term_id: Mapped[str] = mapped_column(ForeignKey("terms.id"))
    kind: Mapped[str] = mapped_column(String(20))  # break, closure, reading_day, finals
    name: Mapped[str] = mapped_column(String(80))
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    source_url: Mapped[str] = mapped_column(Text)


class BuildingHours(Updated, Base):
    """Published hours. building_id NULL is the campus-wide classroom default."""

    __tablename__ = "building_hours"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_range"),
        CheckConstraint("(opens IS NULL) = (closes IS NULL)", name="open_close_pair"),
        CheckConstraint("opens < closes", name="open_before_close"),
        Index("ix_building_hours_lookup", "building_id", "weekday"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    building_id: Mapped[int | None] = mapped_column(ForeignKey("buildings.id"))
    weekday: Mapped[int] = mapped_column(SmallInteger)
    opens: Mapped[time | None] = mapped_column(Time)  # NULL pair: published as closed
    closes: Mapped[time | None] = mapped_column(Time)
    effective_from: Mapped[date | None] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    confidence: Mapped[str] = mapped_column(String(20))  # building, general
    source_url: Mapped[str] = mapped_column(Text)


class Section(Updated, Base):
    __tablename__ = "sections"
    __table_args__ = (UniqueConstraint("term_id", "section_code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    term_id: Mapped[str] = mapped_column(ForeignKey("terms.id"))
    section_code: Mapped[str] = mapped_column(String(24))
    course_code: Mapped[str] = mapped_column(String(12), index=True)
    title: Mapped[str | None] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(40))
    is_active: Mapped[bool] = mapped_column(server_default="true")


class Meeting(Updated, Base):
    """One weekly slot of one section in one room: a TuTh class is two rows."""

    __tablename__ = "meetings"
    __table_args__ = (
        UniqueConstraint(
            "section_id", "room_id", "weekday", "starts_at", "ends_at", name="uq_meetings_slot"
        ),
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_range"),
        CheckConstraint("ends_at > starts_at", name="meeting_times"),
        CheckConstraint("ends_on >= starts_on", name="meeting_dates"),
        Index(
            "ix_meetings_day",
            "term_id",
            "weekday",
            "room_id",
            "starts_at",
            postgresql_where=text("is_active"),
        ),
        Index("ix_meetings_room", "room_id", "weekday", postgresql_where=text("is_active")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    term_id: Mapped[str] = mapped_column(ForeignKey("terms.id"))
    section_id: Mapped[int] = mapped_column(ForeignKey("sections.id"))
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"))
    weekday: Mapped[int] = mapped_column(SmallInteger)  # Monday is 0
    starts_at: Mapped[time] = mapped_column(Time)
    ends_at: Mapped[time] = mapped_column(Time)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(20))  # class, discussion, lab
    is_active: Mapped[bool] = mapped_column(server_default="true")


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    __table_args__ = (Index("ix_ingestion_runs_latest", "term_id", "status", "finished_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    term_id: Mapped[str] = mapped_column(String(6))
    provider: Mapped[str] = mapped_column(String(40))
    is_demo: Mapped[bool] = mapped_column(server_default="false")
    status: Mapped[str] = mapped_column(String(20))  # running, succeeded, failed
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When the source data was captured. Differs from finished_at for demo fixtures.
    data_as_of: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stats: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    error: Mapped[str | None] = mapped_column(Text)


class Booking(Base):
    """A time a room is taken in the university's booking system. Holds no title or person."""

    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="booking_times"),
        Index("ix_bookings_starts_at", "starts_at"),
    )

    room_id: Mapped[int] = mapped_column(
        ForeignKey("rooms.id", ondelete="CASCADE"), primary_key=True
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BookingFeed(Base):
    """What the stored bookings cover. One row, replaced together with them."""

    __tablename__ = "booking_feed"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    covers_from: Mapped[date] = mapped_column(Date)
    covers_to: Mapped[date] = mapped_column(Date)
    room_ids: Mapped[list[int]] = mapped_column(JSONB)


class PushSubscription(Base):
    """A browser that asked for alerts about its favourite rooms. Not tied to a check-in."""

    __tablename__ = "push_subscriptions"
    __table_args__ = (Index("ix_push_subscriptions_expires_at", "expires_at"),)

    key: Mapped[str] = mapped_column(String(64), primary_key=True)  # hash of the endpoint
    endpoint: Mapped[str] = mapped_column(Text)
    p256dh: Mapped[str] = mapped_column(String(120))
    auth: Mapped[str] = mapped_column(String(40))
    rooms: Mapped[list[str]] = mapped_column(JSONB)
    min_minutes: Mapped[int] = mapped_column(SmallInteger, server_default="45")
    # Free times starting up to here have been announced or skipped.
    sent_through: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UsageCount(Base):
    """How often something happened on one day. Never who, and never what someone typed."""

    __tablename__ = "usage_counts"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    measure: Mapped[str] = mapped_column(String(24), primary_key=True)
    label: Mapped[str] = mapped_column(String(40), primary_key=True)
    count: Mapped[int]


class ClosedDay(Base):
    """A day the campus is closed, such as a snow day. The daily refresh leaves these alone."""

    __tablename__ = "closed_days"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    name: Mapped[str] = mapped_column(String(60))


class CheckIn(Base):
    """One row per visitor, so nobody can be in two rooms. Holds no name, account or address."""

    __tablename__ = "check_ins"
    __table_args__ = (
        CheckConstraint("expires_at > checked_in_at", name="check_in_times"),
        Index("ix_check_ins_expires_at", "expires_at"),
    )

    visitor_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"))
    checked_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CheckInLimit(Base):
    """New check-ins this hour from one network. The key is a keyed hash, never an address."""

    __tablename__ = "check_in_limits"
    __table_args__ = (Index("ix_check_in_limits_expires_at", "expires_at"),)

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    used: Mapped[int]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
