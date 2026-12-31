import { useEffect, useMemo, useState } from "react";
import { useBonusInputs } from "../stores/cityStore";
import type { BonusInputs, LoadResponse } from "../types";
import { useWizardStore } from "../wizard/wizardStore";
import { rank, type Metric, type Scope, type Snapshot, type Weights } from "./score";

const storageKey = "foeopt.efficiency.v1";
const initialPreset = "well_rounded_farmer";

function preferences(data: Snapshot) {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) ?? "null");
    if (saved && Object.hasOwn(data.presets, saved.preset) && saved.custom &&
        Object.keys(saved.custom).every(p => Object.hasOwn(data.presets, p)
          && Object.entries(saved.custom[p]).every(([k, v]) =>
            data.metrics.includes(k) && typeof v === "number" && v >= 0 && v <= 10000))) {
      return { preset: String(saved.preset), custom: saved.custom as Record<string, Weights> };
    }
  } catch { /* Local storage may be disabled. */ }
  return { preset: initialPreset, custom: {} as Record<string, Weights> };
}

type Selection = {
  preset: string;
  custom: Record<string, Weights>;
  scope: Scope;
  metric: Metric;
};

type Session = Selection & { city: LoadResponse; inputs?: BonusInputs; data: Snapshot };

/** One on-demand local snapshot for the editable map and its analysis dialog.
 * Use upload identity as well as city_id. Re-imports can have different eras
 * even if all the building positions (and hence the city_id) stay the same. */
export function useAnalysis(city: LoadResponse | null) {
  const inputs = useBonusInputs(city);
  const [attempt, setAttempt] = useState(0);
  const [session, setSession] = useState<Session>();
  const [failure, setFailure] = useState<{ city: LoadResponse; key: string }>();
  const lang = useWizardStore(s => s.lang);
  const fmt = useMemo(() => new Intl.NumberFormat(lang, { maximumFractionDigits: 3 }).format, [lang]);

  useEffect(() => {
    setSession(prev => prev?.city === city ? prev : undefined);
    setFailure(undefined);
    if (!city || !attempt) return;
    const controller = new AbortController();
    fetch("/api/cities/" + encodeURIComponent(city.city_id) + "/efficiency", {
      signal: controller.signal,
      ...(inputs && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(inputs) }),
    })
      .then(async response => {
        if (!response.ok) throw new Error(response.status === 503 ? "ea.unavailable" : "ea.failed");
        const data: Snapshot = await response.json();
        if (!controller.signal.aborted) setSession(prev => prev?.city === city
          ? { ...prev, inputs, data }
          : { city, inputs, data, ...preferences(data), scope: data.reference.length ? "catalog" : "city", metric: "efficiency" });
      }).catch(e => {
        if (!controller.signal.aborted) setFailure({ city, key: e.message === "ea.unavailable" ? e.message : "ea.failed" });
      });
    return () => controller.abort();
  }, [city, inputs, attempt]);

  const result = useMemo(() => {
    if (!session || session.city !== city || session.inputs !== inputs) return;
    const { data, preset, custom, scope, metric } = session;
    const weights = custom[preset] ?? data.presets[preset].weights;
    // Keep percentiles stable while selecting removals. Only the original
    // building instances enter either view, even after a chain moves.
    const ranked = rank(city.map_view.buildings, data, preset, weights, metric, scope);
    function change(next: Partial<Selection>) {
      setSession(prev => prev && { ...prev, ...next });
    }
    return { ...session, weights, ...ranked, change };
  }, [city, inputs, session]);

  const preset = result?.preset, custom = result?.custom;
  useEffect(() => {
    if (!preset) return;
    try { localStorage.setItem(storageKey, JSON.stringify({ preset, custom })); }
    catch { /* Keep the active weights in memory in private browsing. */ }
  }, [preset, custom]);

  return {
    city, result, fmt, error: failure?.city === city ? failure?.key : undefined,
    load: () => setAttempt(n => n || 1), retry: () => setAttempt(n => n + 1),
  };
}

export type AnalysisState = ReturnType<typeof useAnalysis>;
export type Scores = NonNullable<AnalysisState["result"]>;
