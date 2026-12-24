import { afterEach, describe, expect, it, vi } from "vitest";
import { checkNearby, judge } from "./nearby";

const building = {
  code: "ESJ",
  name: "Edward St. John",
  latitude: 38.986699,
  longitude: -76.941914,
};
/** A reading this many metres north of the building. */
const at = (meters: number, accuracy: number) => ({
  latitude: building.latitude + meters / 111_195,
  longitude: building.longitude,
  accuracy,
});

describe("judge", () => {
  it("allows for big buildings and unsure readings, up to a limit", () => {
    expect(judge(building, at(0, 5))).toBe("near");
    expect(judge(building, at(140, 0))).toBe("near");
    expect(judge(building, at(160, 0))).toBe("far");
    expect(judge(building, at(200, 60))).toBe("near");
    expect(judge(building, at(260, 200))).toBe("far");
  });

  it("never accepts a reading that proves nothing", () => {
    expect(judge(building, at(0, 201))).toBe("vague");
    expect(judge(building, at(0, NaN))).toBe("vague");
    expect(judge(building, { ...at(0, 5), latitude: NaN })).not.toBe("near");
    expect(judge({ ...building, latitude: null }, at(0, 5))).toBe("vague");
  });
});

describe("checkNearby", () => {
  type Ok = (p: { coords: ReturnType<typeof at> }) => void;
  type Fail = (e: { code: number; PERMISSION_DENIED: number }) => void;
  let ok: Ok, fail: Fail;
  const clearWatch = vi.fn();

  function start(signal = new AbortController().signal) {
    vi.useFakeTimers();
    clearWatch.mockClear();
    const watchPosition = (a: Ok, b: Fail) => {
      ok = a;
      fail = b;
      return 7;
    };
    vi.stubGlobal("navigator", { geolocation: { watchPosition, clearWatch } });
    return checkNearby(building, signal);
  }

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("waits for a better reading, then stops watching", async () => {
    const result = start();
    ok({ coords: at(0, 3000) });
    fail({ code: 3, PERMISSION_DENIED: 1 });
    ok({ coords: at(30, 40) });
    expect(await result).toBe("near");
    expect(clearWatch).toHaveBeenCalledExactlyOnceWith(7);
  });

  it("gives up on readings that stay vague", async () => {
    const result = start();
    ok({ coords: at(0, 3000) });
    vi.advanceTimersByTime(10_000);
    expect(await result).toBe("vague");
    expect(clearWatch).toHaveBeenCalledOnce();
  });

  it("reports refusal, failure, distance and leaving the page", async () => {
    let result = start();
    fail({ code: 1, PERMISSION_DENIED: 1 });
    expect(await result).toBe("denied");
    result = start();
    fail({ code: 3, PERMISSION_DENIED: 1 });
    expect(await result).toBe("unavailable");
    result = start();
    ok({ coords: at(900, 20) });
    expect(await result).toBe("far");
    const page = new AbortController();
    result = start(page.signal);
    page.abort();
    expect(await result).toBe("unavailable");
    expect(clearWatch).toHaveBeenCalledOnce();
    vi.stubGlobal("navigator", {});
    expect(await checkNearby(building, page.signal)).toBe("unavailable");
  });
});
