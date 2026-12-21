import { useT } from "../wizard/wizardStore";
import type { Metric, Scope } from "./score";
import type { AnalysisState, Scores } from "./useAnalysis";

export function ScoreControls({ scores, onPreset, onMetric }: {
  scores: Scores; onPreset?: () => void; onMetric?: () => void;
}) {
  const t = useT();
  const { preset, custom, data, scope, metric, change } = scores;
  return (
    <>
      <label className="score-control">{t("ea.playstyle")}
        <select value={preset} onChange={e => {
          change({ preset: e.target.value }); onPreset?.();
        }}>
          {Object.keys(data.presets).map(p => <option key={p} value={p}>
            {t("ea.preset." + p)}{custom[p] ? " *" : ""}
          </option>)}
        </select>
      </label>
      <label className="score-control">{t("ea.compare")}
        <select value={scope} onChange={e => change({ scope: e.target.value as Scope })}>
          <option value="city">{t("ea.city")}</option>
          <option value="catalog" disabled={!data.reference.length}>{t("ea.catalog")}</option>
        </select>
      </label>
      <label className="score-control">{t("ea.measure")}
        <select value={metric} onChange={e => { change({ metric: e.target.value as Metric }); onMetric?.(); }}>
          <option value="efficiency">{t("ea.efficiency")}</option>
          <option value="total">{t("ea.total")}</option>
        </select>
      </label>
    </>
  );
}

export function ScoreStatus({ analysis }: { analysis: AnalysisState }) {
  const t = useT();
  return <div role="status" className="score-status">
    <span>{t(analysis.error || "ea.loading")}</span>{" "}
    {analysis.error && <button type="button" onClick={analysis.retry}>{t("ea.retry")}</button>}
  </div>;
}
