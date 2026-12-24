import Link from "next/link";
import { formatDistance, isFree, type Listed } from "@/lib/rooms";
import { formatDuration, formatTime, minutesBetween, wallMinutes } from "@/lib/time";
import { FavoriteButton } from "./favorites";
import { HeadCount } from "./presence";
import { RoomName } from "./ui";

const DAY_START = 7 * 60;
const DAY_LENGTH = 15 * 60;
const position = (iso: string) =>
  Math.min(100, Math.max(0, ((wallMinutes(iso) - DAY_START) / DAY_LENGTH) * 100));

/** The free interval between 7 AM and 10 PM. The card's text says the same. */
function DayStrip({ start, end, at }: { start: string; end: string; at: string }) {
  const left = position(start);
  return (
    <div aria-hidden="true" className="relative mt-3 h-1.5 rounded-full bg-class">
      <div
        className="absolute inset-y-0 rounded-full bg-free"
        style={{ left: `${left}%`, width: `${Math.max(1, position(end) - left)}%` }}
      />
      <div
        className="absolute -inset-y-1 w-1 -translate-x-1/2 rounded-full bg-now ring-2 ring-panel"
        style={{ left: `${position(at)}%` }}
      />
    </div>
  );
}

export function RoomCard({
  item,
  linkQuery,
  showPeople,
}: {
  item: Listed;
  linkQuery: string;
  showPeople: boolean;
}) {
  const { room } = item;
  const free = isFree(item);
  const start = free ? item.interval_start : item.next_free_start!;
  const end = free ? item.interval_end : item.next_free_end!;
  const minutes = free ? item.available_minutes : minutesBetween(start, end);

  return (
    <li className="relative flex flex-col rounded-2xl bg-panel p-4 shadow-xs transition-shadow hover:shadow-md">
      <div className="flex items-start justify-between gap-3">
        <h2 className="text-2xl leading-8">
          <Link
            href={`/rooms/${room.id}${linkQuery}`}
            className="after:absolute after:inset-0 after:rounded-2xl"
          >
            <RoomName room={room} />
          </Link>
        </h2>
        <div className="flex items-start gap-1">
          {free && showPeople && <HeadCount roomId={room.id} />}
          <FavoriteButton roomId={room.id} />
        </div>
      </div>
      <p className="text-sm text-muted">
        {room.building.name}
        {item.distance !== null && `, ${formatDistance(item.distance)} away`}
      </p>
      <div className="mt-auto pt-3">
        <p className="flex items-baseline justify-between gap-2">
          <span className="text-[0.9375rem] font-semibold">
            {free
              ? `Scheduled free until ${formatTime(end)}`
              : `${item.occupied_by === "booking" ? "Booked" : "In class"} until ${formatTime(start)}, then scheduled free until ${formatTime(end)}`}
          </span>
          <span className="shrink-0 text-sm text-muted">{formatDuration(minutes)}</span>
        </p>
        <DayStrip start={start} end={end} at={item.at} />
        {room.rarely_scheduled && (
          <p className="mt-3 text-sm text-muted">May be a department room</p>
        )}
      </div>
    </li>
  );
}
