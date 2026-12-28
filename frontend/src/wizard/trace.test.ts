import { describe, expect, it } from "vitest";
import { clock, levelCounts, lowestFit, probedCount, sinceImprovement, summaryLines } from "./trace";
import type { RunReport, RunTrace } from "./types";

const trace: RunTrace = {
  phases: [[0, "seed"], [2, "walk"], [80, "objective_polish"], [150, "mutation_polish"], [280, "exact"]],
  history: [[1, 100, "seed"], [30, 92, "walk"], [70, 90, "walk"], [120, 88, "objective_polish"]],
  levels: { "95": "FEASIBLE", "90": "FEASIBLE", "85": "INFEASIBLE", "87": "UNDERSAMPLED" },
  last_level: 87,
};
const report = (over: Partial<RunReport> = {}): RunReport =>
  ({ trace, elapsed: 300, stopped: false, probed: 640, startRoads: 100, ...over });

describe("trace helpers", () => {
  it("counts road counts by outcome", () => {
    expect(levelCounts(trace)).toEqual({ tried: 4, fit: 2, refused: 1, undecided: 1 });
    expect(levelCounts(null)).toEqual({ tried: 0, fit: 0, refused: 0, undecided: 0 });
    expect(lowestFit(trace)).toBe(90);
  });
  it("time since the last gain", () => {
    expect(sinceImprovement(trace, 200)).toBe(80);
    expect(sinceImprovement({ ...trace, history: [] }, 200)).toBeNull();
    expect(clock(125.4)).toBe("2:05");
  });
  it("sums probed networks from level_coverage", () => {
    expect(probedCount({ level_coverage: { "90": { probed: 12 }, "85": { probed: 30 } } })).toBe(42);
    expect(probedCount({})).toBeNull();
  });
});

describe("summaryLines", () => {
  it("one line per step, the walk's counts, then how it ended", () => {
    const keys = summaryLines(report()).map((l) => l.key);
    expect(keys).toEqual([
      "trace.noGain",           // reading: the seed is the player's city (100 = start)
      "trace.walk", "trace.gain", // sketching: 100 -> 90
      "trace.gain",             // fitting: 90 -> 88
      "trace.noGain",           // trying
      "trace.noGain",           // finishing
      "trace.endTime",
    ]);
    const gain = summaryLines(report())[2];
    expect(gain.vars).toMatchObject({ phase: "phase.sketching", from: 100, to: 90, time: "1:18" });
    expect(summaryLines(report())[1].vars).toMatchObject({ tried: 4, probed: 640 });
  });
  it("says when nothing beat the city, and when the player stopped", () => {
    const flat: RunTrace = { ...trace, history: [[1, 100, "seed"]] };
    const keys = summaryLines(report({ trace: flat, stopped: true, elapsed: 40 })).map((l) => l.key);
    expect(keys.slice(-2)).toEqual(["trace.endNoBetter", "trace.endStopped"]);
  });
  it("says what grouping the free space gained", () => {
    const packed: RunTrace = { ...trace, phases: [...trace.phases, [283, "packing"]] };
    const line = (packing: RunReport["packing"]) => summaryLines(report({ trace: packed, packing })).slice(-2)[0];
    expect(line({ before: [6, 3], after: [11, 10], layouts: 2 }))
      .toMatchObject({ key: "trace.packed", vars: { from: "6 × 3", to: "11 × 10", time: "0:17" } });
    expect(line({ before: [6, 3], after: [6, 3], layouts: 0 }).key).toBe("trace.notPacked");
    expect(line(undefined).key).toBe("trace.notPacked");
  });
  it("says when no layout was found", () => {
    const none: RunTrace = { phases: [[0, "walk"]], history: [], levels: {}, last_level: null };
    expect(summaryLines(report({ trace: none })).map((l) => l.key)).toEqual(["trace.noGain", "trace.endNone", "trace.endTime"]);
  });
});
