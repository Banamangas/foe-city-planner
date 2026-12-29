import type { BuildingView } from "../types";

// Non-zero stats are alternating metric indices and values. The enclosing
// snapshot carries the column names and weights in the same version.
export type Stats = [width: number, height: number, road: boolean, limited: boolean, values: number[]];
export type Weights = Record<string, number>;
export type Snapshot = {
  version: string;
  era: string | null;
  metrics: string[];
  presets: Record<string, { mode: "classic" | "normalised"; weights: Weights }>;
  buildings: Record<string, { era: string | null; stats?: Stats; reason?: string; group?: string; indirect?: number[] }>;
  reference: Stats[];
  boostPeaks?: Record<string, number>;
  partialProduction?: boolean;
  missingBoosts?: boolean;
};

export type Metric = "efficiency" | "total";
export type Scope = "city" | "catalog";
export type Contribution = { name: string; value: number; points: number; indirect?: boolean };
export type Row = {
  building: BuildingView; id: string; era: string | null; stats?: Stats;
  reason?: string; area: number; total: number; efficiency: number;
  chain?: { head: string; size: number; ownTotal: number; ownArea: number };
  parts: Contribution[]; percentile: number | null;
};

// The theoretical share is independent of the current layout and of whether
// a player has temporarily disconnected this building.
export function effectiveArea([w, h, road]: Stats) {
  return w * h + (road ? Math.min(w, h) / 2 : 0);
}

function peaks(source: Stats[], names: string[]) {
  const peak = names.map(() => 0);
  for (const [, , , , values] of source) {
    for (let j = 0; j < values.length; j += 2) {
      const i = values[j];
      peak[i] = Math.max(peak[i], Math.abs(values[j + 1]));
    }
  }
  return peak;
}

function weighted(stats: Stats, factors: number[], names: string[], parts?: Contribution[], indirect?: number[]) {
  let total = 0;
  const values = stats[4];
  for (let j = 0; j < values.length; j += 2) {
    const index = values[j], value = values[j + 1], points = factors[index] * value;
    total += points;
    if (!parts || !points) continue;
    const name = names[index];
    const offset = indirect?.findIndex((n, i) => i % 2 === 0 && n === index) ?? -1;
    const extra = offset < 0 ? 0 : indirect![offset + 1];
    if (value !== extra) parts.push({ name, value: value - extra, points: factors[index] * (value - extra) });
    if (extra) parts.push({ name, value: extra, points: factors[index] * extra, indirect: true });
  }
  return total;
}

export const BOOST_OUTPUTS: Record<string, string[]> = {
  "boost.fp": ["forge_points"], "boost.goods": ["goods", "prev_age_goods", "next_age_goods"],
  "boost.guild_goods": ["guild_goods"], "boost.special_goods": ["special_goods"],
  "boost.coins": ["coins"], "boost.supplies": ["supplies"], "boost.medals": ["medals"],
};
export const PERCENT: Record<string, string> = {
  "boost.coins": "Coin %", "boost.supplies": "Supplies %", "boost.medals": "Medal Boost",
};

// A saved percentage weight remains useful when the resource itself is ignored.
export function scoringWeights(data: Snapshot, weights: Weights) {
  if (!data.boostPeaks) return weights;
  const active = { ...weights };
  for (const [boost, direct] of Object.entries(PERCENT)) {
    if (weights[BOOST_OUTPUTS[boost][0]]) active[direct] = 0;
  }
  return active;
}

export const LEVELS = ["high", "medium", "low", "noData", "ignored"] as const;
export type Level = typeof LEVELS[number];

/** How much each stat can weigh in a score: its weight times the best value one
 *  building reaches, compared with the strongest stat of the preset. Half of it
 *  or more is high, 15% or more is medium. In a normalised preset the best value
 *  always scores the same, so the weights compare directly. */
export function influence(data: Snapshot, preset: string, weights: Weights): Record<string, Level> {
  const catalog = peaks(data.reference, data.metrics);
  const city = peaks(Object.values(data.buildings).flatMap(b => b.stats ? [b.stats] : []), data.metrics);
  const normalised = data.presets[preset].mode === "normalised";
  const active = scoringWeights(data, weights);
  const reach: Record<string, number> = {};
  const counted = new Set<string>();
  for (const [i, k] of data.metrics.entries()) {
    const peak = catalog[i] || city[i];
    reach[k] = (active[k] ?? 0) * (normalised ? Number(peak > 0) : peak);
    if (active[k]) counted.add(k);
  }
  // Apply the same scale as rank() to the best indirect output for each
  // resource. As with other families, show the strongest goods age.
  const boosts = data.boostPeaks;
  if (boosts) for (const [key, outputs] of Object.entries(BOOST_OUTPUTS)) {
    const direct = PERCENT[key];
    reach[key] = reach[direct] ?? 0;
    if (active[direct]) counted.add(key);
    for (const k of outputs) {
      if (!active[k]) continue;
      counted.add(key);
      const i = data.metrics.indexOf(k);
      const peak = catalog[i] || city[i];
      if (peak) reach[key] = Math.max(reach[key], reach[k] * (boosts[k] ?? 0) / peak);
    }
  }
  const top = Math.max(...Object.values(reach));
  return Object.fromEntries(Object.entries(reach).map(([k, points]) => {
    const share = top ? points / top : 0;
    return [k, !counted.has(k) ? "ignored" : !share ? "noData" : share >= 0.5 ? "high" : share >= 0.15 ? "medium" : "low"];
  }));
}

/** Mid-rank for ties, 50 for a uniform population, and endpoints for outliers. */
export function percentile(sorted: number[], score: number): number {
  if (!sorted.length) return 50;
  if (score < sorted[0]) return 0;
  if (score > sorted[sorted.length - 1]) return 100;
  if (sorted.length === 1) return 50;
  function bound(includeEqual: boolean) {
    let lo = 0, hi = sorted.length;
    while (lo < hi) {
      const m = (lo + hi) >>> 1;
      if (sorted[m] < score || (includeEqual && sorted[m] === score)) lo = m + 1;
      else hi = m;
    }
    return lo;
  }
  return (bound(false) + bound(true) - 1) * 50 / (sorted.length - 1);
}

export function rank(buildings: BuildingView[], data: Snapshot, preset: string,
                     weights: Weights, metric: Metric, scope: Scope) {
  // A single common scale makes buildings from different eras comparable.
  // Switching the comparison group changes colours, never the point values.
  const active = scoringWeights(data, weights);
  const factors = data.metrics.map(k => active[k] ?? 0);
  if (data.presets[preset].mode === "normalised") {
    const city = peaks(Object.values(data.buildings).flatMap(b => b.stats ? [b.stats] : []), data.metrics);
    const catalog = peaks(data.reference, data.metrics);
    // An older variant can still produce something absent from all newer ones.
    factors.forEach((weight, i) => {
      const peak = catalog[i] || city[i];
      factors[i] = peak ? weight * 100 / peak : 0;
    });
  }
  const rows: Row[] = buildings.map(building => {
    const id = String(building.id);
    const item = data.buildings[id];
    const stats = item?.stats;
    const parts: Contribution[] = [];
    const total = stats ? weighted(stats, factors, data.metrics, parts, item.indirect) : 0;
    const area = stats ? effectiveArea(stats) : 0;
    parts.sort((a, b) => Math.abs(b.points) - Math.abs(a.points));
    return { building, id, era: item?.era ?? null, area, total, stats, parts,
      efficiency: area ? total / area : 0, percentile: null,
      reason: stats ? undefined : item?.reason ?? "missingStats" };
  });
  const scored = rows.filter(r => r.stats);
  // Keep the selected piece's breakdown, but rank the connected footprint
  // once. Each building contributes its own theoretical road share.
  const groups = new Map<string, Row[]>();
  for (const row of scored) {
    const head = data.buildings[row.id].group;
    if (head === undefined) continue;
    const members = groups.get(head) ?? [];
    members.push(row);
    groups.set(head, members);
  }
  for (const [head, members] of groups) {
    const total = members.reduce((sum, r) => sum + r.total, 0);
    const area = members.reduce((sum, r) => sum + r.area, 0);
    for (const row of members) {
      row.chain = { head, size: members.length, ownTotal: row.total, ownArea: row.area };
      row.total = total;
      row.area = area;
      row.efficiency = total / area;
    }
  }
  const population = scope === "catalog" && data.reference.length
    ? data.reference.map(s => weighted(s, factors, data.metrics) / (metric === "total" ? 1 : effectiveArea(s)))
    : scored.filter(r => !r.chain || r.chain.head === r.id).map(r => r[metric]);
  population.sort((a, b) => a - b);
  for (const row of scored) row.percentile = percentile(population, row[metric]);
  rows.sort((a, b) => Number(!!b.stats) - Number(!!a.stats) || a[metric] - b[metric]);
  // Build once per ranking. Panning, hovering and marking removals can
  // then look up individual colours without searching or reranking rows.
  const byId = new Map(rows.map(row => [row.id, { row, color: heat(row.percentile) }]));
  return { rows, byId, count: scored.length, population: population.length, scale: population };
}

type Ranked = Pick<ReturnType<typeof rank>, "byId" | "scale">;

/** Scores of the chains that planned removals shorten, over the original
 *  ranking. The comparison group stays the original city, so other buildings
 *  keep their colour. `lost` pieces no longer reach their main building.
 *  A chain whose main building is removed keeps its original score. */
export function withRemovals({ byId, scale }: Ranked, metric: Metric, remove: number[], lost: number[] = []) {
  const removed = new Set(remove.map(String)), loose = new Set(lost.map(String));
  const heads = new Set<string>();
  for (const id of [...removed, ...loose]) {
    const head = byId.get(id)?.row.chain?.head;
    if (head !== undefined && !removed.has(head)) heads.add(head);
  }
  if (!heads.size) return byId;
  const next = new Map(byId);
  for (const head of heads) {
    const members = [...byId.values()].map(s => s.row).filter(r => r.chain?.head === head);
    const kept = members.filter(r => !removed.has(r.id) && !loose.has(r.id));
    const total = kept.reduce((sum, r) => sum + r.chain!.ownTotal, 0);
    const area = kept.reduce((sum, r) => sum + r.chain!.ownArea, 0);
    const values = { total, area, efficiency: total / area };
    const rank = percentile(scale, values[metric]);
    for (const row of members) {
      const cut = loose.has(row.id) && !removed.has(row.id);
      const updated: Row = cut
        ? { ...row, stats: undefined, chain: undefined, percentile: null, reason: "chainLoose" }
        : { ...row, ...values, percentile: rank, chain: { ...row.chain!, size: kept.length } };
      next.set(row.id, { row: updated, color: heat(updated.percentile) });
    }
  }
  return next;
}

const stops = [[216, 72, 60], [243, 145, 66], [250, 216, 102], [143, 201, 111], [30, 163, 109]];
export function heat(value: number | null) {
  if (value === null) return "#819099";
  const pos = value / 25, i = Math.min(3, Math.floor(pos));
  const channels = stops[i].map((v, j) => Math.round(v + (stops[i + 1][j] - v) * (pos - i)));
  return "rgb(" + channels.join(",") + ")";
}

export const heatGradient = "linear-gradient(90deg, " + stops.map(rgb => "rgb(" + rgb.join(",") + ")").join(",") + ")";

/** One removal from the original chain, assuming the rest can reconnect. */
export function removalPreview(row: Row) {
  const part = row.chain;
  if (!part || row.id === part.head || row.area <= part.ownArea) return;
  const total = row.total - part.ownTotal;
  const area = row.area - part.ownArea;
  const efficiency = total / area;
  return { total, area, efficiency };
}

/** Putting a removed piece back into its shortened chain. */
export function restorePreview(row: Row) {
  const total = row.total + row.chain!.ownTotal;
  const area = row.area + row.chain!.ownArea;
  return { total, area, efficiency: total / area };
}

export function changeLabel(before: number, after: number, fmt: (n: number) => string, percent = false) {
  // A relative change from zero or a negative score would be misleading.
  const relative = percent && before > 0;
  const delta = relative ? (after - before) / before * 100 : after - before;
  const amount = fmt(Math.abs(delta));
  const sign = amount === fmt(0) || (relative && delta > 0) ? "" : delta > 0 ? "+" : "−";
  return sign + amount + (relative ? "%" : "");
}
