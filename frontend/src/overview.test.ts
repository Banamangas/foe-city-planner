import { describe, expect, it } from "vitest";
import { categoryOf, countByCategory, largestFreeRect, movedIds, roadChanges, roadsByLevel } from "./overview";
import type { BuildingView, MapView } from "./types";

const bv = (id: number, x: number, y: number, w = 1, h = 1, extra: Partial<BuildingView> = {}): BuildingView =>
  ({ id, x, y, w, h, name: "b", size: "", needs_road: false, townhall: false, ...extra });

describe("categoryOf", () => {
  it("uses the townhall flag, the id prefix, then the type", () => {
    expect(categoryOf("H_Main", "main_building")).toBe("townhall");
    expect(categoryOf("X_Arc", "greatbuilding")).toBe("great");
    expect(categoryOf("W_MultiAge_X", "residential")).toBe("special");
    expect(categoryOf("R_Home", "residential")).toBe("residential");
    expect(categoryOf("L_Rand", "random_production")).toBe("production");
    expect(categoryOf("B_Cult", "cultural_goods_production")).toBe("goods");
    expect(categoryOf("D_Deco", "decoration")).toBe("culture");
    expect(categoryOf(undefined, undefined)).toBe("other");
    expect(categoryOf("Q", "x", true)).toBe("townhall");
  });
  it("counts per category", () => {
    expect(countByCategory([bv(1, 0, 0, 1, 1, { type: "military" }), bv(2, 1, 0, 1, 1, { type: "military" })]))
      .toEqual({ military: 2 });
  });
});

describe("roads", () => {
  const before = [{ x: 0, y: 0, level: 1 }, { x: 1, y: 0, level: 2 }];
  const after = [{ x: 1, y: 0, level: 2 }, { x: 2, y: 0, level: 1 }];
  it("counts by level", () => expect(roadsByLevel(before)).toEqual({ one: 1, two: 1 }));
  it("splits removed, added and kept", () => {
    const c = roadChanges(before, after);
    expect([c.removed.length, c.added.length, c.kept.length]).toEqual([1, 1, 1]);
    expect(c.removed[0].x).toBe(0);
  });
});

describe("movedIds", () => {
  it("lists buildings that changed spot or are new", () => {
    expect([...movedIds([bv(1, 0, 0), bv(2, 5, 5)], [bv(1, 0, 0), bv(2, 6, 5), bv(3, 0, 1)])]).toEqual(["2", "3"]);
  });
});

describe("largestFreeRect", () => {
  // 5 x 4 area, cell 1; a building fills x 0-1, a road at (2,0).
  const region: [number, number][] = [];
  for (let y = 0; y < 4; y++) for (let x = 0; x < 5; x++) region.push([x, y]);
  const view = { cell: 1, width: 5, height: 4, region } as unknown as MapView;
  it("finds the biggest empty rectangle", () => {
    expect(largestFreeRect(view, [bv(1, 0, 0, 2, 4)], [{ x: 2, y: 0, level: 1 }])).toEqual({ w: 3, h: 3 });
    expect(largestFreeRect(view, [], [])).toEqual({ w: 5, h: 4 });
  });
});
