import { beforeAll, describe, expect, it } from "vitest";
import { addHours, formatDateTime, formatDuration, formatTime, nextHourIn } from "./format";
import { CorridorHeatmap, pointsAlong, toIndex } from "./heatmap";
import { RouteProgress } from "./progress";
import { roadSigns } from "./shield";
import type { Checkpoint, CorridorForecast, LonLat, Plan, Route } from "./types";

const WIND = [25, 35, 45, 55];

describe("times are shown on the clock of the place, not the browser", () => {
  it("keeps the wall clock time", () => {
    expect(formatTime("2027-01-10T23:05:00-06:00")).toBe("11:05 PM");
    expect(formatDateTime("2027-01-10T08:00:00-07:00")).toBe("Sun, Jan 10, 8:00 AM");
  });
  it("moves across midnight", () => {
    expect(addHours("2027-01-10T22:00:00-06:00", 3)).toBe("2027-01-11T01:00:00-06:00");
  });
  it("finds the next full hour in another zone", () => {
    const now = new Date("2027-01-10T18:20:00Z");
    expect(nextHourIn("America/Chicago", now)).toBe("2027-01-10T13:00");
    expect(nextHourIn("America/Denver", now)).toBe("2027-01-10T12:00");
  });
  it("rounds durations without showing 60 minutes", () => {
    expect(formatDuration(3599)).toBe("1 h 0 min");
    expect(formatDuration(56_706)).toBe("15 h 45 min");
  });
});

describe("toIndex", () => {
  it("puts every threshold on a whole number", () => {
    expect([0, ...WIND].map((value) => toIndex(value, WIND))).toEqual([0, 1, 2, 3, 4]);
  });
  it("is linear in between and capped at the top", () => {
    expect(toIndex(30, WIND)).toBe(1.5);
    expect(toIndex(200, WIND)).toBe(4);
  });
});

const checkpoint = (mile: number, arrival: string) => ({ mile, arrival }) as Checkpoint;
const route = {
  id: "A",
  miles: 100,
  geometry: [[-90, 40], [-91, 40], [-91, 41]] as LonLat[], // prettier-ignore
  geometry_miles: [0, 50, 100],
  checkpoints: [checkpoint(0, "2027-01-10T08:00:00-06:00"), checkpoint(100, "2027-01-10T09:00:00-07:00")],
} as Route;

describe("RouteProgress", () => {
  const progress = new RouteProgress(route);
  it("accounts for time zones between checkpoints", () => {
    expect(progress.mileAt(1)).toBe(50); // 8:00 CST to 9:00 MST is two hours
  });
  it("follows the road and stops at the end", () => {
    expect(progress.positionAt(1.5)).toEqual([-91, 40.5]);
    expect(progress.positionAt(30)).toEqual([-91, 41]);
  });
});

it("pointsAlong never leaves a gap wider than the spacing", () => {
  const points = pointsAlong(route.geometry, route.geometry_miles, 10);
  expect(points).toHaveLength(11);
  expect(points.at(-1)).toEqual([-91, 41]);
});

it("roadSigns reads interstates and US highways", () => {
  expect(roadSigns("via I 80 and US 30")).toEqual([
    { system: "I", number: "80" },
    { system: "US", number: "30" },
  ]);
  expect(roadSigns("Route B")).toEqual([]);
});

describe("CorridorHeatmap", () => {
  let painted: Uint8ClampedArray;
  let size: { width: number; height: number };
  let heatmap: CorridorHeatmap;

  beforeAll(() => {
    const context = {
      createImageData: (width: number, height: number) => {
        size = { width, height };
        return { data: new Uint8ClampedArray(width * height * 4) };
      },
      putImageData: (image: { data: Uint8ClampedArray }) => (painted = image.data),
    };
    globalThis.document = { createElement: () => ({ getContext: () => context }) } as unknown as Document;

    // Calm in the west, No Travel in the east, moving one level per hour at the eastern cell.
    const flat = (value: number) => Array<number>(49).fill(value);
    const cells: [number, number][] = [[40, -91], [40, -90]]; // prettier-ignore
    const east = Array.from({ length: 49 }, (_, hour) => Math.min(hour, 4));
    const plan = {
      routes: [{ ...route, geometry: [[-91, 40], [-90, 40]], geometry_miles: [0, 53] }],
      corridor: { cells, spacing_mi: 53, reach_mi: 30 },
    } as unknown as Plan; // prettier-ignore
    const calm = [flat(0), flat(0)];
    heatmap = new CorridorHeatmap(plan, {
      thresholds: { wind: WIND, rain: [0.1, 0.25, 0.5, 1], snow: [0.5, 1, 2, 3] },
      values: { risk: [flat(0), east], wind: calm, rain: calm, snow: calm },
    } as CorridorForecast);
  });

  const pixel = (x: number, y: number) => {
    const at = (Math.floor(y * size.height) * size.width + Math.floor(x * size.width)) * 4;
    return [...painted.slice(at, at + 4)];
  };

  it("blends between forecast hours", () => {
    expect(heatmap.cellValues("risk", 1.5)[1]).toBeCloseTo(1.5);
    expect(heatmap.cellValues("risk", 99)).toEqual(heatmap.cellValues("risk", 48));
  });
  it("does not smooth No Travel down to Severe, and leaves the outside clear", () => {
    heatmap.draw("risk", 10);
    expect(pixel(0.27, 0.5).slice(0, 3)).toEqual([0x2c, 0x9a, 0x68]); // Low
    expect(pixel(0.73, 0.5).slice(0, 3)).toEqual([0x54, 0x19, 0x6b]); // No travel
    expect(pixel(0.01, 0.02)[3]).toBe(0);
  });
});
