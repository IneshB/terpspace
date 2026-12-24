import { describe, expect, it } from "vitest";
import { MAX_FAVORITES, parseFavorites } from "./favorites";
import { groupByBuilding } from "./rooms";

describe("favorites", () => {
  it("ignores anything stored that isn't a list of rooms", () => {
    expect(parseFavorites('["ESJ-0202","ESJ-0202","TYD-1102"]')).toEqual(["ESJ-0202", "TYD-1102"]);
    for (const bad of [null, "", "{", "null", "5", '{"a":1}'])
      expect(parseFavorites(bad)).toEqual([]);
    expect(parseFavorites('[1,"../x","<b>","TYD-1102"]')).toEqual(["TYD-1102"]);
    const many = Array.from({ length: 99 }, (_, i) => `A-${i}`);
    expect(parseFavorites(JSON.stringify(many))).toHaveLength(MAX_FAVORITES);
  });
});

describe("map", () => {
  it("leaves out buildings that can't be placed", () => {
    const building = { code: "A", name: "A", latitude: 1, longitude: 2 };
    const placed = groupByBuilding([building, { ...building, code: "B", latitude: null }], []);
    expect(placed.map((b) => [b.code, b.free.length])).toEqual([["A", 0]]);
  });
});
