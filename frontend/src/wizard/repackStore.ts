// Repacking one layout of the Choose step: the job, its live attempts and how it ended.
// Kept outside the component, so it goes on while the player looks at another step.
import { create } from "zustand";
import { apiRepack, apiStop, openStream } from "../api";
import { forServer } from "../edits";
import { useCityStore } from "../stores/cityStore";
import { compareSpace } from "./cards";
import { setRunningFlag } from "./desktop";
import { translate } from "./i18n";
import type { LayoutEntry, RepackAttempt } from "./types";
import { useWizardStore } from "./wizardStore";

/** The attempt drawn on the map: the best one, a given one, or none (the selected card). */
export type Watch = "best" | number | null;

export type RepackOutcome =
  | { kind: "better"; before: [number, number]; after: [number, number]; wasted: [number, number] }
  | { kind: "none" | "busy" | "failed" };

type RepackState = {
  jobId: string | null;
  starting: boolean;
  stopping: boolean;
  source: LayoutEntry | null;
  seconds: number;
  elapsed: number;
  tried: number | null;
  attempts: RepackAttempt[];
  watch: Watch;
  outcome: RepackOutcome | null;
  start: (source: LayoutEntry, seconds: number) => Promise<void>;
  stop: () => void;
  setWatch: (w: Watch) => void;
};

const IDLE = {
  jobId: null, starting: false, stopping: false, source: null, elapsed: 0,
  tried: null, attempts: [] as RepackAttempt[], watch: "best" as Watch,
};
/** Another seed each time, so repacking again tries something else. */
let seed = 0;

export function leading(attempts: RepackAttempt[]): RepackAttempt | null {
  return attempts.reduce<RepackAttempt | null>(
    (best, a) => (!best || compareSpace(a, best) < 0 ? a : best), null);
}

// The server serializes roads in coordinate order. Older saves can have a
// different order, so compare placements independently of that order.
function placement(l: LayoutEntry) {
  return JSON.stringify([[...l.roads].sort(), Object.entries(l.buildings).sort()]);
}

export const useRepackStore = create<RepackState>((set, get) => {
  let stream: EventSource | undefined;
  let timeout: ReturnType<typeof setTimeout>;
  const end = (outcome: RepackOutcome | null) => {
    clearTimeout(timeout);
    stream?.close?.();
    stream = undefined;
    setRunningFlag(false, "", "", "", "", "repack");
    set({ ...IDLE, outcome, tried: outcome ? get().tried : null });
  };

  const finish = (source: LayoutEntry, data: any) => {
    const w = useWizardStore.getState();
    if (data.trace?.packing_layouts != null) set({ tried: data.trace.packing_layouts });
    if (data.state !== "done") return end({ kind: "failed" });
    // Every job numbers its layouts from 0.
    const next = Math.max(...w.layouts.map((l) => l.id)) + 1;
    const found: LayoutEntry[] = data.result?.layouts ?? [];
    if (!found.length) return end({ kind: "none" });
    const known = new Map(w.layouts.map((l) => [placement(l), l.id]));
    const entries = found.map((l, i) => {
      const key = placement(l);
      const id = known.get(key) ?? next + i;
      known.set(key, id);
      return { ...l, id };
    });
    const best = entries[0];
    w.addLayouts(entries, best.id);
    // Do not change the choice under a player who moved on.
    if (w.step === 4 && w.selectedId === source.id) w.select(best.id);
    const before = data.result.before;
    end({
      kind: "better", before: before.free_rect, after: best.stats.free_rect ?? [0, 0],
      wasted: [before.wasted_cells, best.stats.wasted_cells ?? 0],
    });
  };

  // A replaced city or run can reuse both the old key and the layout ids.
  const discard = () => {
    const { jobId, source, outcome } = get();
    if (jobId) void apiStop(jobId).catch(() => undefined);
    if (source || outcome) end(null);
  };
  useWizardStore.subscribe((w, prev) => {
    if (w.run !== prev.run || (!w.layouts.length && prev.layouts.length)) discard();
  });
  useCityStore.subscribe((s, prev) => {
    if (s.city !== prev.city) discard();
  });

  return {
    ...IDLE,
    seconds: 0,
    outcome: null,
    start: async (source, seconds) => {
      if (get().starting || get().jobId) return;
      const { city, edits } = useCityStore.getState();
      const wizard = useWizardStore.getState();
      if (!city) return;
      const original = wizard.layouts.find((l) => l.id === source.id);
      if (!original) return;
      const current = () => {
        const w = useWizardStore.getState();
        return useCityStore.getState().city === city && w.run === wizard.run && w.layouts.includes(original);
      };
      set({ ...IDLE, starting: true, source, seconds, outcome: null });
      seed = (seed + 7919) % 2 ** 20;
      const r = await apiRepack({
        city_id: city.city_id, edits: forServer(edits), keep_unconnected: wizard.keepUnconnected ?? [],
        layout: { roads: source.roads, buildings: source.buildings, k: source.k },
        military: (source.legality as { military?: string }).military ?? "connect",
        seconds, seed,
      });
      if (get().source !== source || !current()) {
        if (r.ok) void apiStop(r.job_id).catch(() => undefined);
        if (get().source === source) end(null);
        return;
      }
      if (!r.ok) return end({ kind: r.status === 409 ? "busy" : "failed" });
      set({ jobId: r.job_id, starting: false });
      const say = (k: string) => translate(wizard.lang, k);
      setRunningFlag(true, say("close.title"), say("close.message"), say("close.quit"), say("close.cancel"), "repack");
      const active = () => get().jobId === r.job_id && get().source === source;
      const received = () => {
        if (!active()) return false;
        if (!current()) {
          void apiStop(r.job_id).catch(() => undefined);
          end(null);
          return false;
        }
        clearTimeout(timeout);
        timeout = setTimeout(() => {
          if (active()) end({ kind: "failed" });
        }, 20_000);
        return true;
      };
      received();
      stream = openStream(r.job_id, {
        onAttempt: (a) => received() && set((s) => ({
          attempts: [...s.attempts.filter((o) => o.attempt !== a.attempt), a]
            .sort((x, y) => x.attempt - y.attempt),
        })),
        onHeartbeat: (d) => received() && set({ elapsed: d.elapsed ?? 0, tried: d.trace?.packing_layouts ?? get().tried }),
        onError: (es) => { if (active() && es.readyState === 2) end({ kind: "failed" }); },
        onDone: (d) => { if (received()) finish(source, d); },
      });
    },
    stop: () => {
      const id = get().jobId;
      if (!id) return;
      set({ stopping: true });
      void apiStop(id).catch(() => {
        if (get().jobId === id) set({ stopping: false });
      });
    },
    setWatch: (watch) => set({ watch }),
  };
});
