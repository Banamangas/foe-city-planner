import { describe, it, expect } from "vitest";
import {
  addCopies, catalogAdd, chainMains, chainNotices, chainRepairs, copiesLeft, customAdd, dropAddAt, editedView, emptyEdits, forServer,
  isEmptyEdits, normalizeEdits, parseCount, copyIndex, setCopies, setRelink, setRemoved, toggleRemove, withAdded,
} from "./edits";
import type { BuildingSummary, CatalogEntry, EditReport, Edits } from "./types";

const B = (id: number, extra: Partial<BuildingSummary> = {}): BuildingSummary => ({
  entity_id: id, name: `b${id}`, width: 2, length: 2, needs_road: false, is_townhall: false,
  cityentity_id: `C${id}`, ...extra,
});
const buildings = [
  B(1, { is_townhall: true, name: "Town Hall" }),
  B(2, { cityentity_id: "HOUSE", name: "House" }), B(3, { cityentity_id: "HOUSE", name: "House" }),
  B(10, { chain_id: "farm", is_chain_head: true, name: "Farm" }),
  B(11, { chain_id: "farm", is_chain_head: false, name: "Field" }),
  B(20, { chain_id: "farm", is_chain_head: true, name: "Farm 2" }),
];

describe("removal edits", () => {
  it("toggles a building and never the Town Hall", () => {
    let e = toggleRemove(emptyEdits(), 2, buildings);
    expect(e.remove).toEqual([2]);
    e = toggleRemove(e, 1, buildings);
    expect(e.remove).toEqual([2]);
    e = toggleRemove(e, 2, buildings);
    expect(isEmptyEdits(e)).toBe(true);
  });

  it("removes all of a type", () => {
    const ids = copyIndex(buildings).get(2)!;
    expect(ids).toEqual([2, 3]);
    expect(setRemoved(emptyEdits(), ids, true, buildings).remove).toEqual([2, 3]);
    expect(copyIndex(buildings).get(1) ?? []).toEqual([]);   // townhall excluded
  });

  it("drops a relink when its main is kept again", () => {
    let e = setRemoved(emptyEdits(), [10], true, buildings);
    e = setRelink(e, 10, 20);
    expect(e.relink).toEqual({ "10": 20 });
    e = setRemoved(e, [10], false, buildings);
    expect(e.relink).toEqual({});
  });
});

describe("additions", () => {
  const field: CatalogEntry = {
    id: "FIELD", name: "Field", type: "decoration", width: 1, length: 2, needs_road: false,
    road_level: 0, chain_id: "farm", is_chain_head: false,
  };

  it("builds catalog and custom specs and strips UI labels for the server", () => {
    let e = addCopies(emptyEdits(), catalogAdd(field, 3, 20));
    e = addCopies(e, customAdd(3, 4, true, " Wonder ", 1));
    expect(forServer(e)).toEqual({
      remove: [],
      add: [{ cityentity_id: "FIELD", count: 3, link_to: 20 },
            { width: 3, length: 4, needs_road: true, name: "Wonder", count: 1 }],
    });
    expect(dropAddAt(e, 0).add).toHaveLength(1);
  });

  it.each([["1", 1], ["49", 49], ["51", 51], ["188", 188], ["998", 998], ["999", 999], [" 12 ", 12], ["007", 7],
    ["1000", null], ["0", null], ["-1", null], ["1.5", null], ["1.0", null], ["1e2", null], ["", null], ["true", null]])(
    "reads %j as %s, never rounding or clamping", (text, n) => expect(parseCount(text as string, 999)).toBe(n));

  it("adds, takes off and sets copies of one row", () => {
    let e = addCopies(emptyEdits(), catalogAdd(field, 120));
    e = setCopies(e, 0, e.add[0].count - 17);
    expect(e.add[0].count).toBe(103);
    e = addCopies(setCopies(e, 0, 90), catalogAdd(field, 1));
    expect(e.add).toHaveLength(1);
    expect(e.add[0].count).toBe(91);
    expect(setCopies(e, 0, 0).add).toEqual([]);
  });

  it("counts the limit as the server does: per chain target, per custom shape, whatever the name", () => {
    let e = addCopies(emptyEdits(), catalogAdd(field, 900, 10));
    expect(copiesLeft(e, catalogAdd(field, 1, 10), 999)).toBe(99);
    expect(copiesLeft(e, catalogAdd(field, 1, 20), 999)).toBe(999);
    e = addCopies(addCopies(e, customAdd(2, 3, false, "A", 500)), customAdd(2, 3, false, "B", 400));
    expect(e.add).toHaveLength(3);
    expect(copiesLeft(e, customAdd(2, 3, false, "C", 1), 999)).toBe(99);
    expect(copiesLeft(e, customAdd(2, 3, true, "A", 1), 999)).toBe(999);
    expect(copiesLeft(e, customAdd(3, 2, false, "A", 1), 999)).toBe(999);
  });

  it("reads old text quantities and leaves bad ones for the server to refuse", () => {
    const old = { remove: [], add: [{ cityentity_id: "A", count: "499" }, { cityentity_id: "B", count: 1.5 }] } as any;
    expect(normalizeEdits(old).add.map((a) => a.count)).toEqual([499, 1.5]);
  });

  it("lists the chain's main buildings still on the map", () => {
    expect(chainMains(buildings, "farm", emptyEdits()).map((b) => b.entity_id)).toEqual([10, 20]);
    const e = setRemoved(emptyEdits(), [20], true, buildings);
    expect(chainMains(buildings, "farm", e).map((b) => b.entity_id)).toEqual([10]);
  });

  it("normalizes a saved edit set", () => {
    expect(normalizeEdits(null)).toEqual({ remove: [], add: [], relink: {} });
    expect(normalizeEdits({ remove: [4], add: [] }).relink).toEqual({});
  });
});

describe("report notices and result names", () => {
  const report = {
    reattached: [{ removed: 11, moved: [12, 13], to: 10, to_name: "Farm", ok: true }],
    cascades: [{ main: 20, main_name: "Farm 2", stored: [21], relink_candidates: [{ entity_id: 10, name: "Farm" }] }],
    warnings: ["careful"],
  } as unknown as EditReport;

  it("says which pieces are reattached and which go to store", () => {
    const n = chainNotices(report, (id) => `P${id}`);
    expect(n[0]).toMatchObject({ kind: "reattach", ids: [12, 13] });
    expect(n[0].text).toBe("P11 removed: P12, P13 will be reattached to Farm");
    expect(n[1]).toMatchObject({ kind: "store", main: 20 });
    expect(n[1].candidates).toEqual([{ entity_id: 10, name: "Farm" }]);
    expect(n[2]).toEqual({ kind: "warn", text: "careful" });
  });

  it("names added buildings from the catalog", () => {
    const m = withAdded(new Map(), [{
      entity_id: 99, cityentity_id: "HOUSE", name: "House", width: 2, length: 2,
      needs_road: true, road_level: 1, chain_id: null, link_to: null, placed: true, x: 0, y: 0,
    }]);
    expect(m.get("99")?.name).toBe("House (new)");
    expect(m.get("99")?.needs_road).toBe(true);
  });

  it("takes the added-name suffix as a parameter", () => {
    const m = withAdded(new Map(), [{
      entity_id: 99, cityentity_id: "HOUSE", name: "Maison", width: 2, length: 2,
      needs_road: true, road_level: 1, chain_id: null, link_to: null, placed: true, x: 0, y: 0,
    }], " (nouveau)");
    expect(m.get("99")?.name).toBe("Maison (nouveau)");
  });
});

describe("editedView: what the current map shows for an edit set", () => {
  const V = (id: number, x: number, w = 2, h = 6) =>
    ({ id, x: x * 10, y: 0, w: w * 10, h: h * 10, name: `b${id}`, size: "", needs_road: false, townhall: false });
  // main 1 at x=0 (3 wide), patches 2,3,4 at x=3,5,7; removing 2 cuts off 3 and 4
  const view = [V(1, 0, 3), V(2, 3), V(3, 5), V(4, 7), V(9, 20)];
  const cut = { removed: 2, moved: [3, 4], to: 1, to_name: "b1", ok: true, offset: [-2, 0] as [number, number] };
  const report = (over: Partial<EditReport> = {}): EditReport => ({
    removed: [2], to_store: [], cascades: [], added: [], warnings: [], not_composable: [],
    reattached: [cut],
    seed: { possible: true, reason: null }, space: {} as EditReport["space"], ...over,
  });
  const edits = (...remove: number[]) => ({ remove, add: [], relink: {} });
  const off = (r: ReturnType<typeof editedView>) => r.filter((b) => b.off).map((b) => Number(b.id));

  it("keeps every chain piece in place and greys only the removed one", () => {
    const r = editedView(view, edits(2), report());
    expect(r.map((b) => b.x)).toEqual(view.map((b) => b.x));
    expect(off(r)).toEqual([2]);
  });

  it("greys removed buildings and patches a cascade sends to store", () => {
    const rep = report({ removed: [1], reattached: [],
      cascades: [{ main: 1, main_name: "b1", stored: [2, 3, 4], relink_candidates: [] }] });
    expect(off(editedView(view, edits(1), rep))).toEqual([1, 2, 3, 4]);
  });

  it("without a report (or a stale one) it only greys the removed buildings", () => {
    expect(off(editedView(view, edits(9), report()))).toEqual([9]);
    expect(off(editedView(view, edits(2), null))).toEqual([2]);
  });

  it("announces one repair per cut chain, never from a stale report", () => {
    expect(chainRepairs(edits(2), report())).toEqual({ repairs: [{ main: 1, name: "b1", ok: true }], lost: [] });
    expect(chainRepairs(edits(2, 3), report({ removed: [2, 3],
      reattached: [cut, { ...cut, removed: 3, moved: [4] }] })).repairs).toHaveLength(1);
    expect(chainRepairs(edits(9), report()).repairs).toEqual([]);
    // Everything behind the gap was removed too: nothing to reconnect.
    expect(chainRepairs(edits(2, 3, 4), report({ removed: [2, 3, 4] })).repairs).toEqual([]);
  });

  it("does not promise a repair the server could not make", () => {
    const failed = { ...cut, ok: false };
    expect(chainRepairs(edits(2), report({ reattached: [failed] })))
      .toEqual({ repairs: [{ main: 1, name: "b1", ok: false }], lost: [3, 4] });
    expect(chainRepairs(edits(2), report({ reattached: [failed], relinked: [{ entity_id: 3 }] })).lost).toEqual([4]);
    expect(chainRepairs(edits(2), report({ not_composable: [{ members: [1, 3, 4], names: [] }] })).repairs[0].ok).toBe(false);
  });
});

describe("Great Building storage", () => {
  it("protects a Great Building by prefix or type while allowing an old removal to be undone", () => {
    const rows = [...buildings, B(8, { type: "greatbuilding" }), B(9, { cityentity_id: "X_Test" })];
    const draft = setRemoved(emptyEdits(), [2, 8, 9], true, rows);
    expect(draft.remove).toEqual([2]);
    for (const id of [8, 9]) {
      expect(toggleRemove(draft, id, rows)).toBe(draft);
      expect(copyIndex(rows).get(id) ?? []).toEqual([]);
      expect(toggleRemove({ ...draft, remove: [2, id] }, id, rows).remove).toEqual([2]);
    }
  });
});

it("keeps advanced remove-all within one era and chain, and excludes mains", () => {
  const part = { cityentity_id: "FIELD", era: "IronAge", chain_id: "farm", chain_main: 10 };
  const rows = [B(11, part), B(12, part), B(13, { ...part, era: "BronzeAge" }),
    B(21, { ...part, chain_main: 20 }), B(30, { ...part, chain_main: null })];
  expect(copyIndex(rows).get(11)).toEqual([11, 12]);
  expect(copyIndex(buildings).get(10) ?? []).toEqual([]);
});

it("counts automatic patches against the same target as their explicit copies", () => {
  const part = { cityentity_id: "FIELD", count: 950 };
  const target = { ...part, link_to: 10 };
  expect(copiesLeft({ remove: [], add: [target] }, part, 999)).toBe(49);
  expect(copiesLeft({ remove: [], add: [part] }, target, 999)).toBe(49);
});

it("defaults missing legacy counts to one just like the server", () => {
  const draft = normalizeEdits({ remove: [], add: [{ cityentity_id: "FIELD" }] } as unknown as Edits);
  expect(draft.add[0].count).toBe(1);
});

it("keeps different custom effects separate under one shared shape limit", () => {
  let edits = emptyEdits();
  for (const n of [null, 0, 15, -20, 15]) {
    edits = addCopies(edits, customAdd(1, 1, false, "Hut", 100, n));
  }
  expect(edits.add.map(a => [a.count, a.custom_population])).toEqual([
    [100, undefined], [100, 0], [200, 15], [100, -20],
  ]);
  expect(copiesLeft(edits, customAdd(1, 1, false, "Other", 1, -3), 999)).toBe(499);
  expect(forServer(setCopies(edits, 1, 7)).add[1]).toMatchObject({ count: 7, custom_population: 0 });
  expect(forServer(edits).add[0]).not.toHaveProperty("custom_population");
});
