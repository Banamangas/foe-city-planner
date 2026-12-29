import { describe, expect, it } from "vitest";
import { changeLabel, removalPreview, restorePreview, withRemovals, effectiveArea, heat, influence, percentile, rank, type Snapshot, type Stats } from "./score";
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

it("reproduces verified ranking points for real road, road-free and combat-only buildings", () => {
  // Colonial Age values from the December 2026 release. The API keys are preserved.
  const snapshot: Snapshot = {
    ...data, metrics: ["forge_points", "goods", "Red Defense"],
    buildings: {
      1: { era: "ColonialAge", stats: [5, 4, false, false, [0, 80, 1, 140]] }, // Garden of Eternal Dreams
      2: { era: "ColonialAge", stats: [6, 4, true, false, [0, 26, 1, 52]] }, // Serene Eagle Mountain
      3: { era: "ColonialAge", stats: [1, 1, false, false, [2, 4]] }, // Sentinel Outpost Lv. 2
    },
  };
  const result = rank(map, snapshot, "raw", { forge_points: 15, goods: 69 }, "efficiency", "city");
  expect(result.rows.map(r => [r.total, r.area, r.efficiency])).toEqual([
    [0, 1, 0], [3978, 26, 153], [10860, 20, 543],
  ]);
});

it("ranks a connected chain once and keeps each patch's own contribution", () => {
  const members: Snapshot = { ...data, buildings: {
    1: { era: "IronAge", stats: [5, 6, true, false, [0, 270]], group: "1" },
    2: { era: "BronzeAge", stats: [2, 6, false, false, [0, 28]], group: "1" },
    3: { era: "IronAge", stats: small },
  } };
  const ranked = rank(map, members, "raw", { fp: 1 }, "efficiency", "city");
  expect(ranked.population).toBe(2);
  expect(ranked.count).toBe(3);
  const patch = ranked.byId.get("2")!;
  expect(patch.row.chain).toEqual({ head: "1", size: 2, ownTotal: 28, ownArea: 12 });
  expect(patch.row.efficiency).toBeCloseTo(298 / 44.5);
  expect(patch.row.total).toBe(298);
  expect(removalPreview(patch.row)).toEqual({ total: 270, area: 32.5, efficiency: 270 / 32.5 });
  expect(removalPreview(ranked.byId.get("1")!.row)).toBeUndefined();
  expect(removalPreview(ranked.byId.get("3")!.row)).toBeUndefined();
  expect(patch.color).toBe(ranked.byId.get("1")!.color);
  expect(patch.row.percentile).toBe(0);
  expect(rank(map, members, "raw", { fp: 1 }, "total", "city").byId.get("2")!.row.percentile).toBe(100);
});

it("rescores only the chain that planned removals shorten", () => {
  const members: Snapshot = { ...data, buildings: {
    1: { era: "IronAge", stats: [5, 6, true, false, [0, 270]], group: "1" },
    2: { era: "BronzeAge", stats: [2, 6, false, false, [0, 28]], group: "1" },
    3: { era: "IronAge", stats: small },
  } };
  const ranked = rank(map, members, "raw", { fp: 1 }, "efficiency", "city");
  const removed = withRemovals(ranked, "efficiency", [2]);
  for (const id of ["1", "2"]) expect(removed.get(id)!.row).toMatchObject({ total: 270, area: 32.5, chain: { size: 1 } });
  expect(restorePreview(removed.get("2")!.row)).toEqual({ total: 298, area: 44.5, efficiency: 298 / 44.5 });
  expect(removed.get("3")).toBe(ranked.byId.get("3"));
  expect(ranked.byId.get("1")!.row.total).toBe(298);
  // A piece that can't reach its main building counts as disconnected.
  const lost = withRemovals(ranked, "efficiency", [], [2]);
  expect(lost.get("1")!.row.total).toBe(270);
  expect(lost.get("2")).toMatchObject({ color: heat(null), row: { reason: "chainLoose", percentile: null } });
  // Without its main building there is no chain to rescore.
  expect(withRemovals(ranked, "efficiency", [1])).toBe(ranked.byId);
  expect(withRemovals(ranked, "efficiency", [3])).toBe(ranked.byId);
});

it("formats efficiency changes without dividing by zero or reversing negative baselines", () => {
  const fmt = new Intl.NumberFormat("fr", { maximumFractionDigits: 2 }).format;
  expect(changeLabel(80, 90, fmt, true)).toBe("12,5%");
  expect(changeLabel(80, 70, fmt, true)).toBe("−12,5%");
  expect(changeLabel(0, 0, fmt, true)).toBe("0");
  expect(changeLabel(0, 5, fmt, true)).toBe("+5");
  expect(changeLabel(-2, -1, fmt, true)).toBe("+1");
  expect(changeLabel(1, 0.99999999999, fmt, true)).toBe("0%");
});

describe("influence", () => {
  const sample = (mode: "classic" | "normalised") => ({
    version: "1", era: null, metrics: ["a", "b", "c", "d", "e"], buildings: {},
    presets: { p: { mode, weights: {} } },
    reference: [[1, 1, false, false, [0, 10, 1, 100, 2, 1, 4, 5]]],
  }) as Snapshot;
  const weights = { a: 1, b: 0.3, c: 0.1, d: 1 };
  it("compares the weights themselves in a normalised preset", () => {
    expect(influence(sample("normalised"), "p", weights))
      .toEqual({ a: "high", b: "medium", c: "low", d: "noData", e: "ignored" });
  });
  it("uses the best value a building reaches in a classic preset", () => {
    expect(influence(sample("classic"), "p", weights))
      .toEqual({ a: "medium", b: "high", c: "low", d: "noData", e: "ignored" });
  });
});

it("splits own production from boosts and avoids scoring the same boost twice", () => {
  const snapshot: Snapshot = { ...data, metrics: ["coins", "Coin %"],
    boostPeaks: { coins: 20 }, buildings: {
      1: { era: "IronAge", stats: [1, 1, false, false, [0, 140, 1, 20]], indirect: [0, 20] },
    }, reference: [[1, 1, false, false, [0, 200, 1, 25]]] };
  const weights = { coins: 1, "Coin %": 10 };
  for (const scope of ["city", "catalog"] as const) {
    const row = rank(map, snapshot, "farm", weights, "total", scope).rows[0];
    expect(row.total).toBe(70);
    expect(row.parts.map(p => [p.value, p.points, !!p.indirect])).toEqual([[120, 60, false], [20, 10, true]]);
    expect(rank(map, snapshot, "raw", { "Coin %": 10 }, "total", scope).rows[0].total).toBe(200);
  }
  expect(influence(snapshot, "farm", weights)["boost.coins"]).toBe("low");
});

it("distinguishes unsupported, ignored and weighted boosts across goods ages", () => {
  const snapshot: Snapshot = { ...data, metrics: ["goods", "prev_age_goods", "forge_points"],
    boostPeaks: { prev_age_goods: 8 }, buildings: {}, reference: [[1, 1, false, false, [0, 100, 1, 10, 2, 20]]] };
  expect(influence(snapshot, "raw", { goods: 1, prev_age_goods: 2, forge_points: 1 }))
    .toMatchObject({ "boost.goods": "medium", "boost.fp": "noData", "boost.coins": "ignored" });
  expect(influence(snapshot, "farm", { goods: 1, prev_age_goods: 2 }))
    .toMatchObject({ "boost.goods": "high", "boost.fp": "ignored" });
});
