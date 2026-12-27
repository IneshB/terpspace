from datetime import date, datetime, time
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.availability.calendar import DayKind
from app.availability.engine import Access, EndsBecause, OccupiedBy, Status
from app.availability.service import Doubt

Flag = Literal["access_not_confirmed", "may_not_be_usable"]
WarningCode = Literal[
    "demo_data", "stale_data", "special_date", "outside_hours", "unassigned_classes"
]


class Notice(BaseModel):
    code: WarningCode
    message: str


class DataStatus(BaseModel):
    provider: str
    is_demo: bool
    is_stale: bool
    is_complete: bool = Field(
        description="The last import fetched every section the provider reported. Classes "
        "without an assigned room are counted in unassigned_classes."
    )
    data_as_of: datetime = Field(description="When the schedule was read from its source.")
    refreshed_at: datetime
    unassigned_classes: int


class BookingStatus(BaseModel):
    """Bookings read from the university's 25Live system. Null when they aren't used."""

    read_at: datetime
    covers_from: date
    covers_to: date
    rooms: int = Field(description="Listed rooms that 25Live covers. Others aren't checked.")
    includes_date: bool


class CalendarStatus(BaseModel):
    date: date
    kind: DayKind
    timetable_applies: bool
    message: str | None
    next_class_day: date | None


class TermInfo(BaseModel):
    id: str
    name: str
    starts_on: date
    ends_on: date


class Metadata(BaseModel):
    queried_at: datetime
    timezone: Literal["America/New_York"] = "America/New_York"
    term: TermInfo
    data: DataStatus
    calendar: CalendarStatus
    bookings: BookingStatus | None
    eligible_rooms: int
    warnings: list[Notice]


class BuildingSummary(BaseModel):
    code: str
    name: str
    latitude: float | None
    longitude: float | None
    room_count: int


class BuildingRef(BaseModel):
    code: str
    name: str
    latitude: float | None
    longitude: float | None


class RoomSummary(BaseModel):
    id: str
    number: str
    building: BuildingRef
    room_type: str | None = Field(description="Null when unknown.")
    capacity: int | None = Field(description="Null when unknown.")
    features: list[str] | None = Field(description="Null when unknown.")
    doubt: Doubt | None = Field(
        description="A guess from the room's classes that students may not be able to use it. "
        "Null doesn't mean it is open."
    )


class RoomAvailability(BaseModel):
    room: RoomSummary
    at: datetime
    status: Status
    occupied_by: OccupiedBy | None
    access: Access
    interval_start: datetime
    interval_end: datetime
    available_minutes: int
    ends_because: EndsBecause | None
    next_class_start: datetime | None
    next_free_start: datetime | None
    next_free_end: datetime | None
    distance_meters: int | None = None
    flags: list[Flag]


class AvailabilityList(BaseModel):
    meta: Metadata
    at: datetime
    total: int
    limit: int
    offset: int
    results: list[RoomAvailability]


class BuildingList(BaseModel):
    total: int
    results: list[BuildingSummary]


class RoomList(BaseModel):
    total: int
    limit: int
    offset: int
    results: list[RoomSummary]


class BuildingDetail(BuildingSummary):
    rooms: list[RoomSummary]


class ScheduledClass(BaseModel):
    weekday: int = Field(description="Monday is 0.")
    starts_at: time
    ends_at: time
    course: str
    title: str | None
    kind: str
    section_count: int
    starts_on: date
    ends_on: date


class PublishedHours(BaseModel):
    weekday: int
    opens: time | None = Field(description="Null when published as closed.")
    closes: time | None
    building_specific: bool
    source_url: str


class RoomDetail(BaseModel):
    meta: Metadata
    room: RoomSummary
    now: RoomAvailability
    week: list[ScheduledClass]
    hours: list[PublishedHours]


class TimelineSegment(BaseModel):
    start: datetime
    end: datetime
    status: Status
    occupied_by: OccupiedBy | None


class Timeline(BaseModel):
    meta: Metadata
    room: RoomSummary
    date: date
    bookings_checked: bool = Field(description="Whether bookings are known for this room and date.")
    segments: list[TimelineSegment]
    classes: list[ScheduledClass]


class CheckInRequest(BaseModel):
    room_id: str = Field(max_length=40)


class MyCheckIn(BaseModel):
    room_id: str
    room_name: str
    expires_at: datetime


class Presence(BaseModel):
    queried_at: datetime
    counted_at: datetime = Field(
        description="When the counts were read. They can be a few seconds older than the answer."
    )
    counts: dict[str, int] = Field(
        description="Self-reported check-ins by room id. A missing room has none, which doesn't "
        "mean it is empty."
    )
    mine: MyCheckIn | None = Field(description="The caller's own check-in.")


class PushInfo(BaseModel):
    public_key: str | None = Field(description="Null when notifications aren't set up.")


class PushKeys(BaseModel):
    p256dh: str = Field(max_length=120)
    auth: str = Field(max_length=40)


class PushSubscriptionRequest(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: PushKeys
    rooms: list[Annotated[str, Field(max_length=40)]] = Field(max_length=30)
    min_minutes: int = Field(45, ge=15, le=480, description="Shortest free time worth an alert.")


class PushEndpoint(BaseModel):
    endpoint: str = Field(max_length=1000)


class SearchCount(BaseModel):
    later: bool = Field(description="For a chosen time, not now.")
    results: int = Field(ge=0, le=10_000)


class UsageEvent(BaseModel):
    """Something to add to the daily totals. It can't hold typed text or an ID."""

    model_config = {"extra": "forbid"}

    search: SearchCount | None = None
    building: str | None = Field(None, max_length=10)
    favorite: str | None = Field(None, max_length=40)
