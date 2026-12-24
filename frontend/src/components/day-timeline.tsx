import { campusParts, formatClock, formatDuration, formatTime, minutesBetween } from "@/lib/time";
import type { ScheduledClass, Segment, Status, Timeline } from "@/lib/types";

const LABELS: Record<Status, string> = {
  scheduled_occupied: "Class scheduled",
  scheduled_free: "Scheduled free",
  unknown_schedule: "Unknown",
  outside_hours: "Outside published hours",
  building_access_unknown: "No class listed, building hours unknown",
  possibly_available_unverified: "No regular classes, not verified",
};

const LOOKS: Record<Status, string> = {
  scheduled_occupied: "bg-class text-white",
  scheduled_free: "bg-gold text-[#17191c]",
  unknown_schedule: "hatched border border-line",
  outside_hours: "border border-dashed border-line text-muted",
  building_access_unknown: "hatched border border-line",
  possibly_available_unverified: "hatched border border-line",
};

function classesIn(segment: Segment, classes: ScheduledClass[]): ScheduledClass[] {
  if (segment.status !== "scheduled_occupied") return [];
  const start = campusParts(segment.start).time;
  const end = campusParts(segment.end).time;
  return classes.filter((c) => c.starts_at.slice(0, 5) >= start && c.ends_at.slice(0, 5) <= end);
}

export function DayTimeline({ timeline, now }: { timeline: Timeline; now: string }) {
  return (
    <ol className="space-y-1">
      {timeline.segments.map((segment) => {
        const minutes = minutesBetween(segment.start, segment.end);
        const elapsed = minutesBetween(segment.start, now);
        const current = elapsed >= 0 && elapsed < minutes;
        const quiet = segment.status === "outside_hours";
        return (
          <li key={segment.start} className="grid grid-cols-[4.75rem_minmax(0,1fr)] gap-2">
            <span className="pt-1 text-right text-sm text-muted">{formatTime(segment.start)}</span>
            <div
              className={`relative rounded-md px-3 py-1.5 ${LOOKS[segment.status]}`}
              style={{ minHeight: quiet ? undefined : `${Math.min(9, 2.25 + minutes / 60)}rem` }}
            >
              <div className="flex flex-wrap items-start justify-between gap-x-2 gap-y-1">
                <div>
                  <p className={quiet ? "text-sm" : "font-semibold"}>{LABELS[segment.status]}</p>
                  <p className="text-sm">
                    Until {formatTime(segment.end)} ({formatDuration(minutes)})
                  </p>
                </div>
                {current && (
                  <span className="rounded bg-[#b3121d] px-1.5 py-0.5 text-xs font-semibold text-white">
                    Now, {formatTime(now)}
                  </span>
                )}
              </div>
              {classesIn(segment, timeline.classes).map((c) => (
                <p
                  key={`${c.course}-${c.starts_at}-${c.kind}-${c.starts_on}`}
                  className="mt-1 text-sm"
                >
                  {formatClock(c.starts_at)} to {formatClock(c.ends_at)}: {c.course}
                  {c.title && ` ${c.title}`}
                  {c.kind !== "class" && ` (${c.kind})`}
                </p>
              ))}
              {current && (
                <span
                  aria-hidden="true"
                  className="absolute -left-1.5 h-1 w-4 rounded-full bg-[#e0303b] ring-2 ring-panel"
                  style={{ top: `${(elapsed / minutes) * 100}%` }}
                />
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
