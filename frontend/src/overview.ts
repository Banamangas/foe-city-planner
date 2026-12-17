// City overview: building categories, road counts by level, the largest free rectangle,
// what changed between the current and an optimized layout. Pure functions over map-view
// coordinates (pixels = grid * cell), shared by the map and the side panels.
import type { BuildingView, MapView, RoadView } from "./types";

export const CATEGORIES = [
  "townhall", "great", "special", "residential", "production", "goods", "culture", "military", "other",
] as const;
export type Category = (typeof CATEGORIES)[number];

/** Fixed colours, readable on the light wizard and the dark advanced page. */
export const CATEGORY_COLORS: Record<Category, string> = {
  townhall: "#c0392b", great: "#8e44ad", special: "#e67e22", residential: "#5dade2",
  production: "#a0522d", goods: "#f1c40f", culture: "#27ae60", military: "#7f8c8d", other: "#bdbdbd",
};

/** Category from the game id's prefix (W_ = event and special buildings), then the catalog type. */
export function categoryOf(cityentityId: string | undefined, type: string | undefined, townhall = false): Category {
  if (townhall || type === "main_building") return "townhall";
  const id = cityentityId ?? "";
  if (type === "greatbuilding" || id.startsWith("X_")) return "great";
  if (id.startsWith("W_")) return "special";
  switch (type) {
    case "residential": return "residential";
    case "production": case "random_production": case "clan_power_production": return "production";
    case "goods": case "cultural_goods_production": return "goods";
    case "culture": case "decoration": case "diplomacy": case "static_provider": return "culture";
    case "military": return "military";
    default: return "other";
  }
}

export function countByCategory(buildings: BuildingView[]): Partial<Record<Category, number>> {
  const out: Partial<Record<Category, number>> = {};
  for (const b of buildings) {
    const c = categoryOf(b.cityentity_id, b.type, b.townhall);
    out[c] = (out[c] ?? 0) + 1;
  }
  return out;
}

export function roadsByLevel(roads: RoadView[]): { one: number; two: number } {
  let two = 0;
  for (const r of roads) if (r.level >= 2) two += 1;
  return { one: roads.length - two, two };
}

const key = (x: number, y: number) => `${x},${y}`;

/** Roads only in `before`, only in `after`, and in both (by cell). */
export function roadChanges(before: RoadView[], after: RoadView[]) {
  const a = new Set(after.map((r) => key(r.x, r.y)));
  const b = new Set(before.map((r) => key(r.x, r.y)));
  return {
    removed: before.filter((r) => !a.has(key(r.x, r.y))),
    added: after.filter((r) => !b.has(key(r.x, r.y))),
    kept: after.filter((r) => b.has(key(r.x, r.y))),
  };
}

/** Ids of buildings whose spot differs from the current city (new ones included). */
export function movedIds(current: BuildingView[], optimized: BuildingView[]): Set<string> {
  const at = new Map(current.map((b) => [String(b.id), `${b.x},${b.y}`]));
  const out = new Set<string>();
  for (const b of optimized) if (at.get(String(b.id)) !== `${b.x},${b.y}`) out.add(String(b.id));
  return out;
}

/** Largest empty rectangle (in squares) inside the city area, with these buildings and roads.
 *  Buildings never rotate in the game, so w x h is reported as found; ties keep the wider one. */
export function largestFreeRect(view: MapView, buildings: BuildingView[], roads: RoadView[]): { w: number; h: number } {
  const c = view.cell;
  const W = Math.round(view.width / c), H = Math.round(view.height / c);
  if (W <= 0 || H <= 0) return { w: 0, h: 0 };
  const free = new Uint8Array(W * H);
  for (const [x, y] of view.region) {
    const gx = Math.round(x / c), gy = Math.round(y / c);
    if (gx >= 0 && gy >= 0 && gx < W && gy < H) free[gy * W + gx] = 1;
  }
  const block = (gx: number, gy: number) => {
    if (gx >= 0 && gy >= 0 && gx < W && gy < H) free[gy * W + gx] = 0;
  };
  for (const r of roads) block(Math.round(r.x / c), Math.round(r.y / c));
  for (const b of buildings) {
    const x0 = Math.round(b.x / c), y0 = Math.round(b.y / c);
    for (let dy = 0; dy < Math.round(b.h / c); dy++) for (let dx = 0; dx < Math.round(b.w / c); dx++) block(x0 + dx, y0 + dy);
  }
  // Maximal rectangle in a histogram, row by row.
  const heights = new Int32Array(W);
  let best = { w: 0, h: 0 };
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) heights[x] = free[y * W + x] ? heights[x] + 1 : 0;
    const stack: number[] = [];
    for (let x = 0; x <= W; x++) {
      const hgt = x === W ? 0 : heights[x];
      while (stack.length && heights[stack[stack.length - 1]] >= hgt) {
        const top = stack.pop()!;
        const h = heights[top];
        const left = stack.length ? stack[stack.length - 1] + 1 : 0;
        const w = x - left;
        if (w * h > best.w * best.h || (w * h === best.w * best.h && w > best.w)) best = { w, h };
      }
      stack.push(x);
    }
  }
  return best;
}
