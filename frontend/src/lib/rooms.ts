import { minutesBetween } from "./time";
import type { Building, RoomAvailability } from "./types";

export type Sort = "longest" | "nearest" | "building";

export interface Position {
  latitude: number;
  longitude: number;
}

export interface Filters {
  query: string;
  building: string;
  minMinutes: number;
  sort: Sort;
  includeLater: boolean;
  position: Position | null;
}

export interface Listed extends RoomAvailability {
  distance: number | null;
}

const RADIUS = 6_371_000;
const radians = (degrees: number) => (degrees * Math.PI) / 180;

/** Straight-line metres (haversine). Runs in the browser so location never leaves it. */
export function distanceTo(building: Building, from: Position | null): number | null {
  if (!from || building.latitude === null || building.longitude === null) return null;
  const a =
    Math.sin(radians(building.latitude - from.latitude) / 2) ** 2 +
    Math.cos(radians(from.latitude)) *
      Math.cos(radians(building.latitude)) *
      Math.sin(radians(building.longitude - from.longitude) / 2) ** 2;
  return 2 * RADIUS * Math.asin(Math.sqrt(a));
}

export function formatDistance(meters: number): string {
  const miles = meters / 1609.344;
  if (miles < 0.1) return "under 0.1 mi";
  return `about ${miles.toFixed(1)} mi`;
}

export const isFree = (item: RoomAvailability) => item.status === "scheduled_free";

function matches(item: RoomAvailability, query: string): boolean {
  const { building, number } = item.room;
  const text = `${building.code} ${building.name} ${number}`.toLowerCase();
  return query
    .toLowerCase()
    .replace(/-/g, " ")
    .split(/\s+/)
    .every((word) => text.includes(word));
}

export function selectRooms(items: RoomAvailability[], filters: Filters): Listed[] {
  // Someone searching for a room wants to see it even if a class is using it.
  const showLater = filters.includeLater || filters.query.trim() !== "";
  const kept = items
    .filter((item) => {
      if (filters.building && item.room.building.code !== filters.building) return false;
      if (!matches(item, filters.query.trim())) return false;
      if (isFree(item)) return item.available_minutes >= filters.minMinutes;
      if (!showLater || !item.next_free_start || !item.next_free_end) return false;
      return minutesBetween(item.next_free_start, item.next_free_end) >= filters.minMinutes;
    })
    .map((item) => ({ ...item, distance: distanceTo(item.room.building, filters.position) }));

  const byName = (a: Listed, b: Listed) =>
    a.room.building.name.localeCompare(b.room.building.name) ||
    a.room.number.localeCompare(b.room.number);
  const byLength = (a: Listed, b: Listed) =>
    Number(a.room.rarely_scheduled) - Number(b.room.rarely_scheduled) ||
    Date.parse(a.next_free_start ?? a.at) - Date.parse(b.next_free_start ?? b.at) ||
    b.available_minutes - a.available_minutes ||
    byName(a, b);
  const byDistance = (a: Listed, b: Listed) =>
    (a.distance ?? Infinity) - (b.distance ?? Infinity) || byLength(a, b);
  const order =
    filters.sort === "building"
      ? byName
      : filters.sort === "nearest" && filters.position
        ? (a: Listed, b: Listed) => (a.distance === b.distance ? byLength(a, b) : byDistance(a, b))
        : byLength;
  return kept.sort((a, b) => Number(isFree(b)) - Number(isFree(a)) || order(a, b));
}

export interface MapBuilding extends Building {
  latitude: number;
  longitude: number;
  free: RoomAvailability[];
}

/** Buildings that can go on the map, most free rooms first, with their free rooms longest first. */
export function groupByBuilding(buildings: Building[], items: RoomAvailability[]): MapBuilding[] {
  const free = Map.groupBy(items.filter(isFree), (item) => item.room.building.code);
  return buildings
    .flatMap((b) =>
      b.latitude === null || b.longitude === null
        ? []
        : [
            {
              ...b,
              latitude: b.latitude,
              longitude: b.longitude,
              free: (free.get(b.code) ?? []).toSorted(
                (x, y) => y.available_minutes - x.available_minutes,
              ),
            },
          ],
    )
    .sort((a, b) => b.free.length - a.free.length || a.name.localeCompare(b.name));
}
