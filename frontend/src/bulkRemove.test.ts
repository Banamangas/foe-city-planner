import { expect, it } from "vitest";
import { copyGroups, storeCopies } from "./bulkRemove";
import { emptyEdits } from "./edits";
import type { LoadResponse } from "./types";

const b = (entity_id: number, x: number, over: object = {}) => ({
  row: { entity_id, name: "Field", width: 1, length: 1, needs_road: false, is_townhall: false,
    cityentity_id: "FIELD", era: "IronAge", chain_main: null, ...over },
  view: { id: entity_id, x: x * 10, y: 0, w: 10, h: 10 },
});
const all = [
  b(1, 0, { is_townhall: true }), b(2, 1, { type: "greatbuilding" }),
  b(10, 5, { cityentity_id: "FARM", chain_id: "f", is_chain_head: true, chain_main: 10 }),
  ...[11, 12, 13].map((id, i) => b(id, 6 + i, { chain_id: "f", chain_main: 10 })),
  b(21, 20, { chain_id: "f", chain_main: 20 }), b(30, 30), b(31, 29), b(32, 31, { era: null }),
];
const city = { buildings: all.map((a) => a.row), map_view: { cell: 10, buildings: all.map((a) => a.view) } } as unknown as LoadResponse;

it("separates eras and chains, and never offers protected or main buildings", () => {
  expect(copyGroups(city).map((g) => g.copies.map((c) => c.id))).toEqual([[13, 12, 11], [31, 30], [21], [32]]);
});

it("takes chain pieces from the end, skips copies already picked, and puts the last ones back first", () => {
  const g = copyGroups(city)[0];
  let e = storeCopies({ ...emptyEdits(), remove: [12, 30] }, g, 1, true, city);
  expect(e.remove).toEqual([12, 13, 30]);
  e = storeCopies(e, g, 1, true, city);
  expect(e.remove).toEqual([11, 12, 13, 30]);
  expect(storeCopies(e, g, 2, false, city).remove).toEqual([13, 30]);
});
