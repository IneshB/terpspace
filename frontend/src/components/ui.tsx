import { CircleAlert, Info } from "lucide-react";
import type { ReactNode } from "react";
import type { Notice, Room } from "@/lib/types";

export function DoorPlate({ room, large = false }: { room: Room; large?: boolean }) {
  return (
    <span
      className={`signage inline-flex items-baseline gap-1.5 rounded-md bg-plate text-plate-ink ${
        large ? "px-4 py-2 text-4xl" : "px-2.5 py-1 text-xl"
      }`}
    >
      <span>{room.building.code}</span>
      <span className="text-[#ffd200]">{room.number}</span>
    </span>
  );
}

export function Message({
  tone = "info",
  children,
}: {
  tone?: "info" | "warn";
  children: ReactNode;
}) {
  const Icon = tone === "warn" ? CircleAlert : Info;
  return (
    <div className="flex gap-2.5 rounded-lg border border-line bg-panel px-3 py-2.5 text-sm">
      <Icon
        aria-hidden="true"
        className={`mt-0.5 size-4 shrink-0 ${tone === "warn" ? "text-red" : "text-muted"}`}
      />
      <div>{children}</div>
    </div>
  );
}

export function Notices({ items }: { items: Notice[] }) {
  if (!items.length) return null;
  return (
    <div className="space-y-2">
      {items.map((n) => (
        <Message key={n.code} tone={n.code === "unassigned_classes" ? "info" : "warn"}>
          {n.message}
        </Message>
      ))}
    </div>
  );
}

export function ErrorPanel({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div role="alert" className="rounded-xl border border-line bg-panel p-6">
      <h2 className="text-lg font-semibold">Room availability didn&apos;t load</h2>
      <p className="mt-1 max-w-[60ch] text-muted">{message}</p>
      <button type="button" className="button mt-4" onClick={onRetry}>
        Try again
      </button>
    </div>
  );
}
