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
});

describe("cardFacts", () => {
  it("gains against the player's city", () => {
    expect(cardFacts(all[0], stats(84, 20))).toEqual({ roads: 70, gain: 14, moved: 120, freeGain: 10 });
    expect(cardFacts(all[2], null)).toEqual({ roads: 71, gain: null, moved: null, freeGain: null });
  });
});
