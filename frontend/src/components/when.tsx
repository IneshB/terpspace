"use client";

import { useSearchParams } from "next/navigation";
import { campusParts, isDate, isTime } from "@/lib/time";

export function updateParams(changes: Record<string, string | null>) {
  const params = new URLSearchParams(window.location.search);
  for (const [key, value] of Object.entries(changes)) {
    if (value) params.set(key, value);
    else params.delete(key);
  }
  const query = params.toString();
  window.history.replaceState(null, "", query ? `?${query}` : window.location.pathname);
}

export interface When {
  /** Null means now. */
  chosen: { date: string; time: string } | null;
  /** The link has a date or time that can't be used. */
  bad: boolean;
  path: string;
  /** Carries the chosen time to a room page. */
  linkQuery: string;
}

/** The moment being looked at, kept in the page's address. */
export function useWhen(): When {
  const params = useSearchParams();
  const date = params.get("date");
  const time = params.get("time");
  const chosen = isDate(date) && isTime(time) ? { date, time } : null;
  const query = chosen ? `date=${chosen.date}&time=${encodeURIComponent(chosen.time)}` : "";
  const common = "limit=1000&include_occupied=true";
  return {
    chosen,
    bad: (date !== null || time !== null) && !chosen,
    path: chosen ? `/free-at?${query}&${common}` : `/free-now?${common}`,
    linkQuery: query && `?${query}`,
  };
}

const tab = (on: boolean) =>
  `min-h-11 rounded-lg px-4 font-semibold ${on ? "bg-white text-[#12201b]" : "text-band-ink"}`;

export function WhenControl({
  when: { chosen },
  at,
  change = updateParams,
}: {
  when: When;
  /** The time of the answer on screen, where picking starts from. */
  at: string | undefined;
  change?: typeof updateParams;
}) {
  function pick(part: { date?: string; time?: string }) {
    const base = chosen ?? campusParts(at ?? new Date());
    change({ date: part.date || base.date, time: part.time || base.time });
  }

  return (
    <div className="flex flex-wrap gap-2">
      <div
        role="group"
        aria-label="When"
        className="flex shrink-0 rounded-lg bg-white/15 max-sm:w-full max-sm:*:flex-1"
      >
        <button
          type="button"
          aria-pressed={!chosen}
          className={tab(!chosen)}
          onClick={() => change({ date: null, time: null })}
        >
          Now
        </button>
        <button
          type="button"
          aria-pressed={Boolean(chosen)}
          className={tab(Boolean(chosen))}
          onClick={() => !chosen && pick({})}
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
            onChange={(e) => e.target.value && pick({ date: e.target.value })}
          />
          <input
            type="time"
            aria-label="Time"
            className="field min-w-0 border-transparent px-2"
            value={chosen.time}
            onChange={(e) => e.target.value && pick({ time: e.target.value })}
          />
        </div>
      )}
    </div>
  );
}
