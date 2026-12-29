// What the search tried, in the player's words: built from the run trace (webapp/trace.py).
import { PHASE_STEPS } from "./run";
import type { RunReport, RunTrace } from "./types";

export type LevelCounts = { tried: number; fit: number; refused: number; undecided: number };

/** How many road counts were tested, and how they ended. */
export function levelCounts(trace: RunTrace | null | undefined): LevelCounts {
  const out = { tried: 0, fit: 0, refused: 0, undecided: 0 };
  for (const v of Object.values(trace?.levels ?? {})) {
    out.tried += 1;
    if (v === "FEASIBLE") out.fit += 1;
    else if (v === "INFEASIBLE") out.refused += 1;
    else out.undecided += 1;
  }
  return out;
}

/** Lowest road count that fitted, or null. */
export function lowestFit(trace: RunTrace | null | undefined): number | null {
  const ks = Object.entries(trace?.levels ?? {}).filter(([, v]) => v === "FEASIBLE").map(([k]) => Number(k));
  return ks.length ? Math.min(...ks) : null;
}

/** Seconds since the last improvement, or null before the first one. */
export function sinceImprovement(trace: RunTrace | null | undefined, elapsed: number): number | null {
  const h = trace?.history ?? [];
  return h.length ? Math.max(0, elapsed - h[h.length - 1][0]) : null;
}

export function clock(s: number): string {
  const n = Math.max(0, Math.round(s));
  return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`;
}

/** Road-network candidates probed over the run, from the result's level_coverage. */
export function probedCount(result: Record<string, unknown> | null | undefined): number | null {
  const cov = result?.level_coverage;
  if (!cov || typeof cov !== "object") return null;
  let n = 0;
  for (const v of Object.values(cov as Record<string, { probed?: number }>)) n += v?.probed ?? 0;
  return n;
}

/** The checklist step (PHASE_STEPS index) of a server phase; -1 if none. */
export function stepOf(phase: string | null): number {
  return PHASE_STEPS.findIndex((s) => s.phases.includes(phase));
}

export type SummaryLine = { key: string; vars: Record<string, string | number> };

/** One line per checklist step the run went through, in order, plus how the run ended. */
export function summaryLines(r: RunReport): SummaryLine[] {
  const { trace } = r;
  // Collapse server phases into checklist steps, in the order they started.
  const spans: { step: number; start: number }[] = [];
  for (const [t, name] of trace.phases) {
    const step = stepOf(name);
    if (step < 0 || spans.some((s) => s.step === step)) continue;
    spans.push({ step, start: t });
  }
  spans.sort((a, b) => a.start - b.start);
  const bestAt = (t: number): number | null => {
    let best: number | null = null;
    for (const [ht, roads] of trace.history) if (ht <= t) best = roads;
    return best;
  };
  const lines: SummaryLine[] = [];
  spans.forEach((s, i) => {
    const end = i + 1 < spans.length ? spans[i + 1].start : r.elapsed;
    const before = i === 0 ? r.startRoads : bestAt(s.start);
    const after = bestAt(end);
    const label = PHASE_STEPS[s.step].key;
    const time = clock(Math.max(0, end - s.start));
    if (label === "phase.packing") {
      const p = r.packing;
      const size = (v: [number, number]) => `${v[0]} × ${v[1]}`;
      lines.push(p && p.layouts > 0
        ? { key: "trace.packed", vars: { phase: label, time, from: size(p.before), to: size(p.after) } }
        : { key: "trace.notPacked", vars: { phase: label, time } });
      return;
    }
    if (PHASE_STEPS[s.step].key === "phase.sketching") {
      const c = levelCounts(trace);
      if (c.tried) {
        lines.push({ key: "trace.walk", vars: {
          phase: label, time, tried: c.tried, fit: c.fit, refused: c.refused, undecided: c.undecided,
          probed: r.probed ?? "–",
        } });
      }
    }
    if (after !== null && before !== null && after < before) {
      lines.push({ key: "trace.gain", vars: { phase: label, time, from: before, to: after } });
    } else if (after !== null && before === null) {
      lines.push({ key: "trace.first", vars: { phase: label, time, to: after } });
    } else {
      lines.push({ key: "trace.noGain", vars: { phase: label, time } });
    }
  });
  const best = trace.history.length ? trace.history[trace.history.length - 1][1] : null;
  if (best === null) lines.push({ key: "trace.endNone", vars: {} });
  else if (r.startRoads !== null && best >= r.startRoads) lines.push({ key: "trace.endNoBetter", vars: { n: r.startRoads } });
  lines.push({ key: r.stopped ? "trace.endStopped" : "trace.endTime", vars: { time: clock(r.elapsed) } });
  return lines;
}
