import { describe, expect, it } from "vitest";
import { changesSummary } from "./edits";
import { clickTogglesRemoval, mapLabels } from "../components/CityMap";

describe("step 2 edit helpers", () => {
  it("summarises removed and added counts", () => {
    expect(changesSummary({ remove: [1, 2], add: [{ cityentity_id: "A", count: 2 }] }))
      .toEqual({ removed: 2, added: 2 });
  });
});

describe("CityMap options", () => {
  it("mapLabels defaults to today's English and merges overrides", () => {
    expect(mapLabels()).toEqual({
      current: "Current", optimized: "Optimized", fit: "Fit", townhall: "town hall",
      needsRoad: "needs a road", removedClickToKeep: "removed (click to keep)",
    });
    expect(mapLabels({ fit: "Ajuster" }).fit).toBe("Ajuster");
    expect(mapLabels({ fit: "Ajuster" }).current).toBe("Current");
  });
  it("clicks toggle removal only when editable and in the current view", () => {
    expect(clickTogglesRemoval(true, false)).toBe(true);
    expect(clickTogglesRemoval(false, false)).toBe(false);
    expect(clickTogglesRemoval(true, true)).toBe(false);
  });
});
