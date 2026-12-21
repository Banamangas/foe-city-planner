import { describe, expect, it } from "vitest";
import { effectiveArea, heat, percentile, rank, type Snapshot, type Stats } from "./score";
import type { BuildingView } from "../types";

const large: Stats = [3, 5, true, false, [0, 100, 1, 5]];
const small: Stats = [2, 2, false, false, [0, 60]];
const data: Snapshot = {
  version: "sample", era: "IronAge", metrics: ["fp", "atk"],
  presets: { farm: { weights: { fp: 1 }, mode: "normalised" }, raw: { weights: { fp: 1 }, mode: "classic" } },
  buildings: { "1": { era: "IronAge", stats: large }, "2": { era: "BronzeAge", stats: small },
    "3": { era: null, reason: "protected" } },
  reference: [large, small, [2, 2, true, false, [0, 200]]],
};
const map = [1, 2, 3].map(id => ({ id } as BuildingView));

describe("efficiency", () => {
  it("uses the shortest frontage and keeps half tiles", () => {
    expect(effectiveArea(large)).toBe(16.5);
    expect(effectiveArea([5, 3, true, false, []])).toBe(16.5);
    expect(effectiveArea(small)).toBe(4);
  });
  it("keeps total and efficiency distinct and excludes missing buildings", () => {
    const low = rank(map, data, "raw", { fp: 1 }, "efficiency", "city");
    expect(low.rows.map(r => r.percentile)).toEqual([0, 100, null]);
    expect(low.rows[0].efficiency).toBeCloseTo(100 / 16.5);
    expect(rank(map, data, "raw", { fp: 1 }, "total", "city").rows[0].id).toBe("2");
    expect(low.count).toBe(2);
  });
  it("changes the comparison without rescaling a mixed-era city", () => {
    const a = rank(map, data, "farm", { fp: 1 }, "total", "city");
    const b = rank(map, data, "farm", { fp: 1 }, "total", "catalog");
    expect(a.rows[1].total).toBe(50);
    expect(b.rows[1].total).toBe(50);
    expect(b.rows[1].percentile).toBe(50);
    expect(a.rows[1].percentile).toBe(100);
    expect(a.rows[0].total).toBe(30);
  });
  it("distinguishes known zero from unknown and explains the score", () => {
    const result = rank(map, data, "farm", { atk: 3 }, "total", "city");
    expect(result.rows[0].total).toBe(0);
    expect(result.rows[0].percentile).toBe(0);
    expect(result.rows[1].parts).toEqual([{ name: "atk", points: 300, value: 5 }]);
    expect(heat(0)).not.toBe(heat(null));
  });
  it("retains a stat unique to an older city variant", () => {
    const onlySmall = { ...data, reference: [small] };
    const result = rank(map, onlySmall, "farm", { atk: 1 }, "total", "catalog");
    expect(result.rows[1].total).toBe(100);
    expect(result.rows[1].percentile).toBe(100);
  });
  it("handles ties, singletons and outliers", () => {
    expect(percentile([2, 2, 2], 2)).toBe(50);
    expect(percentile([1, 2, 2, 3], 2)).toBe(50);
    expect(percentile([1], 1)).toBe(50);
    expect(percentile([1], 0)).toBe(0);
    expect(percentile([1, 2], 3)).toBe(100);
  });
});
