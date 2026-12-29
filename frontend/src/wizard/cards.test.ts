import { describe, expect, it } from "vitest";
import { cardFacts, sortLayouts } from "./cards";
import type { CityStats, LayoutEntry } from "./types";

const stats = (roads: number, free: number) => ({ roads, free_cells: free }) as CityStats;
const entry = (id: number, roads: number, free: number, moved?: number) =>
  ({ id, stats: stats(roads, free), moved, roads: [], buildings: {} }) as unknown as LayoutEntry;
const all = [entry(0, 70, 30, 120), entry(1, 72, 35, 40), entry(2, 71, 28), entry(3, 70, 31, 90)];

describe("sortLayouts", () => {
  it("by roads, ties by id", () => {
    expect(sortLayouts(all, "roads").map((l) => l.id)).toEqual([0, 3, 2, 1]);
  });
  it("by fewest moves, unknown moves last", () => {
    expect(sortLayouts(all, "moved").map((l) => l.id)).toEqual([1, 3, 0, 2]);
  });
  it("by most free squares", () => {
    expect(sortLayouts(all, "free").map((l) => l.id)).toEqual([1, 3, 0, 2]);
  });
  it("by biggest free area, thin strips last; it also breaks ties between equal roads", () => {
    const at = (id: number, roads: number, free_rect: [number, number]) =>
      ({ id, stats: { ...stats(roads, 40), free_rect } }) as LayoutEntry;
    const list = [at(1, 70, [31, 1]), at(2, 70, [4, 4]), at(3, 72, [6, 6])];
    expect(sortLayouts(list, "area").map((l) => l.id)).toEqual([3, 2, 1]);
    expect(sortLayouts(list, "roads").map((l) => l.id)).toEqual([2, 1, 3]);
  });
});

describe("cardFacts", () => {
  it("gains against the player's city", () => {
    expect(cardFacts(all[0], stats(84, 20))).toEqual({ roads: 70, gain: 14, moved: 120, freeGain: 10, area: null, wasted: null });
    expect(cardFacts(all[2], null)).toEqual({ roads: 71, gain: null, moved: null, freeGain: null, area: null, wasted: null });
    const packed = { ...all[0], stats: { ...stats(70, 30), free_rect: [11, 10] } as CityStats };
    expect(cardFacts(packed, null).area).toEqual([11, 10]);
  });
});
