"use client";

import { Search, SlidersHorizontal } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useDeferredValue, useMemo, useState } from "react";
import { useApi } from "@/lib/api";
import { isFree, type Position, selectRooms, type Sort } from "@/lib/rooms";
import { campusParts, formatClock, formatDay, formatTime, isDate, isTime } from "@/lib/time";
import type { AvailabilityList, BuildingList } from "@/lib/types";
import { Band, Body } from "./chrome";
import { InstallTip } from "./install-tip";
import { RoomCard } from "./room-card";
import { ErrorPanel, Notices } from "./ui";

const PAGE = 30;
const DURATIONS = [
  [0, "Any length"],
  [30, "30 min or more"],
  [60, "1 hour or more"],
  [120, "2 hours or more"],
  [180, "3 hours or more"],
] as const;

function update(changes: Record<string, string | null>) {
  const params = new URLSearchParams(window.location.search);
  for (const [key, value] of Object.entries(changes)) {
    if (value) params.set(key, value);
    else params.delete(key);
  }
  const query = params.toString();
  window.history.replaceState(null, "", query ? `?${query}` : window.location.pathname);
}

export function Finder() {
  const params = useSearchParams();
  const date = params.get("date");
  const time = params.get("time");
  const chosen = isDate(date) && isTime(time) ? { date, time } : null;
  const badTime = (date !== null || time !== null) && !chosen;

  const query = params.get("q") ?? "";
  // The box keeps its own text so typing never waits on the URL.
  const [text, setText] = useState(query);
  const building = params.get("building") ?? "";
  const minMinutes = Number(params.get("min")) || 0;
  const includeLater = params.get("later") === "1";
  const sortParam = params.get("sort");
  const [position, setPosition] = useState<Position | null>(null);
  const [locating, setLocating] = useState(false);
  const [locationError, setLocationError] = useState<string | null>(null);
  const [shown, setShown] = useState(PAGE);
  const [showFilters, setShowFilters] = useState(false);
  const sort: Sort =
    sortParam === "building"
      ? "building"
      : sortParam === "nearest" && position
        ? "nearest"
        : "longest";

  const common = "limit=1000&include_occupied=true";
  const rooms = useApi<AvailabilityList>(
    chosen
      ? `/free-at?date=${chosen.date}&time=${encodeURIComponent(chosen.time)}&${common}`
      : `/free-now?${common}`,
    chosen ? undefined : 60_000,
  );
  const buildings = useApi<BuildingList>("/buildings");

  const deferredQuery = useDeferredValue(query);
  const listed = useMemo(
    () =>
      selectRooms(rooms.data?.results ?? [], {
        query: deferredQuery,
        building,
        minMinutes,
        sort,
        includeLater,
        position,
      }),
    [rooms.data, deferredQuery, building, minMinutes, sort, includeLater, position],
  );

  function change(changes: Record<string, string | null>) {
    setShown(PAGE);
    update(changes);
  }

  function pickTime(part: { date?: string; time?: string }) {
    const base = chosen ?? campusParts(rooms.data?.at ?? new Date());
    change({ date: part.date || base.date, time: part.time || base.time });
  }

  function locate() {
    setLocationError(null);
    if (!navigator.geolocation) {
      setLocationError("This browser can't share a location.");
      return;
    }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        setLocating(false);
        setPosition({ latitude: coords.latitude, longitude: coords.longitude });
        change({ sort: "nearest" });
      },
      (error) => {
        setLocating(false);
        setLocationError(
          error.code === error.PERMISSION_DENIED
            ? "Location is off for this site. Everything else still works."
            : "Your location couldn't be found. Everything else still works.",
        );
      },
      { timeout: 10_000, maximumAge: 300_000 },
    );
  }

  const meta = rooms.data?.meta;
  const freeCount = listed.filter(isFree).length;
  const laterCount = listed.length - freeCount;
  const activeFilters = [building, minMinutes, includeLater].filter(Boolean).length;
  const filtered = Boolean(query || building || minMinutes);
  const nextDay = meta?.calendar.next_class_day;
  const linkQuery = chosen ? `?date=${chosen.date}&time=${encodeURIComponent(chosen.time)}` : "";

  const whenTab = (on: boolean) =>
    `min-h-11 rounded-lg px-4 font-semibold ${on ? "bg-white text-[#12201b]" : "text-band-ink"}`;

  return (
    <>
      <Band>
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-2 lg:items-center lg:gap-10">
          <div>
            <h1 id="results" className="text-3xl leading-tight font-bold text-balance sm:text-4xl">
              {chosen
                ? `Study spaces for ${formatDay(chosen.date)} at ${formatClock(chosen.time)}`
                : "Study spaces available now"}
            </h1>
            <p aria-live="polite" className="mt-1 text-band-muted sm:text-lg">
              {rooms.data &&
                `${freeCount} ${freeCount === 1 ? "room" : "rooms"} scheduled free${
                  laterCount ? `, ${laterCount} free later` : ""
                }`}
              {!rooms.data && rooms.loading && "Checking the class schedule…"}
            </p>
          </div>

          <div role="search" aria-label="Find a room" className="space-y-2">
            <div className="relative text-ink">
              <Search
                aria-hidden="true"
                className="pointer-events-none absolute top-1/2 left-3.5 size-5 -translate-y-1/2 text-muted"
              />
              <input
                type="search"
                aria-label="Search by building or room"
                placeholder="Building or room"
                className="field h-12 border-transparent pl-11 placeholder:text-muted"
                autoComplete="off"
                maxLength={80}
                value={text}
                onChange={(e) => {
                  setText(e.target.value);
                  change({ q: e.target.value });
                }}
              />
            </div>
            <div className="flex flex-wrap gap-2">
              <div
                role="group"
                aria-label="When"
                className="flex shrink-0 rounded-lg bg-white/15 max-sm:w-full max-sm:*:flex-1"
              >
                <button
                  type="button"
                  aria-pressed={!chosen}
                  className={whenTab(!chosen)}
                  onClick={() => change({ date: null, time: null })}
                >
                  Now
                </button>
                <button
                  type="button"
                  aria-pressed={Boolean(chosen)}
                  className={whenTab(Boolean(chosen))}
                  onClick={() => !chosen && pickTime({})}
                >
                  Another time
                </button>
              </div>
              {chosen && (
                <div className="grid min-w-0 flex-1 grid-cols-[1.15fr_1fr] gap-2 text-ink">
                  <input
                    type="date"
                    aria-label="Date"
                    className="field min-w-0 border-transparent px-2"
                    value={chosen.date}
                    onChange={(e) => e.target.value && pickTime({ date: e.target.value })}
                  />
                  <input
                    type="time"
                    aria-label="Time"
                    className="field min-w-0 border-transparent px-2"
                    value={chosen.time}
                    onChange={(e) => e.target.value && pickTime({ time: e.target.value })}
                  />
                </div>
              )}
            </div>
          </div>
        </div>
      </Band>

      <Body>
        <InstallTip />
        <section aria-labelledby="results" className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <button
              type="button"
              aria-expanded={showFilters}
              aria-controls="filters"
              className="button text-sm"
              onClick={() => setShowFilters((open) => !open)}
            >
              <SlidersHorizontal aria-hidden="true" className="size-4" />
              Filters{activeFilters > 0 && ` (${activeFilters})`}
            </button>
            <select
              className="field w-auto min-w-0 text-sm font-semibold"
              aria-label="Sort by"
              value={locating ? "nearest" : sort}
              onChange={(e) => {
                if (e.target.value === "nearest") return locate();
                setPosition(null);
                change({ sort: e.target.value === "longest" ? null : e.target.value });
              }}
            >
              <option value="longest">Longest free</option>
              <option value="nearest">Nearest to me</option>
              <option value="building">Building name</option>
            </select>
          </div>

          <div id="filters" hidden={!showFilters} className="rounded-2xl bg-panel p-4 shadow-xs">
            <div className="grid gap-3 sm:grid-cols-3 sm:items-end">
              <label className="min-w-0 text-sm font-medium">
                Free for
                <select
                  className="field mt-1"
                  aria-label="Free for"
                  value={minMinutes}
                  onChange={(e) => change({ min: e.target.value === "0" ? null : e.target.value })}
                >
                  {DURATIONS.map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="min-w-0 text-sm font-medium">
                Building
                <select
                  className="field mt-1"
                  aria-label="Building"
                  value={building}
                  onChange={(e) => change({ building: e.target.value })}
                >
                  <option value="">All buildings</option>
                  {buildings.data?.results.map((b) => (
                    <option key={b.code} value={b.code}>
                      {b.name} ({b.code})
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex min-h-11 items-center gap-2.5 text-sm font-medium">
                <input
                  type="checkbox"
                  className="size-5 accent-(--brand)"
                  checked={includeLater}
                  onChange={(e) => change({ later: e.target.checked ? "1" : null })}
                />
                Include rooms free later that day
              </label>
            </div>
          </div>

          {(locating || position) && (
            <p role="status" className="text-sm text-muted">
              {locating ? "Finding you. " : ""}Your location stays in this browser.
            </p>
          )}
          {locationError && (
            <p role="status" className="text-sm text-alert">
              {locationError}
            </p>
          )}
          {badTime && (
            <p role="alert" className="text-sm text-alert">
              The date or time in this link isn&apos;t valid, so this shows rooms for now.
            </p>
          )}
          {meta && <Notices items={meta.warnings.filter((w) => w.code !== "unassigned_classes")} />}
          {rooms.error && <ErrorPanel message={rooms.error.message} onRetry={rooms.reload} />}
          {!rooms.data && rooms.loading && <Skeleton />}

          {rooms.data && listed.length === 0 && (
            <div className="rounded-2xl bg-panel p-6 shadow-xs">
              <h2 className="text-lg font-semibold">
                {meta && !meta.calendar.timetable_applies
                  ? "No room list for this date"
                  : filtered
                    ? "No rooms match"
                    : "No rooms are scheduled free at this time"}
              </h2>
              <p className="mt-1 max-w-[60ch] text-muted">
                {meta && !meta.calendar.timetable_applies
                  ? nextDay
                    ? `Classes next meet on ${formatDay(nextDay)}. You can look at rooms for that day now.`
                    : "Pick a date while classes are in session."
                  : filtered
                    ? "Try a shorter time, another building, or a different search."
                    : "Try a weekday between 7 AM and 10 PM."}
              </p>
              <div className="mt-4 flex flex-wrap gap-2">
                {nextDay && (
                  <button
                    type="button"
                    className="button button-main"
                    onClick={() => change({ date: nextDay, time: "10:00" })}
                  >
                    See {formatDay(nextDay)} at 10:00 AM
                  </button>
                )}
                {filtered && (
                  <button
                    type="button"
                    className="button"
                    onClick={() => {
                      setText("");
                      change({ q: null, building: null, min: null });
                    }}
                  >
                    Clear filters
                  </button>
                )}
              </div>
            </div>
          )}

          {listed.length > 0 && (
            <>
              <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {listed.slice(0, shown).map((item) => (
                  <RoomCard
                    key={item.room.id}
                    item={item}
                    linkQuery={linkQuery}
                    showPeople={!chosen}
                  />
                ))}
              </ul>
              {listed.length > shown && (
                <button
                  type="button"
                  className="button w-full"
                  onClick={() => setShown((n) => n + PAGE)}
                >
                  Show {Math.min(PAGE, listed.length - shown)} more of {listed.length} rooms
                </button>
              )}
            </>
          )}
          {meta && (
            <p className="max-w-[75ch] pt-2 text-sm text-muted">
              From class schedules read {formatDay(campusParts(meta.data.data_as_of).date)} at{" "}
              {formatTime(meta.data.data_as_of)}. Building hours are mostly general ones, so a room
              may be locked. {!chosen && "Student counts are self-reported. "}
              {meta.warnings.find((w) => w.code === "unassigned_classes")?.message}{" "}
              <button type="button" className="font-semibold underline" onClick={rooms.reload}>
                Refresh
              </button>
            </p>
          )}
        </section>
      </Body>
    </>
  );
}

export function Skeleton() {
  return (
    <div aria-hidden="true" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {Array.from({ length: 6 }, (_, i) => (
        <div key={i} className="h-36 rounded-2xl bg-panel motion-safe:animate-pulse" />
      ))}
    </div>
  );
}
