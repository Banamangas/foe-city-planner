/** Pure helpers to put several existing copies in storage at once. */
import { isGreatBuilding, setRemoved } from "./edits";
import type { BuildingSummary, Edits, LoadResponse } from "./types";

export type Copy = { id: number; column: number; row: number };
export type CopyGroup = {
  key: string; building: BuildingSummary; main: BuildingSummary | null;
  /** Every copy on the loaded map, in the order they are picked. */
  copies: Copy[];
};

/** Copies that are interchangeable: same full id, era and chain. Town Hall and
 *  Great Buildings stay; a chain's main building is only removed from the map,
 *  because its linked pieces leave with it. */
export function copyGroups(city: LoadResponse): CopyGroup[] {
  const { cell, buildings: views } = city.map_view;
  const at = new Map(views.map((v) => [Number(v.id), v]));
  const byId = new Map(city.buildings.map((b) => [Number(b.entity_id), b]));
  const groups = new Map<string, CopyGroup>();
  for (const b of city.buildings) {
    if (b.is_townhall || b.is_chain_head || isGreatBuilding(b)) continue;
    const view = at.get(Number(b.entity_id));
    if (!view) continue;
    const key = JSON.stringify([b.cityentity_id ?? [b.name, b.width, b.length], b.era ?? null, b.chain_main ?? null]);
    const group = groups.get(key)
      ?? { key, building: b, main: byId.get(Number(b.chain_main ?? NaN)) ?? null, copies: [] };
    group.copies.push({
      id: Number(b.entity_id), column: Math.round(view.x / cell) + 1, row: Math.round(view.y / cell) + 1,
    });
    groups.set(key, group);
  }
  for (const g of groups.values()) {
    const main = g.main && at.get(Number(g.main.entity_id));
    // Pieces leave from the end of their chain, so the rest stays linked.
    const far = (c: Copy) => (main
      ? Math.abs(c.column - 1 - main.x / cell) + Math.abs(c.row - 1 - main.y / cell) : 0);
    g.copies.sort((a, b) => far(b) - far(a) || a.row - b.row || a.column - b.column || a.id - b.id);
  }
  return [...groups.values()].sort((a, b) =>
    b.copies.length - a.copies.length || a.building.name.localeCompare(b.building.name));
}

/** Puts `n` more copies in storage, or takes the `n` picked last back out. */
export function storeCopies(edits: Edits, group: CopyGroup, n: number, on: boolean, city: LoadResponse): Edits {
  const removed = new Set(edits.remove);
  const ids = group.copies.map((c) => c.id).filter((id) => removed.has(id) !== on);
  return setRemoved(edits, on ? ids.slice(0, n) : ids.slice(-n), on, city.buildings);
}
