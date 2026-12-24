"use client";

import { ArrowLeft, ChevronLeft, ChevronRight, ExternalLink } from "lucide-react";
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
import { DayTimeline } from "./day-timeline";
import { DoorPlate, ErrorPanel, Message, Notices } from "./ui";

function statusText(now: RoomAvailability): string {
  switch (now.status) {
    case "scheduled_free":
      return `Scheduled free until ${formatTime(now.interval_end)}`;
    case "scheduled_occupied":
      return now.next_free_start && now.next_free_end
        ? `In class until ${formatTime(now.next_free_start)}, then scheduled free until ${formatTime(now.next_free_end)}`
        : `In class until ${formatTime(now.interval_end)}`;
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
    <section className="rounded-xl border border-line bg-panel p-4">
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
    <Link href={back} className="inline-flex min-h-11 items-center gap-1.5 rounded font-medium">
      <ArrowLeft aria-hidden="true" className="size-4" /> All rooms
    </Link>
  );

  if (detail.error?.status === 404) {
    return (
      <>
        {backLink}
        <div className="mt-2 rounded-xl border border-line bg-panel p-6">
          <h1 className="text-xl font-bold">{roomId} isn&apos;t listed</h1>
          <p className="mt-1 max-w-[60ch] text-muted">
            TerpSpace only lists rooms with a complete class schedule in a building it can identify.
            Labs, residence halls and off-campus rooms are left out.
          </p>
        </div>
      </>
    );
  }
  if (detail.error) {
    return (
      <>
        {backLink}
        <h1 className="sr-only">{roomId}</h1>
        <ErrorPanel message={detail.error.message} onRetry={detail.reload} />
      </>
    );
  }
  if (!detail.data) {
    return (
      <>
        {backLink}
        <h1 className="sr-only">{roomId}</h1>
        <p role="status">Loading this room&apos;s schedule…</p>
      </>
    );
  }

  const { room, now, week, hours, meta } = detail.data;
  const { latitude, longitude } = room.building;
  const others = (building.data?.rooms ?? []).filter((r) => r.id !== room.id);
  const nextDay = timeline.data?.meta.calendar.next_class_day;
  const dayNotice = timeline.data?.meta.calendar.message;
  const weekdays = hours.find((h) => h.weekday === 0);
  const weekend = hours.find((h) => h.weekday === 5);

  return (
    <>
      {backLink}
      <h1 className="mt-1">
        <DoorPlate room={room} large />
        <span className="mt-2 block text-xl font-semibold">{room.building.name}</span>
      </h1>
      <p className="mt-3 text-lg font-semibold">
        <span className="text-muted">Right now: </span>
        {statusText(now)}
      </p>
      <p className="mt-1 max-w-[65ch] text-sm text-muted">
        From the class schedule only. TerpSpace doesn&apos;t collect student reports yet, so nobody
        has confirmed whether the room is empty or unlocked.
      </p>
      <div className="mt-4">
        <Notices items={meta.warnings.filter((w) => w.code !== "special_date")} />
      </div>

      <div className="mt-6 grid items-start gap-4 grid-cols-[minmax(0,1fr)] lg:grid-cols-[3fr_2fr]">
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
              <Message tone="warn">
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
          {timeline.data && <DayTimeline timeline={timeline.data} now={meta.queried_at} />}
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
                : "These are the general hours for university classrooms. They aren't confirmed for this building or room."}
            </p>
            {weekdays && (
              <a
                href={weekdays.source_url}
                className="mt-1 inline-flex min-h-8 items-center gap-1 text-sm underline"
              >
                Source for these hours <ExternalLink aria-hidden="true" className="size-3.5" />
              </a>
            )}
          </Panel>

          <Panel title="About this room">
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
              <dt className="text-muted">Seats</dt>
              <dd>{room.capacity ?? "Unknown"}</dd>
              <dt className="text-muted">Features</dt>
              <dd>{room.features?.join(", ") ?? "Unknown"}</dd>
              <dt className="text-muted">Location</dt>
              <dd>
                {latitude !== null && longitude !== null ? (
                  <a
                    className="underline"
                    href={`https://www.openstreetmap.org/?mlat=${latitude}&mlon=${longitude}#map=18/${latitude}/${longitude}`}
                  >
                    {latitude.toFixed(5)}, {longitude.toFixed(5)}
                  </a>
                ) : (
                  "Unknown"
                )}
              </dd>
            </dl>
            {room.rarely_scheduled && (
              <p className="mt-2 text-sm text-muted">
                This room rarely has classes, so it may be a department room.
              </p>
            )}
          </Panel>

          {others.length > 0 && (
            <Panel title={`More rooms in ${room.building.code}`}>
              <ul className="flex flex-wrap gap-2">
                {others.slice(0, 16).map((r) => (
                  <li key={r.id}>
                    <Link href={`/rooms/${r.id}`} className="button signage">
                      {r.number}
                    </Link>
                  </li>
                ))}
              </ul>
              <Link
                href={`/?building=${encodeURIComponent(room.building.code)}`}
                className="mt-2 inline-flex min-h-11 items-center underline"
              >
                See which are free now
              </Link>
            </Panel>
          )}
        </div>
      </div>

      <div className="mt-4">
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
                      <li key={`${c.starts_at}-${c.ends_at}-${c.course}-${c.kind}-${c.starts_on}`}>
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
    </>
  );
}
