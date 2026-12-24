"use client";

import { ArrowLeft, ChevronLeft, ChevronRight } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { useApi } from "@/lib/api";
import {
  campusParts,
  formatClock,
  formatDay,
  formatTime,
  isDate,
  isTime,
  shiftDay,
  WEEKDAYS,
} from "@/lib/time";
import type { BuildingDetail, RoomAvailability, RoomDetail, Timeline } from "@/lib/types";
import { Band, Body } from "./chrome";
import { DayTimeline } from "./day-timeline";
import { FavoriteButton } from "./favorites";
import { CheckInPanel } from "./presence";
import { ErrorPanel, Message, Notices, RoomName } from "./ui";

function statusText(now: RoomAvailability): string {
  const taken = now.occupied_by === "booking" ? "Booked" : "In class";
  switch (now.status) {
    case "scheduled_free":
      return `Scheduled free until ${formatTime(now.interval_end)}`;
    case "scheduled_occupied":
      return now.next_free_start && now.next_free_end
        ? `${taken} until ${formatTime(now.next_free_start)}, then scheduled free until ${formatTime(now.next_free_end)}`
        : `${taken} until ${formatTime(now.interval_end)}`;
    case "outside_hours":
      return "Outside published classroom hours";
    case "building_access_unknown":
      return "No class listed, but building hours are unknown";
    case "possibly_available_unverified":
      return "No regular classes today, but availability isn't verified";
    default:
      return "Availability unknown today";
  }
}

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-2xl bg-panel p-4 shadow-xs sm:p-5">
      <h2 className="text-lg font-bold">{title}</h2>
      <div className="mt-2">{children}</div>
    </section>
  );
}

export function RoomView({ roomId }: { roomId: string }) {
  const params = useSearchParams();
  const dateParam = params.get("date");
  const timeParam = params.get("time");
  const [picked, setPicked] = useState<string | null>(isDate(dateParam) ? dateParam : null);
  const id = encodeURIComponent(roomId);

  const detail = useApi<RoomDetail>(`/rooms/${id}`, 60_000);
  const today = detail.data ? campusParts(detail.data.meta.queried_at).date : null;
  const date = picked ?? today;
  const timeline = useApi<Timeline>(date ? `/rooms/${id}/timeline?date=${date}` : null);
  const code = detail.data?.room.building.code;
  const building = useApi<BuildingDetail>(code ? `/buildings/${encodeURIComponent(code)}` : null);

  const back =
    isDate(dateParam) && isTime(timeParam)
      ? `/?date=${dateParam}&time=${encodeURIComponent(timeParam)}`
      : "/";
  const backLink = (
    <Link
      href={back}
      className="inline-flex min-h-11 items-center gap-1.5 rounded text-sm font-medium"
    >
      <ArrowLeft aria-hidden="true" className="size-4" /> All rooms
    </Link>
  );

  const plain = (title: string, body: React.ReactNode) => (
    <>
      <Band>
        {backLink}
        <h1 className="text-3xl font-bold">{title}</h1>
      </Band>
      <Body>{body}</Body>
    </>
  );
  if (detail.error?.status === 404) {
    return plain(
      `${roomId} isn't listed`,
      <p className="max-w-[60ch]">
        TerpSpace only lists rooms with a complete class schedule in a building it can identify.
        Labs, residence halls and off-campus rooms are left out.
      </p>,
    );
  }
  const name = roomId.replace("-", " ");
  if (detail.error) {
    return plain(name, <ErrorPanel message={detail.error.message} onRetry={detail.reload} />);
  }
  if (!detail.data) return plain(name, <p role="status">Loading this room&apos;s schedule…</p>);

  const { room, now, week, hours, meta } = detail.data;
  const { latitude, longitude } = room.building;
  const others = (building.data?.rooms ?? []).filter((r) => r.id !== room.id);
  const nextDay = timeline.data?.meta.calendar.next_class_day;
  const dayNotice = timeline.data?.meta.calendar.message;
  const weekdays = hours.find((h) => h.weekday === 0);
  const weekend = hours.find((h) => h.weekday === 5);

  const facts = [
    room.capacity !== null && `${room.capacity} seats`,
    ...(room.features ?? []),
    room.rarely_scheduled && "Rarely has classes, so it may be a department room",
  ].filter(Boolean);

  return (
    <>
      <Band>
        {backLink}
        <h1>
          <span className="block text-5xl leading-none">
            <RoomName room={room} />
          </span>
          <span className="mt-2 block text-lg font-medium text-band-muted">
            {room.building.name}
          </span>
        </h1>
        <p className="mt-3 text-xl font-semibold text-balance">{statusText(now)}</p>
        <div className="mt-3">
          <FavoriteButton roomId={room.id} label />
        </div>
      </Band>
      <Body>
        <div className="space-y-4">
          <CheckInPanel now={now} />
          <Notices
            items={meta.warnings.filter(
              (w) => !["special_date", "unassigned_classes"].includes(w.code),
            )}
          />
          <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[3fr_2fr]">
            <Panel title={date ? `Schedule for ${formatDay(date)}` : "Schedule"}>
              {date && (
                <div className="mb-3 flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    className="button"
                    aria-label="Previous day"
                    onClick={() => setPicked(shiftDay(date, -1))}
                  >
                    <ChevronLeft aria-hidden="true" className="size-5" />
                  </button>
                  <input
                    type="date"
                    aria-label="Schedule date"
                    className="field min-w-0 flex-1"
                    value={date}
                    onChange={(e) => e.target.value && setPicked(e.target.value)}
                  />
                  <button
                    type="button"
                    className="button"
                    aria-label="Next day"
                    onClick={() => setPicked(shiftDay(date, 1))}
                  >
                    <ChevronRight aria-hidden="true" className="size-5" />
                  </button>
                  {date !== today && (
                    <button type="button" className="button" onClick={() => setPicked(null)}>
                      Today
                    </button>
                  )}
                </div>
              )}
              {dayNotice && (
                <div className="mb-3">
                  <Message>
                    {dayNotice}
                    {nextDay && (
                      <button
                        type="button"
                        className="mt-1 block min-h-8 font-semibold underline"
                        onClick={() => setPicked(nextDay)}
                      >
                        Go to {formatDay(nextDay)}
                      </button>
                    )}
                  </Message>
                </div>
              )}
              {timeline.error && (
                <ErrorPanel message={timeline.error.message} onRetry={timeline.reload} />
              )}
              {timeline.loading && !timeline.data && <p role="status">Loading the day…</p>}
              {timeline.data && (
                <>
                  <DayTimeline timeline={timeline.data} now={meta.queried_at} />
                  <p className="mt-3 text-sm text-muted">
                    {timeline.data.bookings_checked && timeline.data.meta.bookings ? (
                      <>
                        Includes club and department bookings, read from the university&apos;s
                        25Live system{" "}
                        {formatDay(campusParts(timeline.data.meta.bookings.read_at).date)}.
                      </>
                    ) : (
                      <>
                        Club and department bookings aren&apos;t checked for this room and date.
                        Student groups can{" "}
                        <a
                          className="underline"
                          href="https://stamp.umd.edu/host_event/how_reserve_space"
                        >
                          book classrooms
                        </a>{" "}
                        from 5 PM on weekdays and 8 AM on weekends.
                      </>
                    )}
                  </p>
                </>
              )}
            </Panel>

            <div className="space-y-4">
              <Panel title="Getting in">
                {weekdays?.opens && weekdays.closes ? (
                  <p>
                    Weekdays {formatClock(weekdays.opens)} to {formatClock(weekdays.closes)}.
                    {weekend && !weekend.opens && " Closed on weekends and university holidays."}
                  </p>
                ) : (
                  <p>Hours unknown.</p>
                )}
                <p className="mt-1 text-sm text-muted">
                  {weekdays?.building_specific
                    ? "Published for this building."
                    : "General classroom hours. They aren't confirmed for this building."}
                  {!facts.length && " Seats and features aren't published."}
                </p>
                {facts.length > 0 && <p className="mt-1 text-sm">{facts.join(". ")}.</p>}
                <p className="mt-1 flex flex-wrap gap-x-4 text-sm">
                  {latitude !== null && longitude !== null && (
                    <a
                      className="inline-flex min-h-11 items-center underline"
                      href={`https://www.openstreetmap.org/?mlat=${latitude}&mlon=${longitude}#map=18/${latitude}/${longitude}`}
                    >
                      Open map
                    </a>
                  )}
                  {weekdays && (
                    <a
                      href={weekdays.source_url}
                      className="inline-flex min-h-11 items-center underline"
                    >
                      Source for hours
                    </a>
                  )}
                </p>
              </Panel>

              {others.length > 0 && (
                <Panel title={`More rooms in ${room.building.code}`}>
                  <ul className="flex flex-wrap gap-2">
                    {others.slice(0, 12).map((r) => (
                      <li key={r.id}>
                        <Link href={`/rooms/${r.id}`} className="button signage">
                          {r.number}
                        </Link>
                      </li>
                    ))}
                  </ul>
                  <Link
                    href={`/?building=${encodeURIComponent(room.building.code)}`}
                    className="mt-2 inline-flex min-h-11 items-center text-sm underline"
                  >
                    See which are free now
                  </Link>
                </Panel>
              )}
            </div>
          </div>

          <Panel title={`Weekly classes, ${meta.term.name}`}>
            <div className="grid gap-x-6 gap-y-4 sm:grid-cols-2 lg:grid-cols-5">
              {WEEKDAYS.map((name, weekday) => {
                const classes = week.filter((c) => c.weekday === weekday);
                if (weekday > 4 && !classes.length) return null;
                return (
                  <section key={name}>
                    <h3 className="border-b border-line pb-1 font-semibold">{name}</h3>
                    {classes.length === 0 && (
                      <p className="mt-2 text-sm text-muted">No classes listed</p>
                    )}
                    <ul className="mt-2 space-y-2 text-sm">
                      {classes.map((c) => (
                        <li
                          key={`${c.starts_at}-${c.ends_at}-${c.course}-${c.kind}-${c.starts_on}`}
                        >
                          <span className="block font-medium">
                            {formatClock(c.starts_at)} to {formatClock(c.ends_at)}
                          </span>
                          <span className="text-muted">
                            {c.course}
                            {c.title && ` ${c.title}`}
                            {(c.starts_on !== meta.term.starts_on ||
                              c.ends_on !== meta.term.ends_on) &&
                              ` (${formatDay(c.starts_on)} to ${formatDay(c.ends_on)})`}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </section>
                );
              })}
            </div>
          </Panel>
        </div>
      </Body>
    </>
  );
}
