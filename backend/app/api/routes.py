import logging
from datetime import date, datetime, time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import AwareDatetime
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app import presence, presence_store, push, refresh, usage
from app.api import schemas as s
from app.api.errors import ApiError
from app.availability import service
from app.availability.engine import Access, Status
from app.availability.service import Dataset, Day, Match, RoomDay, RoomInfo, Schedule
from app.config import Settings, get_settings
from app.db import get_engine, get_session
from app.ingestion.pipeline import IngestionError, safe_message
from app.providers.base import ProviderError, ScheduleProvider
from app.providers.umdio import UmdioProvider
from app.store import Store, StoreError, get_store
from app.timeutils import CAMPUS_TZ, NonexistentLocalTimeError, localize

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")
SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
StoreDep = Annotated[Store | None, Depends(get_store)]
MAX_RESULTS = 1000
MAX_OFFSET = 100_000


def campus_now(settings: SettingsDep) -> datetime:
    fixed = settings.terpspace_fixed_now
    if fixed is None:
        return datetime.now(CAMPUS_TZ)
    return fixed.replace(tzinfo=CAMPUS_TZ) if fixed.tzinfo is None else fixed.astimezone(CAMPUS_TZ)


def get_schedule(session: SessionDep, store: StoreDep, settings: SettingsDep) -> Schedule:
    return service.schedules.get(session, store, settings.terpspace_term)


def get_provider() -> ScheduleProvider:
    return UmdioProvider()


NowDep = Annotated[datetime, Depends(campus_now)]
ScheduleDep = Annotated[Schedule, Depends(get_schedule)]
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
        doubt=room.doubt,
    )


def _availability(match: Match) -> s.RoomAvailability:
    result = match.availability
    flags: list[s.Flag] = []
    if result.access is not Access.BUILDING_HOURS:
        flags.append("access_not_confirmed")
    if match.room.doubt:
        flags.append("may_not_be_usable")
    return s.RoomAvailability(
        room=_room(match.room),
        distance_meters=match.distance_meters,
        flags=flags,
        **vars(result),
    )


def _search(
    schedule: Schedule,
    settings: Settings,
    now: datetime,
    at: datetime,
    filters: Filters,
) -> s.AvailabilityList:
    day = schedule.day(at.date())
    matches = service.find_rooms(day, at, **filters.search)
    meta = _metadata(schedule.dataset, day, now, settings)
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
    settings: SettingsDep,
    schedule: ScheduleDep,
    now: NowDep,
    filters: FiltersDep,
    response: Response,
):
    """Rooms scheduled to be free at the current campus time."""
    response.headers["Cache-Control"] = "private, max-age=15"
    return _search(schedule, settings, now, now, filters)


@router.get("/free-at", response_model=s.AvailabilityList)
def free_at(
    settings: SettingsDep,
    schedule: ScheduleDep,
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
    return _search(schedule, settings, now, at, filters)


@router.get("/metadata", response_model=s.Metadata)
def metadata(settings: SettingsDep, schedule: ScheduleDep, now: NowDep):
    day = schedule.day(now.date())
    return _metadata(schedule.dataset, day, now, settings)


@router.get("/buildings", response_model=s.BuildingList)
def buildings(
    schedule: ScheduleDep,
    q: Annotated[str | None, Query(max_length=80)] = None,
):
    """Buildings with at least one listed room."""
    found: dict[str, list[RoomInfo]] = {}
    for room in schedule.rooms:
        if not q or any(
            q.casefold() in t.casefold() for t in (room.building_name, room.building_code)
        ):
            found.setdefault(room.building_code, []).append(room)
    results = [_building(rooms) for rooms in found.values()]
    return s.BuildingList(total=len(results), results=results)


def _building(rooms: list[RoomInfo]) -> s.BuildingSummary:
    first = rooms[0]
    return s.BuildingSummary(
        code=first.building_code,
        name=first.building_name,
        latitude=first.latitude,
        longitude=first.longitude,
        room_count=len(rooms),
    )


@router.get("/buildings/{code}", response_model=s.BuildingDetail)
def building_detail(schedule: ScheduleDep, code: str):
    rooms = [r for r in schedule.rooms if r.building_code == code.upper()]
    if not rooms:
        raise ApiError(404, "not_found", "No listed rooms in that building.")
    return s.BuildingDetail(**_building(rooms).model_dump(), rooms=[_room(r) for r in rooms])


@router.get("/rooms", response_model=s.RoomList)
def rooms(
    schedule: ScheduleDep,
    q: Annotated[str | None, Query(max_length=80)] = None,
    building: Annotated[str | None, Query(max_length=16)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
):
    found = [
        r
        for r in schedule.rooms
        if (not building or r.building_code == building.upper()) and r.matches(q or "")
    ]
    return s.RoomList(
        total=len(found),
        limit=limit,
        offset=offset,
        results=[_room(r) for r in found[offset : offset + limit]],
    )


def _find(day: Day, room_id: str) -> RoomDay:
    wanted = room_id.upper()
    match = next((r for r in day.rooms if r.room.slug == wanted), None)
    if match is None:
        raise ApiError(404, "not_found", "That room isn't listed.")
    return match


def _classes(schedule: Schedule, room_id: int) -> list[s.ScheduledClass]:
    """The room's weekly classes, with sections that share a slot counted together."""
    return [
        s.ScheduledClass(
            weekday=c.weekday,
            starts_at=c.starts_at,
            ends_at=c.ends_at,
            course=c.course,
            title=c.title,
            kind=c.kind,
            section_count=c.section_count,
            starts_on=c.starts_on,
            ends_on=c.ends_on,
        )
        for c in schedule.classes.get(room_id, ())
    ]


@router.get("/rooms/{room_id}", response_model=s.RoomDetail)
def room_detail(settings: SettingsDep, schedule: ScheduleDep, now: NowDep, room_id: str):
    day = schedule.day(now.date())
    found = _find(day, room_id)
    all_hours = [
        h
        for h in schedule.hours
        if h.building_id is None or h.building_id == found.room.building_id
    ]
    own = [h for h in all_hours if h.building_id is not None]
    return s.RoomDetail(
        meta=_metadata(schedule.dataset, day, now, settings),
        room=_room(found.room),
        now=_availability(Match(found.room, service.evaluate(day, found, now), None)),
        week=_classes(schedule, found.room.id),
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
    schedule: ScheduleDep,
    now: NowDep,
    room_id: str,
    on: Annotated[date | None, Query(alias="date", description="Defaults to today")] = None,
):
    wanted = on or now.date()
    check_date(wanted)
    day = schedule.day(wanted)
    found = _find(day, room_id)
    classes = []
    if not day.calendar.classes_suspended:
        classes = [
            c
            for c in _classes(schedule, found.room.id)
            if c.weekday == wanted.weekday() and c.starts_on <= wanted <= c.ends_on
        ]
    return s.Timeline(
        meta=_metadata(schedule.dataset, day, now, settings),
        room=_room(found.room),
        date=wanted,
        bookings_checked=found.bookings_checked,
        segments=[s.TimelineSegment(**vars(x)) for x in found.segments],
        classes=classes,
    )


def _too_many() -> ApiError:
    return ApiError(
        429, "too_many_check_ins", "Too many check-ins from this network. Try again later."
    )


def _too_many_subscriptions() -> ApiError:
    return ApiError(
        429, "too_many_subscriptions", "Too many requests from this network. Try again later."
    )


def _limiter(address: str, settings: Settings) -> presence.Limiter:
    return presence.Limiter(address, settings.api_database_url or settings.database_url)


def _presence(
    session: Session,
    check_ins: presence_store.CheckIns | None,
    now: datetime,
    visitor: str | None,
    response: Response,
) -> s.Presence:
    """From the shared store's check-ins if there is a store, or else from the database."""
    response.headers["Cache-Control"] = "no-store"
    if check_ins:
        counts = check_ins.counts(now)
        mine = check_ins.find(visitor, now) if visitor else None
    else:
        counts = presence.counts(session, now)
        mine = presence.find(session, visitor, now) if visitor else None
    return s.Presence(
        queried_at=now,
        counted_at=check_ins.read_at if check_ins else now,
        counts=counts,
        mine=s.MyCheckIn(**vars(mine)) if mine else None,
    )


@router.get("/presence", response_model=s.Presence)
def get_presence(
    session: SessionDep,
    store: StoreDep,
    now: NowDep,
    response: Response,
    address: Annotated[str, Depends(client_address)],
    settings: SettingsDep,
    visitor: OptionalVisitorDep = None,
    since: Annotated[
        AwareDatetime | None,
        Query(description="counted_at of the caller's latest change, if recent"),
    ] = None,
):
    """How many students say they are in each room right now."""
    check_ins = (
        presence_store.read(store, _limiter(address, settings), now, since) if store else None
    )
    return _presence(session, check_ins, now, visitor, response)


@router.put("/check-in", response_model=s.Presence)
def check_in(
    session: SessionDep,
    store: StoreDep,
    schedule: ScheduleDep,
    now: NowDep,
    visitor: VisitorDep,
    body: s.CheckInRequest,
    address: Annotated[str, Depends(client_address)],
    settings: SettingsDep,
    response: Response,
):
    """Say you are in a room, leaving any other room. The room must be scheduled free now."""
    day = schedule.day(now.date())
    found = _find(day, body.room_id)
    current = service.evaluate(day, found, now)
    if current.status is not Status.SCHEDULED_FREE:
        raise ApiError(
            409, "room_not_free", "You can only check in while a room is scheduled free."
        )
    limiter = _limiter(address, settings)
    until, check_ins = current.interval_end, None
    try:
        if store:
            check_ins = presence_store.check_in(store, visitor, found.room, now, until, limiter)
        else:
            presence.check_in(session, visitor, found.room.id, now, until, limiter)
    except presence.TooManyCheckInsError as exc:
        raise _too_many() from exc
    return _presence(session, check_ins, now, visitor, response)


@router.delete("/check-in", response_model=s.Presence)
def check_out(
    session: SessionDep,
    store: StoreDep,
    now: NowDep,
    visitor: VisitorDep,
    response: Response,
    address: Annotated[str, Depends(client_address)],
    settings: SettingsDep,
):
    """Leave the room you checked in to. Does nothing if you weren't in one."""
    check_ins = None
    if store:
        try:
            check_ins = presence_store.leave(store, visitor, now, _limiter(address, settings))
        except presence.TooManyCheckInsError as exc:
            raise _too_many() from exc
    else:
        presence.leave(session, visitor)
    return _presence(session, check_ins, now, visitor, response)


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
        raise _too_many_subscriptions() from exc


@router.delete("/push-subscription", status_code=204)
def unsubscribe(
    session: SessionDep,
    store: StoreDep,
    now: NowDep,
    body: s.PushEndpoint,
    address: Annotated[str, Depends(client_address)],
    settings: SettingsDep,
):
    """Stop alerts and delete the subscription."""
    limiter, limit = _limiter(address, settings), (push.PER_NETWORK, "push off")
    try:
        try:
            # In the store if there is one, so refusing doesn't wake the database.
            if store:
                presence_store.count(store, limiter, now, *limit)
            else:
                limiter.count(session, now, limit)
        except StoreError:
            limiter.count(session, now, limit)
    except presence.TooManyCheckInsError as exc:
        raise _too_many_subscriptions() from exc
    push.unsubscribe(session, body.endpoint)


@router.post("/push-run", include_in_schema=False)
def push_run(
    session: SessionDep,
    store: StoreDep,
    settings: SettingsDep,
    now: NowDep,
    authorization: Annotated[str, Header()] = "",
) -> dict[str, int]:
    """Called by Vercel's scheduler. Checked first, so other callers never reach the database."""
    if not push.authorized(authorization, settings.cron_secret):
        raise ApiError(404, "not_found", "Not Found")
    # The database is awake for this anyway, so other work that needs it is done now too.
    schedule = service.schedules.renew(session, store, settings.terpspace_term)
    counts = push.run(
        session, schedule.day(now.date()), now, settings.cron_secret, settings.public_url
    )
    if store:
        try:
            usage.move(session, store)
        except StoreError:
            log.warning("usage totals not moved, they stay for the next run")
    return counts


@router.post("/refresh", include_in_schema=False)
def refresh_schedule(
    session: SessionDep,
    store: StoreDep,
    settings: SettingsDep,
    engine: Annotated[Engine, Depends(get_engine)],
    provider: Annotated[ScheduleProvider, Depends(get_provider)],
    authorization: Annotated[str, Header()] = "",
) -> dict[str, str]:
    """Called by Vercel's scheduler every morning. Uses the owner's login, as it writes classes."""
    if not push.authorized(authorization, settings.cron_secret):
        raise ApiError(404, "not_found", "Not Found")
    try:
        result = refresh.run(
            engine, session, store, provider, settings.terpspace_term, settings.bookings
        )
    except (IngestionError, ProviderError) as exc:
        raise ApiError(502, "refresh_failed", safe_message(exc)) from exc
    return {"result": result}


@router.post("/usage", status_code=204)
def count_usage(
    session: SessionDep,
    store: StoreDep,
    schedule: ScheduleDep,
    now: NowDep,
    body: s.UsageEvent,
    address: Annotated[str, Depends(client_address)],
    settings: SettingsDep,
):
    """Add to the daily totals. The website never waits for this."""
    # Unknown names are ignored, so nothing made up by a visitor is stored.
    codes, slugs = {r.building_code for r in schedule.rooms}, {r.slug for r in schedule.rooms}
    usage.record(
        session,
        # Alert runs empty the store, so without them the totals go straight to the database.
        store if push.enabled(settings.cron_secret) else None,
        _limiter(address, settings),
        now,
        later=body.search.later if body.search else None,
        results=body.search.results if body.search else 0,
        building=body.building if body.building in codes else None,
        favorite=body.favorite if body.favorite in slugs else None,
    )
