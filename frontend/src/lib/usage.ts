import { useEffect, useRef } from "react";
import { request } from "./api";

interface UsageEvent {
  search?: { later: boolean; results: number };
  building?: string;
  favorite?: string;
}

/** Add to the site's daily totals. Sends no ID and no typed text, and nothing waits for it. */
export function count(event: UsageEvent) {
  // Set by people who ask sites not to track them. This isn't tracking, but it's easy to respect.
  if ("globalPrivacyControl" in navigator && navigator.globalPrivacyControl) return;
  void request("/usage", AbortSignal.timeout(5_000), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(event),
    keepalive: true,
  }).catch(() => {});
}

/**
 * Count one search once its answer has been on screen for a moment. Refreshes aren't searches.
 * The key only tells searches apart in this browser and is never sent.
 */
export function useCountSearch(
  key: string | null,
  later: boolean,
  results: number,
  building?: string,
) {
  const counted = useRef<string | null>(null);
  useEffect(() => {
    if (key === null || key === counted.current) return;
    const timer = setTimeout(() => {
      counted.current = key;
      count({ search: { later, results }, building: building || undefined });
    }, 2_000);
    return () => clearTimeout(timer);
  }, [key, later, results, building]);
}
