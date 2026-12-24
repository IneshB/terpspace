"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useMemo, useRef, useState } from "react";
import { useApi } from "@/lib/api";
import { groupByBuilding } from "@/lib/rooms";
import { formatClock, formatDay, formatTime } from "@/lib/time";
import type { AvailabilityList, BuildingList } from "@/lib/types";
import { count, useCountSearch } from "@/lib/usage";
import { Band, Body } from "./chrome";
import { ErrorPanel, Notices, RoomName } from "./ui";
import { updateParams, useWhen, WhenControl } from "./when";

const CampusMap = dynamic(() => import("./campus-map"), {
  ssr: false,
  loading: () => <div className="h-[45svh] min-h-72 rounded-2xl bg-panel lg:h-[70svh]" />,
});
const SHOWN = 8;

export function MapView() {
  const when = useWhen();
  const { chosen, linkQuery } = when;
  const rooms = useApi<AvailabilityList>(when.path, chosen ? undefined : 60_000);
  const all = useApi<BuildingList>("/buildings");
  const [selected, setSelected] = useState<string | null>(null);
  // A building tapped on the map goes to the top of the list, next to the map.
  const [first, setFirst] = useState<string | null>(null);
  const list = useRef<HTMLUListElement>(null);

  const buildings = useMemo(
    () => (rooms.data && all.data ? groupByBuilding(all.data.results, rooms.data.results) : []),
    [rooms.data, all.data],
  );
  const choose = useCallback((code: string) => {
    setSelected(code);
    count({ building: code });
    setFirst(code);
    list.current?.scrollTo({ top: 0 });
  }, []);

  const ordered = buildings.toSorted((a, b) => Number(b.code === first) - Number(a.code === first));
  const meta = rooms.data?.meta;
  const nextDay = meta?.calendar.next_class_day;
  const total = buildings.reduce((sum, b) => sum + b.free.length, 0);
  const error = rooms.error ?? all.error;
  useCountSearch(buildings.length ? when.path : null, Boolean(chosen), total);

  return (
    <>
      <Band>
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-2 lg:items-center lg:gap-10">
          <div>
            <h1 className="text-3xl leading-tight font-bold text-balance sm:text-4xl">
              {chosen
                ? `Campus map for ${formatDay(chosen.date)} at ${formatClock(chosen.time)}`
                : "Campus map"}
            </h1>
            <p aria-live="polite" className="mt-1 text-band-muted sm:text-lg">
              {meta
                ? `${total} ${total === 1 ? "room" : "rooms"} scheduled free${chosen ? "" : " now"}`
                : rooms.loading && "Checking the class schedule…"}
            </p>
          </div>
          <WhenControl when={when} at={rooms.data?.at} />
        </div>
      </Band>
      <Body>
        <div className="space-y-3">
          {when.bad && (
            <p role="alert" className="text-sm text-alert">
              The date or time in this link isn&apos;t valid, so this shows rooms for now.
            </p>
          )}
          {meta && <Notices items={meta.warnings.filter((w) => w.code !== "unassigned_classes")} />}
          {meta && !meta.calendar.timetable_applies && nextDay && (
            <button
              type="button"
              className="button button-main"
              onClick={() => updateParams({ date: nextDay, time: "10:00" })}
            >
              See {formatDay(nextDay)} at 10:00 AM
            </button>
          )}
          {error && (
            <ErrorPanel message={error.message} onRetry={() => (rooms.reload(), all.reload())} />
          )}
          {!error && (
            <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[3fr_2fr]">
              <div>
                <CampusMap buildings={buildings} selected={selected} onSelect={choose} />
                <p className="mt-1 text-sm text-muted">
                  Numbers are rooms scheduled free. Map pictures come from OpenStreetMap, which sees
                  your network address and the area you view.
                </p>
              </div>
              <ul
                ref={list}
                aria-label="Buildings"
                className="space-y-2 lg:max-h-[70svh] lg:overflow-y-auto lg:p-1"
              >
                {ordered.map((building) => {
                  const open = building.code === selected;
                  return (
                    <li
                      key={building.code}
                      className={`rounded-2xl bg-panel shadow-xs ${open ? "ring-2 ring-brand" : ""}`}
                    >
                      <button
                        type="button"
                        aria-expanded={open}
                        className="flex min-h-14 w-full items-center justify-between gap-3 rounded-2xl px-4 py-2 text-left"
                        onClick={() => {
                          setSelected(open ? null : building.code);
                          if (!open) count({ building: building.code });
                        }}
                      >
                        <span>
                          <span className="signage mr-2 text-lg">{building.code}</span>
                          <span className="text-sm text-muted">{building.name}</span>
                        </span>
                        <span className="shrink-0 text-sm font-semibold">
                          {building.free.length} free
                        </span>
                      </button>
                      {open && (
                        <div className="px-4 pb-3">
                          {building.free.length === 0 && (
                            <p className="text-sm text-muted">No rooms scheduled free.</p>
                          )}
                          <ul className="divide-y divide-line">
                            {building.free.slice(0, SHOWN).map((item) => (
                              <li key={item.room.id}>
                                <Link
                                  href={`/rooms/${item.room.id}${linkQuery}`}
                                  className="flex min-h-11 items-center justify-between gap-2"
                                >
                                  <span className="underline">
                                    <RoomName room={item.room} />
                                  </span>
                                  <span className="text-sm">
                                    until {formatTime(item.interval_end)}
                                  </span>
                                </Link>
                              </li>
                            ))}
                          </ul>
                          {building.free.length > SHOWN && (
                            <Link
                              href={`/${linkQuery || "?"}${linkQuery && "&"}building=${encodeURIComponent(building.code)}`}
                              className="inline-flex min-h-11 items-center text-sm font-semibold underline"
                            >
                              See all {building.free.length}
                            </Link>
                          )}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </div>
      </Body>
    </>
  );
}
