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
  scheduled_occupied: "bg-class",
  scheduled_free: "bg-free-soft text-free-ink",
  unknown_schedule: "border border-dashed border-control",
  outside_hours: "text-muted",
  building_access_unknown: "border border-dashed border-control",
  possibly_available_unverified: "border border-dashed border-control",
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
        const classes = classesIn(segment, timeline.classes);
        return (
          <li key={segment.start} className="grid grid-cols-[4.5rem_minmax(0,1fr)] gap-2">
            <span className="pt-2 text-right text-sm text-muted">{formatTime(segment.start)}</span>
            <div
              className={`relative rounded-lg px-3 py-1.5 ${LOOKS[segment.status]}`}
              style={{ minHeight: quiet ? undefined : `${Math.min(8, 2.25 + minutes / 60)}rem` }}
            >
              <div className="flex flex-wrap items-start justify-between gap-x-2 gap-y-1">
                <p className={quiet ? "text-sm leading-6" : "font-semibold"}>
                  {segment.occupied_by === "booking" ? "Booked" : LABELS[segment.status]}
                </p>
                {current && (
                  <span className="rounded-full bg-people px-2 py-0.5 text-xs font-semibold text-people-ink">
                    Now, {formatTime(now)}
                  </span>
                )}
              </div>
              {!quiet && (
                <p className="text-sm">
                  Until {formatTime(segment.end)} ({formatDuration(minutes)})
                </p>
              )}
              {classes.map((c) => (
                <p
                  key={`${c.course}-${c.starts_at}-${c.kind}-${c.starts_on}`}
                  className="mt-0.5 text-sm text-muted"
                >
                  {classes.length > 1 &&
                    `${formatClock(c.starts_at)} to ${formatClock(c.ends_at)}: `}
                  {c.course}
                  {c.title && ` ${c.title}`}
                  {c.kind !== "class" && ` (${c.kind})`}
                </p>
              ))}
              {current && (
                <span
                  aria-hidden="true"
                  className="absolute -left-1.5 h-1 w-3 rounded-full bg-now ring-2 ring-panel"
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
