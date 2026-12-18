// The Choose step's layout cards: what each card says, and the orders they can be sorted in.
import type { CityStats, LayoutEntry } from "./types";

export type CardSort = "roads" | "moved" | "free";
export const CARD_SORTS: CardSort[] = ["roads", "moved", "free"];

/** Best first for every order; ties fall back to fewer roads, then the order found. */
export function sortLayouts(layouts: LayoutEntry[], by: CardSort): LayoutEntry[] {
  const key = (l: LayoutEntry): number =>
    by === "moved" ? l.moved ?? Number.MAX_SAFE_INTEGER : by === "free" ? -l.stats.free_cells : l.stats.roads;
  return [...layouts].sort((a, b) => key(a) - key(b) || a.stats.roads - b.stats.roads || a.id - b.id);
}

export type CardFacts = { roads: number; gain: number | null; moved: number | null; freeGain: number | null };

export function cardFacts(l: LayoutEntry, before: CityStats | null | undefined): CardFacts {
  return {
    roads: l.stats.roads,
    gain: before ? before.roads - l.stats.roads : null,
    moved: typeof l.moved === "number" ? l.moved : null,
    freeGain: before ? l.stats.free_cells - before.free_cells : null,
  };
}
