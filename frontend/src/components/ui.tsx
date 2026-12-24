import { CircleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { campusParts, formatDay } from "@/lib/time";
import type { Bookings, Notice, Room } from "@/lib/types";

export function RoomName({ room }: { room: Room }) {
  return (
    <span className="signage">
      {room.building.code} {room.number}
    </span>
  );
}

export function Message({ children }: { children: ReactNode }) {
  return (
    <div className="flex gap-2 text-sm">
      <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-now" />
      <div>{children}</div>
    </div>
  );
}

export function Notices({ items }: { items: Notice[] }) {
  if (!items.length) return null;
  return (
    <div className="space-y-1.5">
      {items.map((n) => (
        <Message key={n.code}>{n.message}</Message>
      ))}
    </div>
  );
}

export function ErrorPanel({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div role="alert" className="rounded-2xl bg-panel p-6 shadow-xs">
      <h2 className="text-lg font-semibold">Room availability didn&apos;t load</h2>
      <p className="mt-1 max-w-[60ch] text-muted">{message}</p>
      <button type="button" className="button mt-4" onClick={onRetry}>
        Try again
      </button>
    </div>
  );
}

/** Which club and department bookings the list knows about. */
export function BookingNote({ bookings }: { bookings: Bookings | null }) {
  if (!bookings) return "Club and department bookings aren't checked.";
  return bookings.includes_date
    ? `Club and department bookings are checked for ${bookings.rooms} rooms, as of ${formatDay(campusParts(bookings.read_at).date)}.`
    : `Club and department bookings are only known through ${formatDay(bookings.covers_to)}.`;
}
