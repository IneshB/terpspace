from datetime import date, datetime, time
from itertools import groupby
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import presence, push, usage
from app.api import schemas as s
from app.api.errors import ApiError
from app.availability import service
from app.availability.engine import Access, Status
from app.availability.service import Dataset, Day, Match, RoomDay, RoomInfo
from app.config import Settings, get_settings
from app.db import get_session
from app.models import Building, BuildingHours, Meeting, Room, Section
from app.timeutils import CAMPUS_TZ, NonexistentLocalTimeError, localize

router = APIRouter(prefix="/api/v1")
SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
MAX_RESULTS = 1000
MAX_OFFSET = 100_000


def campus_now(settings: SettingsDep) -> datetime:
    fixed = settings.terpspace_fixed_now
    if fixed is None:
        return datetime.now(CAMPUS_TZ)
    return fixed.replace(tzinfo=CAMPUS_TZ) if fixed.tzinfo is None else fixed.astimezone(CAMPUS_TZ)


def get_dataset(session: SessionDep, settings: SettingsDep) -> Dataset:
    return service.load_dataset(session, settings.terpspace_term)


NowDep = Annotated[datetime, Depends(campus_now)]
DatasetDep = Annotated[Dataset, Depends(get_dataset)]
# A header, not a query parameter, so it stays out of logs and other sites can't send it.
VISITOR = {"pattern": r"^[0-9a-f]{32}$", "description": "Random ID kept by the browser"}
VisitorDep = Annotated[str, Header(alias="X-Visitor-Id", **VISITOR)]
OptionalVisitorDep = Annotated[str | None, Header(alias="X-Visitor-Id", **VISITOR)]


def client_address(request: Request, settings: SettingsDep) -> str:
    """The caller's address. Only Vercel's own header is trusted, as it overwrites forged ones."""
    if settings.vercel:
        for name in ("x-vercel-forwarded-for", "x-forwarded-for"):
            if value := request.headers.get(name):
                return value.split(",")[0].strip()
    return request.client.host if request.client else ""


def check_date(day: date) -> None:
    if not date(2000, 1, 1) <= day <= date(2100, 1, 1):
        raise ApiError(422, "invalid_request", "That date is out of range.")


class Filters:
    """Query parameters shared by free-now and free-at."""

    def __init__(
        self,
        q: Annotated[str | None, Query(max_length=80, description="Building or room")] = None,
        building: Annotated[str | None, Query(max_length=16, description="Building code")] = None,
        min_minutes: Annotated[int, Query(ge=0, le=1440)] = 0,
        sort: Literal["longest", "nearest", "building"] = "longest",
        lat: Annotated[float | None, Query(ge=-90, le=90)] = None,
        lon: Annotated[float | None, Query(ge=-180, le=180)] = None,
        include_occupied: Annotated[
            bool, Query(description="Also return rooms that become free later that day")
        ] = False,
        limit: Annotated[int, Query(ge=1, le=MAX_RESULTS)] = 50,
        offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
    ) -> None:
        if (lat is None) != (lon is None):
            raise ApiError(422, "invalid_request", "Send lat and lon together.")
        if sort == "nearest" and lat is None:
            raise ApiError(422, "invalid_request", "Sorting by nearest needs lat and lon.")
        self.origin = (lat, lon) if lat is not None and lon is not None else None
        self.search = {
            "query": q,
            "building": building,
            "min_minutes": min_minutes,
            "sort": sort,
            "origin": self.origin,
            "include_occupied": include_occupied,
        }
        self.limit, self.offset = limit, offset


FiltersDep = Annotated[Filters, Depends()]


def _metadata(dataset: Dataset, day: Day, now: datetime, settings: Settings) -> s.Metadata:
    calendar, term = day.calendar, dataset.term
    stale = dataset.is_stale(now, settings.terpspace_stale_after_hours)
    warnings = []
    if dataset.is_demo:
        warnings.append(
            s.Notice(
                code="demo_data",
                message="Demo data: a saved excerpt covering a few buildings, not the current "
                "schedule.",
            )
        )
    if stale:
        warnings.append(
            s.Notice(
                code="stale_data",
                message=f"The schedule was last refreshed {dataset.data_as_of:%B} "
                f"{dataset.data_as_of.day}. Recent room changes may be missing.",
            )
        )
    if calendar.message:
        warnings.append(s.Notice(code="special_date", message=calendar.message))
    if dataset.unassigned_meetings:
        warnings.append(
            s.Notice(
                code="unassigned_classes",
                message=f"{dataset.unassigned_meetings} class meetings don't have a room yet, so "
                "some rooms shown as free may be assigned later.",
            )
        )
    return s.Metadata(
        queried_at=now,
        term=s.TermInfo(
            id=term.term_id, name=term.name, starts_on=term.starts_on, ends_on=term.ends_on
        ),
        data=s.DataStatus(
            provider=dataset.provider,
            is_demo=dataset.is_demo,
            is_stale=stale,
            is_complete=not dataset.is_demo,
            data_as_of=dataset.data_as_of,
            refreshed_at=dataset.refreshed_at,
            unassigned_classes=dataset.unassigned_meetings,
        ),
        calendar=s.CalendarStatus(
            date=calendar.day,
            kind=calendar.kind,
            timetable_applies=calendar.timetable_applies,
            message=calendar.message,
            next_class_day=None
            if calendar.timetable_applies
            else term.next_class_day(calendar.day),
        ),
        bookings=s.BookingStatus(
            read_at=bookings.read_at,
            covers_from=bookings.covers_from,
            covers_to=bookings.covers_to,
            rooms=sum(r.room.id in bookings.room_ids for r in day.rooms),
            includes_date=bookings.covers(calendar.day),
        )
        if (bookings := dataset.bookings)
        else None,
        eligible_rooms=len(day.rooms),
        warnings=warnings,
    )


def _room(room: RoomInfo) -> s.RoomSummary:
    return s.RoomSummary(
        id=room.slug,
        number=room.number,
        building=s.BuildingRef(
            code=room.building_code,
            name=room.building_name,
            latitude=room.latitude,
            longitude=room.longitude,
        ),
        room_type=room.room_type,
        capacity=room.capacity,
        features=list(room.features) if room.features else None,
        rarely_scheduled=room.rarely_scheduled,
    )


def _availability(match: Match) -> s.RoomAvailability:
    result = match.availability
    flags: list[s.Flag] = []
    if result.access is not Access.BUILDING_HOURS:
        flags.append("access_not_confirmed")
    if match.room.rarely_scheduled:
        flags.append("rarely_scheduled")
    return s.RoomAvailability(
        room=_room(match.room),
        distance_meters=match.distance_meters,
        flags=flags,
        **vars(result),
    )


def _search(
    session: Session,
    dataset: Dataset,
    settings: Settings,
    now: datetime,
    at: datetime,
    filters: Filters,
) -> s.AvailabilityList:
    day = service.day_cache.get(session, dataset, at.date())
    matches = service.find_rooms(day, at, **filters.search)
    meta = _metadata(dataset, day, now, settings)
    statuses = {service.evaluate(day, r, at).status for r in day.rooms}
    if (
        day.calendar.timetable_applies
        and Status.OUTSIDE_HOURS in statuses
        and Status.SCHEDULED_FREE not in statuses
    ):
        meta.warnings.append(
            s.Notice(
                code="outside_hours",
                message="This is outside published classroom hours, which are 7 AM to 10 PM on "
                "weekdays. Classrooms are normally locked.",
            )
        )
    page = matches[filters.offset : filters.offset + filters.limit]
    return s.AvailabilityList(
        meta=meta,
        at=at,
        total=len(matches),
        limit=filters.limit,
        offset=filters.offset,
        results=[_availability(m) for m in page],
    )


@router.get("/free-now", response_model=s.AvailabilityList)
def free_now(
    session: SessionDep,
    settings: SettingsDep,
    dataset: DatasetDep,
    now: NowDep,
    filters: FiltersDep,
    response: Response,
):
    """Rooms scheduled to be free at the current campus time."""
    response.headers["Cache-Control"] = "private, max-age=15"
    return _search(session, dataset, settings, now, now, filters)


@router.get("/free-at", response_model=s.AvailabilityList)
def free_at(
    session: SessionDep,
    settings: SettingsDep,
    dataset: DatasetDep,
    now: NowDep,
    filters: FiltersDep,
    response: Response,
    on: Annotated[date, Query(alias="date", description="Campus date, YYYY-MM-DD")],
    clock: Annotated[
        str,
        Query(
            alias="time",
            pattern=r"^([01]\d|2[0-3]):[0-5]\d$",
            description="Campus-local 24-hour time, HH:MM",
        ),
    ],
):
    """Rooms scheduled to be free at a chosen campus-local date and time."""
    check_date(on)
    try:
        at = localize(on, time.fromisoformat(clock))
    except NonexistentLocalTimeError as exc:
        raise ApiError(422, "nonexistent_time", str(exc)) from exc
    response.headers["Cache-Control"] = "private, max-age=60"
    return _search(session, dataset, settings, now, at, filters)


@router.get("/metadata", response_model=s.Metadata)
def metadata(session: SessionDep, settings: SettingsDep, dataset: DatasetDep, now: NowDep):
    day = service.day_cache.get(session, dataset, now.date())
    return _metadata(dataset, day, now, settings)


@router.get("/buildings", response_model=s.BuildingList)
def buildings(
    session: SessionDep, _: DatasetDep, q: Annotated[str | None, Query(max_length=80)] = None
):
    """Buildings with at least one listed room."""
    statement = (
        select(Building, func.count(Room.id))
        .join(Room, Room.building_id == Building.id)
        .where(Room.hold_reason.is_(None))
        .group_by(Building.id)
        .order_by(Building.name)
    )
    if q:
        statement = statement.where(
            Building.name.icontains(q, autoescape=True)
            | Building.code.icontains(q, autoescape=True)
        )
    results = [_building(b, count) for b, count in session.execute(statement)]
    return s.BuildingList(total=len(results), results=results)


def _building(building: Building, count: int) -> s.BuildingSummary:
    return s.BuildingSummary(
        code=building.code,
        name=building.name or building.code,
        latitude=building.latitude,
        longitude=building.longitude,
        room_count=count,
    )


@router.get("/buildings/{code}", response_model=s.BuildingDetail)
def building_detail(session: SessionDep, _: DatasetDep, code: str):
    rows = session.execute(service.room_query().where(Building.code == code.upper())).all()
    if not rows:
        raise ApiError(404, "not_found", "No listed rooms in that building.")
    summary = _building(rows[0][1], len(rows))
    return s.BuildingDetail(
        **summary.model_dump(), rooms=[_room(service.room_info(r, b)) for r, b in rows]
    )


@router.get("/rooms", response_model=s.RoomList)
def rooms(
    session: SessionDep,
    _: DatasetDep,
    q: Annotated[str | None, Query(max_length=80)] = None,
    building: Annotated[str | None, Query(max_length=16)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
):
    statement = service.room_query()
    if building:
        statement = statement.where(Building.code == building.upper())
    for word in (q or "").replace("-", " ").split():
        statement = statement.where(
            Building.code.icontains(word, autoescape=True)
            | Building.name.icontains(word, autoescape=True)
            | Room.number.icontains(word, autoescape=True)
        )
    total = session.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    page = session.execute(statement.limit(limit).offset(offset))
    return s.RoomList(
        total=total or 0,
        limit=limit,
        offset=offset,
        results=[_room(service.room_info(r, b)) for r, b in page],
    )


def _find(day: Day, room_id: str) -> RoomDay:
    wanted = room_id.upper()
    match = next((r for r in day.rooms if r.room.slug == wanted), None)
    if match is None:
        raise ApiError(404, "not_found", "That room isn't listed.")
    return match


def _classes(session: Session, dataset: Dataset, room_id: int) -> list[s.ScheduledClass]:
    """The room's weekly classes, with sections that share a slot counted together."""
    rows = session.execute(
        select(Meeting, Section.course_code, Section.title)
        .join(Section, Meeting.section_id == Section.id)
        .where(
            Meeting.room_id == room_id,
            Meeting.term_id == dataset.term.term_id,
            Meeting.is_active,
        )
        .order_by(
            Meeting.weekday,
            Meeting.starts_at,
            Meeting.ends_at,
            Section.course_code,
            Meeting.starts_on,
            Meeting.ends_on,
            Meeting.kind,
        )
    ).all()

    def slot(row) -> tuple:
        m = row[0]
        return (m.weekday, m.starts_at, m.ends_at, row[1], m.starts_on, m.ends_on, m.kind)

    result = []
    for _, group in groupby(rows, key=slot):
        items = list(group)
        m, course, title = items[0]
        result.append(
            s.ScheduledClass(
                weekday=m.weekday,
                starts_at=m.starts_at,
                ends_at=m.ends_at,
                course=course,
                title=title,
                kind=m.kind,
                section_count=len(items),
                starts_on=m.starts_on,
                ends_on=m.ends_on,
            )
        )
    return result


@router.get("/rooms/{room_id}", response_model=s.RoomDetail)
def room_detail(
    session: SessionDep, settings: SettingsDep, dataset: DatasetDep, now: NowDep, room_id: str
):
    day = service.day_cache.get(session, dataset, now.date())
    found = _find(day, room_id)
    all_hours = session.scalars(
        select(BuildingHours)
        .where(
            (BuildingHours.building_id == found.room.building_id)
            | BuildingHours.building_id.is_(None)
        )
        .order_by(BuildingHours.weekday)
    ).all()
    own = [h for h in all_hours if h.building_id is not None]
    return s.RoomDetail(
        meta=_metadata(dataset, day, now, settings),
        room=_room(found.room),
        now=_availability(Match(found.room, service.evaluate(day, found, now), None)),
        week=_classes(session, dataset, found.room.id),
        hours=[
            s.PublishedHours(
                weekday=h.weekday,
                opens=h.opens,
                closes=h.closes,
                building_specific=h.confidence == "building",
                source_url=h.source_url,
            )
            for h in (own or all_hours)
        ],
    )


@router.get("/rooms/{room_id}/timeline", response_model=s.Timeline)
def room_timeline(
    session: SessionDep,
    settings: SettingsDep,
    dataset: DatasetDep,
    now: NowDep,
    room_id: str,
    on: Annotated[date | None, Query(alias="date", description="Defaults to today")] = None,
):
    wanted = on or now.date()
    check_date(wanted)
    day = service.day_cache.get(session, dataset, wanted)
    found = _find(day, room_id)
    classes = []
    if not day.calendar.classes_suspended:
        classes = [
            c
            for c in _classes(session, dataset, found.room.id)
            if c.weekday == wanted.weekday() and c.starts_on <= wanted <= c.ends_on
        ]
    return s.Timeline(
        meta=_metadata(dataset, day, now, settings),
        room=_room(found.room),
        date=wanted,
        bookings_checked=found.bookings_checked,
        segments=[s.TimelineSegment(**vars(x)) for x in found.segments],
        classes=classes,
    )


def _limiter(address: str, settings: Settings) -> presence.Limiter:
    return presence.Limiter(address, settings.api_database_url or settings.database_url)


def _presence(
    session: Session, now: datetime, visitor: str | None, response: Response
) -> s.Presence:
    response.headers["Cache-Control"] = "no-store"
    mine = presence.find(session, visitor, now) if visitor else None
    return s.Presence(
        queried_at=now,
        counts=presence.counts(session, now),
        mine=s.MyCheckIn(**vars(mine)) if mine else None,
    )


@router.get("/presence", response_model=s.Presence)
def get_presence(
    session: SessionDep, now: NowDep, response: Response, visitor: OptionalVisitorDep = None
):
    """How many students say they are in each room right now."""
    return _presence(session, now, visitor, response)


@router.put("/check-in", response_model=s.Presence)
def check_in(
    session: SessionDep,
    dataset: DatasetDep,
    now: NowDep,
    visitor: VisitorDep,
    body: s.CheckInRequest,
    address: Annotated[str, Depends(client_address)],
    settings: SettingsDep,
    response: Response,
):
    """Say you are in a room, leaving any other room. The room must be scheduled free now."""
    day = service.day_cache.get(session, dataset, now.date())
    found = _find(day, body.room_id)
    current = service.evaluate(day, found, now)
    if current.status is not Status.SCHEDULED_FREE:
        raise ApiError(
            409, "room_not_free", "You can only check in while a room is scheduled free."
        )
    limiter = _limiter(address, settings)
    try:
        presence.check_in(session, visitor, found.room.id, now, current.interval_end, limiter)
    except presence.TooManyCheckInsError as exc:
        raise ApiError(
            429, "too_many_check_ins", "Too many check-ins from this network. Try again later."
        ) from exc
    return _presence(session, now, visitor, response)


@router.delete("/check-in", response_model=s.Presence)
def check_out(session: SessionDep, now: NowDep, visitor: VisitorDep, response: Response):
    """Leave the room you checked in to. Does nothing if you weren't in one."""
    presence.leave(session, visitor)
    return _presence(session, now, visitor, response)


@router.get("/push", response_model=s.PushInfo)
def push_info(settings: SettingsDep):
    """The key a browser needs to subscribe to notifications."""
    return s.PushInfo(public_key=push.public_key(settings.cron_secret))


@router.put("/push-subscription", status_code=204)
def subscribe(
    session: SessionDep,
    now: NowDep,
    body: s.PushSubscriptionRequest,
    address: Annotated[str, Depends(client_address)],
    settings: SettingsDep,
):
    """Send alerts to this browser when any of these rooms is about to be scheduled free."""
    if not push.enabled(settings.cron_secret):
        raise ApiError(503, "notifications_off", "Notifications aren't available right now.")
    try:
        push.subscribe(
            session,
            body.endpoint,
            body.keys.p256dh,
            body.keys.auth,
            body.rooms,
            body.min_minutes,
            now,
            _limiter(address, settings),
        )
    except push.InvalidSubscriptionError as exc:
        raise ApiError(422, "invalid_request", "That isn't a usable subscription.") from exc
    except presence.TooManyCheckInsError as exc:
        raise ApiError(
            429, "too_many_subscriptions", "Too many requests from this network. Try again later."
        ) from exc


@router.delete("/push-subscription", status_code=204)
def unsubscribe(session: SessionDep, body: s.PushEndpoint):
    """Stop alerts and delete the subscription."""
    push.unsubscribe(session, body.endpoint)


@router.post("/push-run", include_in_schema=False)
def push_run(
    session: SessionDep,
    settings: SettingsDep,
    now: NowDep,
    authorization: Annotated[str, Header()] = "",
) -> dict[str, int]:
    """Called by Vercel's scheduler. Checked first, so other callers never reach the database."""
    if not push.authorized(authorization, settings.cron_secret):
        raise ApiError(404, "not_found", "Not Found")
    dataset = service.load_dataset(session, settings.terpspace_term)
    day = service.day_cache.get(session, dataset, now.date())
    return push.run(session, day, now, settings.cron_secret, settings.public_url)


@router.post("/usage", status_code=204)
def count_usage(
    session: SessionDep,
    now: NowDep,
    body: s.UsageEvent,
    address: Annotated[str, Depends(client_address)],
    settings: SettingsDep,
):
    """Add to the daily totals. The website never waits for this."""
    usage.record(
        session,
        _limiter(address, settings),
        now,
        later=body.search.later if body.search else None,
        results=body.search.results if body.search else 0,
        building=body.building,
        favorite=body.favorite,
    )
