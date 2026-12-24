import { ArrowRight, DoorOpen, Footprints } from "lucide-react";
import Link from "next/link";
import { formatDistance, isFree, type Listed } from "@/lib/rooms";
import { formatDuration, formatTime, minutesBetween, wallMinutes } from "@/lib/time";
import { DoorPlate } from "./ui";

const DAY_START = 7 * 60;
const DAY_LENGTH = 15 * 60;
const position = (iso: string) =>
  Math.min(100, Math.max(0, ((wallMinutes(iso) - DAY_START) / DAY_LENGTH) * 100));

/** Where the free interval sits between 7 AM and 10 PM. The card's text says the same. */
function DayStrip({ start, end, at }: { start: string; end: string; at: string }) {
  const left = position(start);
  return (
    <div aria-hidden="true" className="mt-3">
      <div className="hatched relative h-2.5 rounded-sm bg-paper">
        <div
          className="absolute inset-y-0 rounded-sm bg-gold"
          style={{ left: `${left}%`, width: `${Math.max(1, position(end) - left)}%` }}
        />
        <div className="absolute -inset-y-1 w-0.5 bg-red" style={{ left: `${position(at)}%` }} />
      </div>
      <div className="mt-1 flex justify-between text-xs text-muted">
        <span>7 AM</span>
        <span>10 PM</span>
      </div>
    </div>
  );
}

const ACCESS: Record<Listed["access"], string> = {
  within_building_hours: "Building's published hours: open",
  within_general_hours: "Hours not confirmed for this building",
  outside_published_hours: "Outside published hours",
  unknown: "Building hours unknown",
};

export function RoomCard({ item, linkQuery }: { item: Listed; linkQuery: string }) {
  const { room } = item;
  const free = isFree(item);
  const start = free ? item.interval_start : item.next_free_start!;
  const end = free ? item.interval_end : item.next_free_end!;
  const minutes = free ? item.available_minutes : minutesBetween(start, end);
  const closing = free && item.ends_because === "closing";

  return (
    <li className="relative flex flex-col rounded-xl border border-line bg-panel p-4 hover:border-control">
      <div className="flex items-start justify-between gap-3">
        <h2>
          <Link
            href={`/rooms/${room.id}${linkQuery}`}
            className="inline-block rounded-md after:absolute after:inset-0 after:rounded-xl"
          >
            <DoorPlate room={room} />
          </Link>
        </h2>
        <p className="text-right leading-tight">
          <span className="block text-lg font-bold">{formatDuration(minutes)}</span>
          <span className="text-sm text-muted">{free ? "left" : "free later"}</span>
        </p>
      </div>
      <p className="mt-2 text-sm text-muted">{room.building.name}</p>
      <p className="mt-1 font-semibold">
        {free
          ? `Scheduled free until ${formatTime(end)}`
          : `In class until ${formatTime(start)}, then scheduled free until ${formatTime(end)}`}
      </p>
      <p className="text-sm text-muted">
        Free window {formatTime(start)} to {formatTime(end)}
        {closing && ", when published hours end"}
        {item.ends_because === "class" && ", when a class starts"}
      </p>
      <div className="mt-auto">
        <DayStrip start={start} end={end} at={item.at} />
        <ul className="mt-3 space-y-1 text-sm text-muted">
          <li className="flex items-center gap-2">
            <DoorOpen aria-hidden="true" className="size-4 shrink-0" />
            {ACCESS[item.access]}
          </li>
          {item.distance !== null && (
            <li className="flex items-center gap-2">
              <Footprints aria-hidden="true" className="size-4 shrink-0" />
              {formatDistance(item.distance)} in a straight line
            </li>
          )}
        </ul>
        {room.rarely_scheduled && (
          <p className="mt-2 text-sm text-muted">
            Rarely has classes, so it may be a department room.
          </p>
        )}
        <p
          className="mt-3 flex items-center gap-1 text-sm font-semibold text-red"
          aria-hidden="true"
        >
          See the day <ArrowRight className="size-4" />
        </p>
      </div>
    </li>
  );
}
