import { describe, expect, it } from "vitest";
import { distanceTo, type Filters, selectRooms } from "./rooms";
import {
  campusParts,
  formatClock,
  formatDay,
  formatDuration,
  formatTime,
  isDate,
  isTime,
  minutesBetween,
  shiftDay,
  wallMinutes,
  weekdayOf,
} from "./time";
import type { RoomAvailability } from "./types";

describe("time", () => {
  it("shows campus time whatever the device zone", () => {
    expect(formatTime("2027-02-03T15:30:00Z")).toBe("10:30 AM");
    expect(formatTime("2027-04-07T14:30:00Z")).toBe("10:30 AM");
    expect(campusParts("2027-02-04T03:00:00Z")).toEqual({ date: "2027-02-03", time: "22:00" });
    expect(campusParts("2027-02-03T05:00:00Z").time).toBe("00:00");
    expect(wallMinutes("2027-02-03T15:30:00Z")).toBe(630);
  });

  it("formats clock values, days and durations", () => {
    expect(["00:05:00", "12:00:00", "14:30:00"].map(formatClock)).toEqual([
      "12:05 AM",
      "12:00 PM",
      "2:30 PM",
    ]);
    expect(formatDay("2027-02-03")).toBe("Wed, Feb 3");
    expect([45, 60, 95].map(formatDuration)).toEqual(["45 min", "1 hr", "1 hr 35 min"]);
  });

  it("moves between days across clock changes", () => {
    expect(shiftDay("2027-03-13", 1)).toBe("2027-03-14");
    expect(shiftDay("2027-03-14", 1)).toBe("2027-03-15");
    expect(shiftDay("2027-03-01", -1)).toBe("2027-02-28");
    expect(weekdayOf("2027-02-03")).toBe(2);
    expect(minutesBetween("2027-03-14T00:00:00-05:00", "2027-03-15T00:00:00-04:00")).toBe(1380);
  });

  it("validates URL values", () => {
    expect(isDate("2027-02-03")).toBe(true);
    expect(["2027-02-30", "2027-2-3", "", null].some(isDate)).toBe(false);
    expect(isTime("09:05")).toBe(true);
    expect(["24:00", "9:05", "10am", null].some(isTime)).toBe(false);
  });
});

function room(id: string, changes: Partial<RoomAvailability> = {}, rare = false): RoomAvailability {
  const [code, number] = id.split("-");
  const east = code === "ESJ" ? 0 : 0.01;
  return {
    room: {
      id,
      number,
      building: { code, name: `${code} Hall`, latitude: 38.98, longitude: -76.94 + east },
      room_type: null,
      capacity: null,
      features: null,
      doubt: rare ? "few_classes" : null,
    },
    at: "2027-02-03T10:30:00-05:00",
    status: "scheduled_free",
    occupied_by: null,
    access: "within_general_hours",
    interval_start: "2027-02-03T09:00:00-05:00",
    interval_end: "2027-02-03T12:00:00-05:00",
    available_minutes: 90,
    ends_because: "class",
    next_class_start: null,
    next_free_start: null,
    next_free_end: null,
    ...changes,
  };
}

const later = (id: string) =>
  room(id, {
    status: "scheduled_occupied",
    available_minutes: 0,
    next_free_start: "2027-02-03T11:00:00-05:00",
    next_free_end: "2027-02-03T12:00:00-05:00",
  });

const base: Filters = {
  query: "",
  building: "",
  minMinutes: 0,
  sort: "longest",
  includeLater: false,
  position: null,
};
const ids = (items: RoomAvailability[], filters: Partial<Filters> = {}) =>
  selectRooms(items, { ...base, ...filters }).map((r) => r.room.id);

describe("selectRooms", () => {
  const items = [
    room("TYD-0130"),
    later("TYD-0101"),
    room("ESJ-2208", { available_minutes: 200 }),
    room("AVW-9999", { available_minutes: 600 }, true),
  ];

  it("sorts by free time with rooms that may not be usable last", () => {
    expect(ids(items)).toEqual(["ESJ-2208", "TYD-0130", "AVW-9999"]);
  });

  it("adds rooms free later on request or when searching, always after free rooms", () => {
    expect(ids(items, { includeLater: true })).toEqual([
      "ESJ-2208",
      "TYD-0130",
      "AVW-9999",
      "TYD-0101",
    ]);
    expect(ids(items, { query: "tyd" })).toEqual(["TYD-0130", "TYD-0101"]);
  });

  it("matches building code, name and room together", () => {
    expect(ids(items, { query: "TYD-0130" })).toEqual(["TYD-0130"]);
    expect(ids(items, { query: "esj hall 22" })).toEqual(["ESJ-2208"]);
    expect(ids(items, { query: "nowhere" })).toEqual([]);
  });

  it("filters by length and building", () => {
    expect(ids(items, { minMinutes: 120 })).toEqual(["ESJ-2208", "AVW-9999"]);
    expect(ids(items, { includeLater: true, minMinutes: 61, building: "TYD" })).toEqual([
      "TYD-0130",
    ]);
  });

  it("sorts by distance only when a position is known", () => {
    const position = { latitude: 38.98, longitude: -76.93 };
    expect(ids(items, { sort: "nearest", position })[0]).toBe("TYD-0130");
    expect(ids(items, { sort: "nearest" })[0]).toBe("ESJ-2208");
  });

  it("measures distance and leaves unknown coordinates unknown", () => {
    const { building } = room("ESJ-1").room;
    const north = { latitude: 38.99, longitude: -76.94 };
    expect(distanceTo(building, north)).toBeCloseTo(1112, 0);
    expect(distanceTo({ ...building, latitude: null }, north)).toBeNull();
  });
});
