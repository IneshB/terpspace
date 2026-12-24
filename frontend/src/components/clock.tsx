"use client";

import { useSyncExternalStore } from "react";
import { campusParts, formatDay, formatTime } from "@/lib/time";

function subscribe(onChange: () => void) {
  const timer = setInterval(onChange, 1000);
  return () => clearInterval(timer);
}

// The snapshot only changes once a minute, so the clock renders once a minute.
const minute = () => Math.floor(Date.now() / 60_000);

export function useMinute(): number | null {
  return useSyncExternalStore(subscribe, minute, () => null);
}

export function CampusClock() {
  const now = useMinute();
  if (now === null) return <span className="h-5 w-32" />;
  const at = new Date(now * 60_000);
  return (
    <p className="text-right text-sm leading-tight">
      <span className="sr-only">Campus time: </span>
      <time dateTime={at.toISOString()}>
        <strong className="font-semibold">{formatTime(at)}</strong>
        <span className="text-band-muted max-[359px]:hidden">
          {" "}
          {formatDay(campusParts(at).date)}
        </span>
      </time>
    </p>
  );
}
