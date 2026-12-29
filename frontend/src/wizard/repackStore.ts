// Repacking one layout of the Choose step: the job, its live attempts and how it ended.
// Kept outside the component, so it goes on while the player looks at another step.
import { create } from "zustand";
import { apiRepack, apiStop, openStream } from "../api";
import { forServer } from "../edits";
import { useCityStore } from "../stores/cityStore";
import { spaceRank } from "./cards";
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
  attempts: RepackAttempt[];
  watch: Watch;
  outcome: RepackOutcome | null;
  start: (source: LayoutEntry, seconds: number) => Promise<void>;
  stop: () => void;
  setWatch: (w: Watch) => void;
};

const IDLE = {
  jobId: null, starting: false, stopping: false, source: null, elapsed: 0,
  attempts: [] as RepackAttempt[], watch: "best" as Watch,
};
/** Another seed each time, so repacking again tries something else. */
let seed = 0;

export function leading(attempts: RepackAttempt[]): RepackAttempt | null {
  return attempts.reduce<RepackAttempt | null>(
    (best, a) => (!best || spaceRank(a) > spaceRank(best) ? a : best), null);
}

export const useRepackStore = create<RepackState>((set, get) => {
  const end = (outcome: RepackOutcome | null) => {
    setRunningFlag(false, "", "");
    set({ ...IDLE, outcome });
  };

  const finish = (source: LayoutEntry, key: string | undefined, data: any) => {
    const w = useWizardStore.getState();
    // The city, the edits or the search changed meanwhile: the result belongs to nothing shown.
    if (w.run?.key !== key || !w.layouts.some((l) => l.id === source.id)) return end(null);
    if (data.state !== "done") return end({ kind: "failed" });
    // Every job numbers its layouts from 0.
    const next = Math.max(...w.layouts.map((l) => l.id)) + 1;
    const found: LayoutEntry[] = (data.result?.layouts ?? []).map(
      (l: LayoutEntry, i: number) => ({ ...l, id: next + i }));
    if (!found.length) return end({ kind: "none" });
    const best = found[0];
    w.addLayouts(found);
    // Do not change the choice under a player who moved on.
    if (w.step === 4 && w.selectedId === source.id) w.select(best.id);
    const before = data.result.before;
    end({
      kind: "better", before: before.free_rect, after: best.stats.free_rect ?? [0, 0],
      wasted: [before.wasted_cells, best.stats.wasted_cells ?? 0],
    });
  };

  return {
    ...IDLE,
    seconds: 0,
    outcome: null,
    start: async (source, seconds) => {
      if (get().starting || get().jobId) return;
      const { city, edits } = useCityStore.getState();
      const wizard = useWizardStore.getState();
      if (!city) return;
      const key = wizard.run?.key;
      set({ ...IDLE, starting: true, source, seconds, outcome: null });
      seed = (seed + 7919) % 2 ** 20;
      const r = await apiRepack({
        city_id: city.city_id, edits: forServer(edits), keep_unconnected: wizard.keepUnconnected ?? [],
        layout: { roads: source.roads, buildings: source.buildings, k: source.k },
        military: (source.legality as { military?: string }).military ?? "connect",
        seconds, seed,
      });
      if (!r.ok) return end({ kind: r.status === 409 ? "busy" : "failed" });
      set({ jobId: r.job_id, starting: false });
      const say = (k: string) => translate(wizard.lang, k);
      setRunningFlag(true, say("close.title"), say("close.message"), say("close.quit"), say("close.cancel"));
      openStream(r.job_id, {
        onAttempt: (a) => set((s) => ({
          attempts: [...s.attempts.filter((o) => o.attempt !== a.attempt), a]
            .sort((x, y) => x.attempt - y.attempt),
        })),
        onHeartbeat: (d) => set({ elapsed: d.elapsed ?? 0 }),
        onError: (es) => { if (es.readyState === 2) end({ kind: "failed" }); },
        onDone: (d) => finish(source, key, d),
      });
    },
    stop: () => {
      const id = get().jobId;
      if (!id) return;
      set({ stopping: true });
      void apiStop(id).catch(() => undefined);
    },
    setWatch: (watch) => set({ watch }),
  };
});
