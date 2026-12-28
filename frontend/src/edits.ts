/** Plan E: pure helpers for the per-city edit set (remove / add buildings).
 *  The chain logic (reattach, store, end-of-chain slots) lives on the server
 *  (foeopt/editing.py); the UI only builds the edit set and shows the report. */
import { categoryOf } from "./overview";
import type {
  AddSpec, AddedBuilding, BuildingSummary, BuildingView, CatalogEntry, EditReport, Edits,
} from "./types";

export const emptyEdits = (): Edits => ({ remove: [], add: [], relink: {} });

export function normalizeEdits(e: Edits | null | undefined): Edits {
  return {
    remove: [...(e?.remove ?? [])],
    // Older drafts can hold quantities as text. Anything else is left for the server to refuse.
    add: (e?.add ?? []).map((a) => {
      const n = typeof a.count === "string" ? parseCount(a.count, Infinity) : null;
      return n === null ? a : { ...a, count: n };
    }),
    relink: { ...(e?.relink ?? {}) },
  };
}

/** The limit of servers that do not send `max_add_count`. */
export const OLD_MAX_COPIES = 50;

/** A whole quantity from 1 to `max`, or null. Never rounds or clamps. */
export function parseCount(text: string, max: number): number | null {
  const s = text.trim();
  const n = /^[0-9]+$/.test(s) ? Number(s) : 0;
  return n >= 1 && n <= max ? n : null;
}

export const isEmptyEdits = (e: Edits): boolean => e.remove.length === 0 && e.add.length === 0 && !Object.keys(e.relink ?? {}).length;

export const isGreatBuilding = (b: Pick<BuildingSummary, "type" | "cityentity_id">) =>
  categoryOf(b.cityentity_id, b.type) === "great";

/** Toggle one building's removal; let older drafts undo a Great Building removal. */
export function toggleRemove(edits: Edits, id: number, buildings: BuildingSummary[]): Edits {
  const b = buildings.find(b => Number(b.entity_id) === id);
  const on = edits.remove.includes(id);
  if (b && (b.is_townhall || (!on && isGreatBuilding(b)))) return edits;
  return updateRemovals(edits, [id], !on);
}

export function setRemoved(
  edits: Edits, ids: number[], on: boolean, buildings: BuildingSummary[],
): Edits {
  const locked = new Set(buildings.filter(b => b.is_townhall || (on && isGreatBuilding(b)))
    .map(b => Number(b.entity_id)));
  const want = ids.filter(id => !locked.has(id));
  return updateRemovals(edits, want, on);
}

function updateRemovals(edits: Edits, want: number[], on: boolean): Edits {
  const cur = new Set(edits.remove);
  for (const id of want) (on ? cur.add(id) : cur.delete(id));
  const relink = { ...(edits.relink ?? {}) };
  for (const k of Object.keys(relink)) if (!cur.has(Number(k))) delete relink[k];
  return { ...edits, remove: [...cur].sort((a, b) => a - b), relink };
}

/** Every building of the same type as `b` (same catalog id, else same name and size). */
export function sameTypeIds(buildings: BuildingSummary[], b: BuildingSummary): number[] {
  return buildings
    .filter((o) => !o.is_townhall && !isGreatBuilding(o) && (b.cityentity_id
      ? o.cityentity_id === b.cityentity_id
      : o.name === b.name && o.width === b.width && o.length === b.length))
    .map((o) => Number(o.entity_id));
}

/** Main buildings of a chain still on the map (candidates for `link_to`). */
export function chainMains(
  buildings: BuildingSummary[], chainId: string, edits: Edits,
): BuildingSummary[] {
  return buildings.filter((b) => b.chain_id === chainId && b.is_chain_head
    && !edits.remove.includes(Number(b.entity_id)));
}

export const isPatch = (e: CatalogEntry): boolean => !!e.chain_id && !e.is_chain_head;

export function catalogAdd(entry: CatalogEntry, count: number, linkTo?: number): AddSpec {
  const spec: AddSpec = {
    cityentity_id: entry.id, count,
    label: entry.name, size: `${entry.length}x${entry.width}`,
  };
  if (linkTo !== undefined) spec.link_to = linkTo;
  return spec;
}

export function customAdd(
  width: number, length: number, needsRoad: boolean, name: string, count: number,
): AddSpec {
  return {
    width, length, needs_road: needsRoad, name: name.trim() || undefined, count,
    label: name.trim() || `Custom ${width}x${length}`, size: `${width}x${length}`,
  };
}

/** What the server counts together towards the limit (_check_batch in editing.py). */
const limitKey = (a: AddSpec): string => JSON.stringify(a.cityentity_id
  ? [a.cityentity_id, a.link_to ?? null]
  : [a.width, a.length, !!a.needs_road, a.needs_road ? a.road_level ?? 1 : 1]);

/** How many more copies of `spec` fit under `max`, over every row that shares its limit. */
export const copiesLeft = (edits: Edits, spec: AddSpec, max: number): number =>
  Math.max(0, max - edits.add.reduce((n, a) => n + (limitKey(a) === limitKey(spec) ? a.count : 0), 0));

/** Adds `spec.count` copies, to the row already planned for the same building when there is one. */
export function addCopies(edits: Edits, spec: AddSpec): Edits {
  const i = edits.add.findIndex((a) => limitKey(a) === limitKey(spec) && a.name === spec.name);
  return i < 0 ? { ...edits, add: [...edits.add, spec] } : setCopies(edits, i, edits.add[i].count + spec.count);
}

/** Row `i` with `count` copies. Taking the last planned copy away drops the row. */
export function setCopies(edits: Edits, i: number, count: number): Edits {
  if (count < 1) return dropAddAt(edits, i);
  return { ...edits, add: edits.add.map((a, j) => (j === i ? { ...a, count } : a)) };
}

export const dropAddAt = (edits: Edits, i: number): Edits =>
  ({ ...edits, add: edits.add.filter((_, j) => j !== i) });

export function setRelink(edits: Edits, mainId: number, target: number | null): Edits {
  const relink = { ...(edits.relink ?? {}) };
  if (target === null) delete relink[String(mainId)];
  else relink[String(mainId)] = target;
  return { ...edits, relink };
}

/** The edit set as the API takes it (UI labels stripped). */
export function forServer(edits: Edits): Edits {
  const add = edits.add.map(({ label: _l, size: _s, ...rest }) => rest);
  const out: Edits = { remove: [...edits.remove], add };
  if (edits.relink && Object.keys(edits.relink).length) out.relink = { ...edits.relink };
  return out;
}

/** Human notices for the chain consequences in a report. */
export function chainNotices(
  report: EditReport, nameOf: (id: number) => string,
): { kind: "reattach" | "store" | "warn"; text: string; ids?: number[]; main?: number;
     candidates?: { entity_id: number; name: string }[] }[] {
  const out: ReturnType<typeof chainNotices> = [];
  for (const r of report.reattached) {
    const pieces = r.moved.map(nameOf).join(", ");
    if (!r.ok) continue;   // the failure is in report.warnings
    out.push({
      kind: "reattach", ids: r.moved,
      text: r.relinked
        ? `${pieces} will be attached to ${r.to_name ?? r.to}`
        : `${nameOf(r.removed)} removed: ${pieces} will be reattached to ${r.to_name ?? r.to}`,
    });
  }
  for (const c of report.cascades) {
    out.push({
      kind: "store", ids: c.stored, main: c.main, candidates: c.relink_candidates,
      text: `Removing ${c.main_name} sends its ${c.stored.length} patch(es) to store`,
    });
  }
  for (const w of report.warnings) out.push({ kind: "warn", text: w });
  return out;
}

/** summaryById extended with the buildings a run added (named from the catalog). */
export function withAdded(
  summaryById: Map<string, BuildingSummary>, added: AddedBuilding[] | undefined,
  newSuffix = " (new)",
): Map<string, BuildingSummary> {
  if (!added || added.length === 0) return summaryById;
  const m = new Map(summaryById);
  for (const a of added) {
    m.set(String(a.entity_id), {
      entity_id: a.entity_id, name: `${a.name}${newSuffix}`, width: a.width, length: a.length,
      needs_road: a.needs_road, is_townhall: false, cityentity_id: a.cityentity_id,
      chain_id: a.chain_id,
    });
  }
  return m;
}

/** The report, only if it was made for exactly this removal set. */
export function freshReport(edits: Edits, report: EditReport | null): EditReport | null {
  const removed = new Set(edits.remove);
  return report !== null && report.removed.length === removed.size
    && report.removed.every((id) => removed.has(id)) ? report : null;
}

/** The current map under an edit set. Nothing moves: removed buildings and the
 *  patches a removed main sends to store stay in place, `off` (drawn hatched).
 *  The server closes the gap in a chain when it optimizes (see chainRepairs). */
export function editedView(
  buildings: BuildingView[], edits: Edits, report: EditReport | null,
): (BuildingView & { off?: boolean })[] {
  const off = new Set(edits.remove);
  for (const c of freshReport(edits, report)?.cascades ?? []) for (const id of c.stored) off.add(id);
  return buildings.map((b) => (off.has(Number(b.id)) ? { ...b, off: true } : b));
}

/** The chains a removal cut in two, by main building, and whether the run can
 *  close the gap. `lost`: pieces that stay cut off from their main building. */
export function chainRepairs(
  edits: Edits, report: EditReport | null,
): { repairs: { main: number; name: string; ok: boolean }[]; lost: number[] } {
  const fresh = freshReport(edits, report);
  const repairs = new Map<number, { main: number; name: string; ok: boolean }>();
  const lost = new Set<number>();
  if (!fresh) return { repairs: [], lost: [] };
  const removed = new Set(edits.remove);
  const attached = new Set((fresh.relinked ?? []).map((r) => r.entity_id));
  for (const r of fresh.reattached) {
    const left = r.moved.filter((id) => !removed.has(id));
    if (r.relinked || r.to === null || left.length === 0) continue;
    const cut = r.ok ? [] : left.filter((id) => !attached.has(id));
    for (const id of cut) lost.add(id);
    const ok = cut.length === 0 && !fresh.not_composable.some((c) => c.members.includes(r.to!))
      && repairs.get(r.to)?.ok !== false;
    repairs.set(r.to, { main: r.to, name: r.to_name ?? String(r.to), ok });
  }
  return { repairs: [...repairs.values()], lost: [...lost] };
}
