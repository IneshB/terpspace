"use client";

import { LocateFixed, RotateCw, Search, SlidersHorizontal, X } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useDeferredValue, useMemo, useState } from "react";
import { useApi } from "@/lib/api";
import { isFree, type Position, selectRooms, type Sort } from "@/lib/rooms";
import { campusParts, formatClock, formatDay, formatTime, isDate, isTime } from "@/lib/time";
import type { AvailabilityList, BuildingList } from "@/lib/types";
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
  const activeFilters = [building, minMinutes, sort !== "longest", includeLater].filter(
    Boolean,
  ).length;
  const filtered = Boolean(query || building || minMinutes);
  const nextDay = meta?.calendar.next_class_day;
  const shownTime = chosen ?? (rooms.data ? campusParts(rooms.data.at) : null);
  const linkQuery = chosen ? `?date=${chosen.date}&time=${encodeURIComponent(chosen.time)}` : "";

  return (
    <>
      <section
        aria-label="Find a room"
        className="rounded-xl border border-line bg-panel p-3 sm:p-4"
      >
        <div className="relative">
          <Search
            aria-hidden="true"
            className="pointer-events-none absolute top-1/2 left-3 size-5 -translate-y-1/2 text-muted"
          />
          <input
            type="search"
            aria-label="Search by building or room"
            placeholder="Building or room (ESJ 2208)"
            className="field pl-10 placeholder:text-muted"
            autoComplete="off"
            maxLength={80}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              change({ q: e.target.value });
            }}
          />
        </div>

        <fieldset className="mt-2 grid grid-cols-[auto_1.05fr_1fr] items-end gap-1.5 sm:gap-2">
          <legend className="sr-only">When</legend>
          <button
            type="button"
            aria-pressed={!chosen}
            onClick={() => change({ date: null, time: null })}
            className={`button ${chosen ? "" : "border-plate bg-plate text-plate-ink"}`}
          >
            Now
          </button>
          <label className="min-w-0 text-sm font-medium">
            Date
            <input
              type="date"
              className="field mt-0.5 min-w-0 px-1.5 sm:px-3"
              value={shownTime?.date ?? ""}
              onChange={(e) => e.target.value && pickTime({ date: e.target.value })}
            />
          </label>
          <label className="min-w-0 text-sm font-medium">
            Time
            <input
              type="time"
              className="field mt-0.5 min-w-0 px-1.5 sm:px-3"
              value={shownTime?.time ?? ""}
              onChange={(e) => e.target.value && pickTime({ time: e.target.value })}
            />
          </label>
        </fieldset>

        <button
          type="button"
          aria-expanded={showFilters}
          aria-controls="more-filters"
          className="mt-1 -mb-1 flex min-h-11 items-center gap-2 text-sm font-semibold sm:hidden"
          onClick={() => setShowFilters((open) => !open)}
        >
          <SlidersHorizontal aria-hidden="true" className="size-4" />
          {showFilters ? "Hide filters" : "Filters and sorting"}
          {activeFilters > 0 && ` (${activeFilters} on)`}
        </button>

        <div id="more-filters" className={showFilters ? "" : "max-sm:hidden"}>
          <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-3">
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
            <label className="col-span-2 min-w-0 text-sm font-medium sm:col-span-1">
              Sort by
              <select
                className="field mt-1"
                aria-label="Sort by"
                value={sort}
                onChange={(e) => {
                  if (e.target.value === "nearest" && !position) locate();
                  else change({ sort: e.target.value === "longest" ? null : e.target.value });
                }}
              >
                <option value="longest">Longest free time</option>
                <option value="nearest">Nearest to me</option>
                <option value="building">Building name</option>
              </select>
            </label>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
            <label className="flex min-h-11 items-center gap-2.5 text-sm font-medium">
              <input
                type="checkbox"
                className="size-5 accent-(--red)"
                checked={includeLater}
                onChange={(e) => change({ later: e.target.checked ? "1" : null })}
              />
              Show rooms free later that day
            </label>
            {position ? (
              <button
                type="button"
                className="button text-sm"
                onClick={() => {
                  setPosition(null);
                  change({ sort: null });
                }}
              >
                <X aria-hidden="true" className="size-4" /> Stop using my location
              </button>
            ) : (
              <button type="button" className="button text-sm" onClick={locate} disabled={locating}>
                <LocateFixed aria-hidden="true" className="size-4" />
                {locating ? "Finding you…" : "Use my location"}
              </button>
            )}
          </div>
          <p className="mt-1 text-xs text-muted">
            Your location is used in this browser to work out distances. It is never sent to
            TerpSpace.
          </p>
        </div>
        {locationError && (
          <p role="status" className="mt-2 text-sm text-red">
            {locationError}
          </p>
        )}
      </section>

      <section aria-labelledby="results" className="mt-4 sm:mt-6">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h1 id="results" className="text-xl font-bold text-balance sm:text-2xl">
              {chosen
                ? `Study spaces for ${formatDay(chosen.date)} at ${formatClock(chosen.time)}`
                : "Study spaces available now"}
            </h1>
            <p aria-live="polite" className="font-medium">
              {rooms.data &&
                `${freeCount} ${freeCount === 1 ? "room" : "rooms"} scheduled free${
                  laterCount ? `, ${laterCount} free later` : ""
                }`}
              {!rooms.data && rooms.loading && "Checking the class schedule…"}
            </p>
            <p className="mt-1 max-w-[65ch] text-sm text-muted">
              Based on class schedules. Nobody has checked if rooms are empty or unlocked.
            </p>
          </div>
          <button type="button" className="button shrink-0" onClick={rooms.reload}>
            <RotateCw
              aria-hidden="true"
              className={`size-4 ${rooms.loading ? "motion-safe:animate-spin" : ""}`}
            />
            <span className="max-sm:sr-only">Refresh</span>
          </button>
        </div>

        <div className="mt-3 space-y-3">
          {badTime && (
            <p role="alert" className="text-sm text-red">
              The date or time in this link isn&apos;t valid, so this shows rooms for now.
            </p>
          )}
          {meta && <Notices items={meta.warnings.filter((w) => w.code !== "unassigned_classes")} />}
          {rooms.error && <ErrorPanel message={rooms.error.message} onRetry={rooms.reload} />}
          {!rooms.data && rooms.loading && <Skeleton />}

          {rooms.data && listed.length === 0 && (
            <div className="rounded-xl border border-line bg-panel p-6">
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
                    className="button border-plate bg-plate text-plate-ink"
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
                  <RoomCard key={item.room.id} item={item} linkQuery={linkQuery} />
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
            <p className="text-sm text-muted">
              Schedule read {formatDay(campusParts(meta.data.data_as_of).date)} at{" "}
              {formatTime(meta.data.data_as_of)}. {meta.eligible_rooms} rooms checked.{" "}
              {meta.warnings.find((w) => w.code === "unassigned_classes")?.message}
            </p>
          )}
        </div>
      </section>
    </>
  );
}

export function Skeleton() {
  return (
    <div aria-hidden="true" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {Array.from({ length: 6 }, (_, i) => (
        <div
          key={i}
          className="h-56 rounded-xl border border-line bg-panel motion-safe:animate-pulse"
        />
      ))}
    </div>
  );
}
