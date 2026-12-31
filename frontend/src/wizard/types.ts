import type { AddedBuilding, StoredBuilding } from "../types";

export type CityStats = {
  area: number;
  roads: number;
  road_efficiency_pct: number | null;
  buildings_pct: number;
  roads_pct: number;
  free_pct: number;
  free_cells: number;
  /** Biggest free rectangle [width, length]; absent from layouts saved before v1.2.0. */
  free_rect?: [number, number];
  /** Origin of that rectangle. Zero means connected, null means blocked. */
  free_access?: { x: number; y: number; extra_roads: number | null };
  /** Free squares with no free square above or below. */
  wasted_cells?: number;
  free_area?: number;
  with_roads: number;
  without_roads: number;
  unconnected: number[];
};

export type LoadChecks = { unconnected: number[]; loose_chain_pieces: number[] };

export type MachineInfo = {
  workers: number;
  probe_workers: number;
  threads: number;
  logical_cpus: number | null;
  reduced: boolean;
  warn: boolean;
  all_cores_threads?: number;
};

export type LayoutEntry = {
  id: number;
  k: number | null;
  achieved: number;
  stats: CityStats;
  legality: { status: string };
  roads: [number, number, number][];
  buildings: Record<string, [number, number, number, number]>;
  to_store?: StoredBuilding[];
  added?: AddedBuilding[];
  /** Buildings placed somewhere else than in the player's city (new ones included). */
  moved?: number;
  /** Made by the last step: same roads as the best layout, free squares grouped. */
  packed?: boolean;
};

/** What a run tried (webapp/trace.py), sent with every heartbeat and with the end of the run. */
export type RunTrace = {
  /** [seconds since start, server phase] */
  phases: [number, string][];
  /** [seconds since start, best roads, server phase]: one entry per improvement. */
  history: [number, number, string | null][];
  /** Road count -> FEASIBLE | INFEASIBLE | INCONCLUSIVE | UNDERSAMPLED. */
  levels: Record<string, string>;
  last_level: number | null;
  /** Absent in older saved runs. A null packing count means packing hasn't started. */
  road_layouts?: number;
  packing_layouts?: number | null;
};

/** The end-of-run account kept for the Choose step (and the saved session). */
export type RunReport = {
  trace: RunTrace;
  elapsed: number;
  stopped: boolean;
  /** Road-network candidates the walk actually tested (sum of level_coverage.probed). */
  probed: number | null;
  /** Roads of the city the run started from. */
  startRoads: number | null;
  /** The free-space step: biggest free rectangle before and after. Absent when it did not run. */
  packing?: { before: [number, number]; after: [number, number]; layouts: number } | null;
};

export type RunState = {
  jobId: string;
  /** runKey() of the inputs the run started with. */
  key: string;
  state: "running" | "done" | "error";
  stopped: boolean;
  elapsed: number;
  timeBoxS: number;
  phase: string | null;
  maxPhaseIdx: number;
  layoutsFound: number;
  error: string | null;
  trace?: RunTrace | null;
  /** Whether this run ends with the free-space step. */
  packs?: boolean;
};

/** A repack's attempt while it runs: the best layout seen and its matching stats. */
export type RepackAttempt = {
  attempt: number;
  step: number;
  free_rect: [number, number];
  wasted_cells: number;
  free_area?: number;
  stats?: CityStats;
  roads: [number, number, number][];
  buildings: Record<string, [number, number, number, number]>;
};
