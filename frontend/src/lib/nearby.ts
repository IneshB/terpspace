import { distanceTo } from "./rooms";
import type { Building } from "./types";

/** Metres from the building's map point that count as being there. Big buildings need most of it. */
export const NEAR_METERS = 150;
/** Extra allowance for an unsure reading, which is normal indoors. */
const MAX_SLACK_METERS = 100;
/** A vaguer reading than this proves nothing. Approximate location is off by kilometres. */
export const MAX_ACCURACY_METERS = 200;
const FIRST_READING_MS = 15_000;
const BETTER_READING_MS = 10_000;

export type Nearby = "near" | "far" | "vague" | "denied" | "unavailable";

type Reading = Pick<GeolocationCoordinates, "latitude" | "longitude" | "accuracy">;

export function judge(building: Building, reading: Reading): "near" | "far" | "vague" {
  // Written so that a missing or invalid number is never "near".
  if (!(reading.accuracy >= 0 && reading.accuracy <= MAX_ACCURACY_METERS)) return "vague";
  const distance = distanceTo(building, reading);
  if (distance === null) return "vague";
  return distance <= NEAR_METERS + Math.min(reading.accuracy, MAX_SLACK_METERS) ? "near" : "far";
}

/**
 * Whether this device is at a building. Readings are compared here and dropped: only the answer
 * leaves this function. A first indoor reading is often vague, so it waits a little for a better one.
 */
export function checkNearby(building: Building, signal: AbortSignal): Promise<Nearby> {
  return new Promise((resolve) => {
    const { geolocation } = navigator;
    if (!geolocation) return resolve("unavailable");
    let timer: ReturnType<typeof setTimeout> | undefined;
    let finished = false;
    const finish = (result: Nearby) => {
      finished = true;
      clearTimeout(timer);
      if (watch !== undefined) geolocation.clearWatch(watch);
      resolve(result);
    };
    let watch: number | undefined = undefined;
    watch = geolocation.watchPosition(
      ({ coords }) => {
        if (finished) return;
        const result = judge(building, coords);
        if (result !== "vague") finish(result);
        else timer ??= setTimeout(() => finish("vague"), BETTER_READING_MS);
      },
      (error) => {
        if (finished) return;
        if (error.code === error.PERMISSION_DENIED) finish("denied");
        // With a vague reading in hand, the timer decides.
        else if (timer === undefined) finish("unavailable");
      },
      { enableHighAccuracy: true, maximumAge: 0, timeout: FIRST_READING_MS },
    );
    if (finished) geolocation.clearWatch(watch);
    signal.addEventListener("abort", () => !finished && finish("unavailable"), { once: true });
  });
}
