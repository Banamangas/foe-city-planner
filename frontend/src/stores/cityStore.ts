import { create } from "zustand";
import type {
  LoadResponse, BuildingSummary, Improvement, RoadView, BuildingView, Edits, EditReport, PopulationUpdate, GreatEffect, BonusInputs,
} from "../types";
import { improvementToView } from "../api";
import { normalizeEdits, withAdded } from "../edits";

type Optimized = { roads: RoadView[]; buildings: BuildingView[]; k: number; achieved: number };
/** Terminal report from the server's `done` event (webapp/app.py). */
export type JobResult = {
  verdict?: string; best_achieved?: number | null;
  seed_input?: { used: boolean; roads?: number | null } | null;
  legality?: { status: string; violations: unknown[]; military?: string };
  [key: string]: unknown;
};
export type Job = {
  id: string; cityId: string;
  state: "submitting" | "running" | "done" | "error";
  elapsed: number; error?: string | null; result?: JobResult | null; stopped?: boolean;
  /** The run's time box in seconds, for the live chart. */
  timeBoxS?: number;
  /** What the run tried so far (webapp/trace.py). */
  trace?: import("../wizard/types").RunTrace | null;
};
const MAX_UNDO = 100;
type ViewMode = "current" | "optimized";

export type RoomStatus = "unknown" | "empty" | "occupied";

type CityState = {
  roomStatus: Record<string, RoomStatus>;
  city: LoadResponse | null;
  // Keep the upload identity stable for production, castle level and the maps.
  bonusInputs?: BonusInputs;
  // Conditional powers only, shared by list and map inspection.
  powerValues: Map<GreatEffect, number>;
  populationUpdate: PopulationUpdate | null;
  populationPending: boolean;
  summaryById: Map<string, BuildingSummary>;
  optimized: Optimized | null;
  optimizedRaw: Improvement | null;
  job: Job | null;
  viewMode: ViewMode;
  /** Plan E: this city's edit set (saved with the city on the server). */
  edits: Edits;
  /** Server preview of `edits` (null while none / loading). */
  editReport: EditReport | null;
  editError: string;
  setEdits: (edits: Edits) => void;
  /** Earlier edit sets of this city, oldest first. */
  editHistory: Edits[];
  undoEdits: () => void;
  setEditReport: (report: EditReport | null, error?: string) => void;
  setCity: (resp: LoadResponse) => void;
  /** `jobId`: drop the improvement unless it belongs to the current job of the
   *  current city (a stream from a previous city/run must not leak in). */
  /** `newSuffix` is appended to added buildings' names (default " (new)"). */
  applyImprovement: (imp: Improvement, jobId?: string, newSuffix?: string) => void;
  clearOptimized: () => void;
  setJob: (job: Job | null) => void;
  setViewMode: (mode: ViewMode) => void;
  reset: () => void;
};

export const useCityStore = create<CityState>((set, get) => ({
  city: null, roomStatus: {},
  powerValues: new Map(), populationUpdate: null, populationPending: false,
  summaryById: new Map(),
  optimized: null,
  optimizedRaw: null,
  job: null,
  viewMode: "current",
  edits: normalizeEdits(null),
  editReport: null,
  editError: "",
  // A fresh object also invalidates requests for a previous identical upload.
  // A retry sends the same edits again: nothing to undo.
  setEdits: (edits) => set((s) => ({
    edits: normalizeEdits(edits), editReport: null, editError: "",
    editHistory: JSON.stringify(normalizeEdits(edits)) === JSON.stringify(s.edits)
      ? s.editHistory : [...s.editHistory, s.edits].slice(-MAX_UNDO),
  })),
  editHistory: [],
  undoEdits: () => set((s) => (s.editHistory.length === 0 ? s : {
    edits: normalizeEdits(s.editHistory[s.editHistory.length - 1]), editReport: null, editError: "",
    editHistory: s.editHistory.slice(0, -1),
  })),
  setEditReport: (report, error = "") => set({ editReport: report, editError: error }),
  setCity: (resp) =>
    set({
      bonusInputs: resp.bonus_revision ? { revision: resp.bonus_revision, values: {} } : undefined,
      city: resp, roomStatus: {}, powerValues: new Map(), populationUpdate: null, populationPending: false,
      edits: normalizeEdits(resp.edits),
      editHistory: [],
      editReport: null,
      editError: "",
      summaryById: new Map(resp.buildings.map((b) => [String(b.entity_id), b])),
      optimized: null,
      optimizedRaw: null,
      job: null,
      viewMode: "current",
    }),
  applyImprovement: (imp, jobId, newSuffix) => {
    const city = get().city;
    if (!city) return;
    if (jobId !== undefined) {
      const job = get().job;
      if (!job || job.id !== jobId || job.cityId !== city.city_id) return;
    }
    const mv = city.map_view;
    const { optimized_roads, buildings } = improvementToView(
      imp, withAdded(get().summaryById, imp.added, newSuffix), mv.origin, mv.cell, mv.palette,
    );
    set({
      optimized: { roads: optimized_roads, buildings, k: imp.k, achieved: imp.achieved },
      optimizedRaw: imp,
      viewMode: "optimized",
    });
  },
  clearOptimized: () => set({ optimized: null, optimizedRaw: null, viewMode: "current" }),
  setJob: (job) => set({ job }),
  setViewMode: (mode) => set({ viewMode: mode }),
  reset: () =>
    set({
      city: null, roomStatus: {}, bonusInputs: undefined, powerValues: new Map(), populationUpdate: null, populationPending: false,
      summaryById: new Map(), optimized: null, optimizedRaw: null,
      job: null, viewMode: "current", edits: normalizeEdits(null), editReport: null,
      editError: "", editHistory: [],
    }),
}));

export function useBonusInputs(city: LoadResponse | null) {
  return useCityStore(s => s.city === city ? s.bonusInputs : undefined);
}
