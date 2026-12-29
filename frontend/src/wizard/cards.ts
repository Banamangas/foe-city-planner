// The Choose step's layout cards: what each card says, and the orders they can be sorted in.
import type { CityStats, LayoutEntry } from "./types";

export type CardSort = "roads" | "moved" | "free" | "area";
export const CARD_SORTS: CardSort[] = ["roads", "moved", "free", "area"];

/** Orders free rectangles like the server (foeopt.free_space.rect_rank): a strip under three
 *  squares wide fits few buildings, so any wider rectangle beats it; then the larger area. */
export function areaRank(s: Pick<CityStats, "free_rect">): number {
  const [w, h] = s.free_rect ?? [0, 0];
  return Math.min(w, h, 3) * 1e6 + w * h;
}

/** The server's order of free space (foeopt.free_space.free_rank): a square nothing fits in
 *  cancels one square of the big area. */
export function spaceRank(s: Pick<CityStats, "free_rect" | "wasted_cells">): number {
  return areaRank(s) - (s.wasted_cells ?? 0);
}

/** Best first for every order; ties fall back to fewer roads, the best free space, then the order found. */
export function sortLayouts(layouts: LayoutEntry[], by: CardSort): LayoutEntry[] {
  const key = (l: LayoutEntry): number =>
    by === "moved" ? l.moved ?? Number.MAX_SAFE_INTEGER : by === "free" ? -l.stats.free_cells
      : by === "area" ? -areaRank(l.stats) : l.stats.roads;
  return [...layouts].sort((a, b) => key(a) - key(b) || a.stats.roads - b.stats.roads
    || spaceRank(b.stats) - spaceRank(a.stats) || a.id - b.id);
}

export type CardFacts = {
  roads: number; gain: number | null; moved: number | null; freeGain: number | null;
  area: [number, number] | null; wasted: number | null;
};

export function cardFacts(l: LayoutEntry, before: CityStats | null | undefined): CardFacts {
  return {
    roads: l.stats.roads,
    gain: before ? before.roads - l.stats.roads : null,
    moved: typeof l.moved === "number" ? l.moved : null,
    freeGain: before ? l.stats.free_cells - before.free_cells : null,
    area: l.stats.free_rect && l.stats.free_rect[0] > 0 ? l.stats.free_rect : null,
    wasted: l.stats.wasted_cells ?? null,
  };
}
