import { useRef, useState } from "react";
import type { BuildingView, ProductionOverview } from "../types";
import { BuildingInspector } from "../components/BuildingDetails";
import { useProduction } from "../useProduction";
import { useModalDialog } from "../components/useModalDialog";
import { createPortal } from "react-dom";
import { useT } from "../wizard/wizardStore";
import type { AnalysisState, Scores } from "./useAnalysis";
import { ScoreControls, ScoreStatus } from "./ScoreControls";
import { HeatMap } from "./HeatMap";
import { PresetSummary } from "./PresetSummary";
import { StatLabel } from "../components/StatIcon";
import { BOOST_OUTPUTS, changeLabel, heat, heatGradient, removalPreview, type Row, type Weights } from "./score";
import "./analysis.css";

function Details({ row, head, fmt }: { row: Row; head?: string; fmt: (n: number) => string }) {
  const t = useT();
  const stats = row.stats;
  const preview = removalPreview(row);
  return <section className="ea-detail" aria-live="polite">
    <div className="ea-line">
      <span className="ea-dot" style={{ backgroundColor: heat(row.percentile) }} />
      <strong>{row.building.name}</strong>
      {row.percentile !== null && <span className="ea-badge">{t("ea.rank", { n: Math.round(row.percentile) })}</span>}
    </div>
    <div className="ea-meta">{row.era ? t("ea.era." + row.era) : t("ea.missingEra")} · {row.building.size}
      {stats?.[3] && <b> · {t("ea.limited")}</b>}</div>
    {stats ? <>
      {row.chain && <div className="ea-chain">
        <b>{t("ea.chain", { n: row.chain.size })} · {t("ea.chainHead", { name: head ?? "—" })}</b>
        <span>{t("ea.ownPoints", { points: fmt(row.chain.ownTotal), area: fmt(row.chain.ownArea) })}</span>
        {!preview && <span>{t("ea.headImpact")}</span>}
      </div>}
      {preview ? <table className="ea-preview">
        <caption>{t("ea.preview")}</caption>
        <thead><tr><th scope="col">{t("ea.metric")}</th>
          <th scope="col">{t("ea.before")}</th><th scope="col">{t("ea.after")}</th>
          <th scope="col">{t("ea.change")}</th></tr></thead>
        <tbody>{(["total", "area", "efficiency"] as const).map(key => (
          <tr key={key}>
            <th scope="row">{t("ea." + key)}</th>
            <td>{fmt(row[key])}</td><td>{fmt(preview[key])}</td>
            <td>{changeLabel(row[key], preview[key], fmt, key === "efficiency")}</td>
          </tr>
        ))}</tbody>
      </table> : <dl>
        <div><dt>{t("ea.total")}</dt><dd>{fmt(row.total)}</dd></div>
        <div title={t("ea.areaHelp")}><dt>{t("ea.area")}</dt>
          <dd>{fmt(row.area)}{!row.chain && <small> ({stats[0] * stats[1]} + {fmt(row.area - stats[0] * stats[1])})</small>}</dd></div>
        <div><dt>{t("ea.efficiency")}</dt><dd>{fmt(row.efficiency)}</dd></div>
      </dl>}
      {row.parts.length > 0 ? <details>
        <summary>{t(row.chain ? "ea.ownBreakdown" : "ea.breakdown", { n: row.parts.length })}</summary>
        <table>
          <thead><tr><th>{t("ea.stat")}</th><th>{t("ea.value")}</th><th>{t("ea.points")}</th></tr></thead>
          <tbody>{row.parts.map(part => {
            const metric = t("ea.metric." + part.name);
            const boost = part.indirect && Object.keys(BOOST_OUTPUTS).find(key => BOOST_OUTPUTS[key].includes(part.name));
            return <tr key={part.name + (boost || "")}>
              <td><StatLabel name={boost || part.name} label={boost ? t("ea.indirect", { what: metric }) : metric} />
                {boost && <small> {t("ea.others")}</small>}</td>
              <td>{fmt(part.value)}</td><td>{fmt(part.points)}</td>
            </tr>;
          })}</tbody>
        </table>
      </details> : <span className="ea-meta">{t("ea.noPoints")}</span>}
    </> : <p>{t("ea." + row.reason)}</p>}
  </section>;
}

function Workspace({ scores, fmt, onInspect, facts }: {
  facts: ProductionOverview | null | undefined;
  scores: Scores; fmt: AnalysisState["fmt"]; onInspect: (building: BuildingView) => void;
}) {
  const t = useT();
  const { city, data, preset, custom, weights, scope, metric, rows, count, population, change } = scores;
  const [selected, setSelected] = useState<string>();
  const [query, setQuery] = useState("");
  const [unrated, setUnrated] = useState(false);
  const protectedCount = rows.filter(r => r.reason === "protected").length;
  const eligible = rows.length - protectedCount;
  const missing = eligible - count;
  const chainIssues = rows.filter(r => r.reason === "chainLoose" || r.reason === "chainUnknown").length;
  const unknownEra = rows.filter(r => r.reason === "missingEra").length;
  const [descending, setDescending] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Weights>({});
  const list = useRef<HTMLDivElement>(null);
  const filter = query.trim().toLowerCase();
  const matches = rows.filter(r => (!unrated || (!r.stats && r.reason !== "protected")) &&
    (!filter || r.building.name.toLowerCase().includes(filter)));
  const visible = descending ? [...matches.filter(r => r.stats).reverse(), ...matches.filter(r => !r.stats)] : matches;
  const current = visible.find(r => r.id === selected) ?? visible[0];

  function inspect(row: Row) {
    if (editing) return;
    setQuery("");
    setUnrated(false);
    setSelected(row.id);
    requestAnimationFrame(() => {
      const match = Array.from(list.current?.children ?? []).find(el => (el as HTMLElement).dataset.id === row.id);
      match?.scrollIntoView?.({ block: "nearest" });
    });
  }

  return <>
    <div className="ea-controls">
      <ScoreControls scores={scores} onPreset={() => { setEditing(false); setSelected(undefined); }}
        onMetric={() => setSelected(undefined)} />
      <button aria-pressed={editing} onClick={() => { setDraft(weights); setEditing(!editing); }}>
        {editing ? t("ea.cancel") : t("ea.weights")}
      </button>
      <PresetSummary data={data} preset={preset} weights={editing ? draft : weights} />
    </div>
    {!count && <p role="status">{t("ea.noneScored")}</p>}
    <div className="ea-body">
      <section className="ea-visual">
        <div className="ea-caption">
          <strong>{t("ea.scored", { n: count, all: eligible })}</strong>
          <span>{scope === "catalog" ? t("ea.through", { n: population, era: t("ea.era." + data.era) })
            : t("ea.againstCity", { n: population })}</span>
        </div>
        <div className="ea-coverage">
          <span>{t("ea.coverage", { protected: protectedCount, era: unknownEra, stats: missing - unknownEra - chainIssues })}
            {!!chainIssues && <> · {t("ea.chainIssues", { n: chainIssues })}</>}</span>
          {!!missing && <button aria-pressed={unrated} disabled={editing} onClick={() => {
            setUnrated(!unrated); setSelected(undefined); setQuery("");
            if (list.current) list.current.scrollTop = 0;
          }}>{t(unrated ? "ea.showAll" : "ea.showUnrated")}</button>}
        </div>
        <HeatMap facts={facts} greatBuildings={city.great_buildings} view={city.map_view} rows={rows}
          selected={current} metric={metric} onSelect={inspect} fmt={fmt} />
        <div className="ea-legend">
          {t("ea.low")}<i style={{ background: heatGradient }} />{t("ea.high")}<span className="ea-dot" style={{ background: heat(null) }} />{t("ea.unrated")}
        </div>
      </section>
      {editing ? <form className="ea-panel" onSubmit={event => {
        event.preventDefault();
        const next = { ...custom, [preset]: draft };
        if (data.metrics.every(k => (draft[k] ?? 0) === (data.presets[preset].weights[k] ?? 0))) delete next[preset];
        change({ custom: next }); setEditing(false); setSelected(undefined);
      }}>
        <h3>{t("ea.weights")}</h3>
        <p>{t("ea.weightHint")}</p>
        <div className="ea-inputs">
          {data.metrics.map(key => <label key={key}><StatLabel name={key} label={t("ea.metric." + key)} />
            <input aria-label={t("ea.metric." + key)} type="number" step="any" min={0} max={10000} required value={draft[key] ?? 0}
              onChange={e => setDraft({ ...draft, [key]: e.target.valueAsNumber || 0 })} />
          </label>)}
        </div>
        <div className="ea-actions">
          <button type="button" onClick={() => setDraft(data.presets[preset].weights)}>{t("ea.reset")}</button>
          <button className="ea-apply" disabled={!Object.values(draft).some(n => n > 0)}>{t("ea.apply")}</button>
        </div>
      </form> : <aside className="ea-panel">
        {current && <Details key={current.id} row={current} fmt={fmt}
          head={current.chain && scores.byId.get(current.chain.head)?.row.building.name} />}
        {current && <button type="button" aria-haspopup="dialog"
          onClick={() => onInspect(current.building)}>{t("map.clickDetails")}</button>}
        <div className="ea-list-controls">
          <h3>{t("ea.ranking")}</h3>
          <button onClick={() => { setDescending(!descending); setSelected(undefined); if (list.current) list.current.scrollTop = 0; }}>
            {descending ? t("ea.highFirst") : t("ea.lowFirst")}
          </button>
        </div>
        <input type="search" value={query} aria-label={t("buildings.search")} placeholder={t("buildings.search")}
          onChange={e => { setQuery(e.target.value); setSelected(undefined); }} />
        <div className="ea-list" ref={list} aria-label={t("ea.ranking")}>
          {visible.map(r => <button key={r.id} data-id={r.id} aria-pressed={current?.id === r.id}
            onClick={() => setSelected(r.id)}>
            <span className="ea-dot" style={{ background: heat(r.percentile) }} />
            <span>{r.building.name}<small>{r.era ? t("ea.era." + r.era) : t("ea.missingEra")} · {r.building.size}{r.chain && " · " + t("ea.chain", { n: r.chain.size })}</small></span>
            <b>{r.stats ? fmt(r[metric]) : "—"}</b>
          </button>)}
          {!visible.length && <p>{t("buildings.noneFound")}</p>}
        </div>
      </aside>}
    </div>
    <footer>
      <span>{t(data.presets[preset].mode === "classic" ? "ea.raw" : data.reference.length ? "ea.norm" : "ea.normCity")}
        {" "}{t("ea.areaHelp")} {t("ea.baseOnly")}</span>
      <span>{t("ea.updated", { date: data.version.slice(0, 10) })}</span>
    </footer>
  </>;
}

export default function Analysis({ analysis, close }: { analysis: AnalysisState; close: () => void }) {
  const t = useT();
  const dialog = useModalDialog();
  // Keep the two dialogs as siblings so Escape closes only the top one.
  const [inspected, inspect] = useState<BuildingView>();
  const facts = useProduction(analysis.city);
  return createPortal(<>
    <dialog className="ea" ref={dialog} onCancel={close} aria-labelledby="ea-title">
      <header>
        <div><h2 id="ea-title">{t("ea.title")}</h2><span>{t("ea.intro")}</span></div>
        <button onClick={close}>{t("ea.close")} ×</button>
      </header>
      {analysis.result ? <Workspace facts={facts} scores={analysis.result} fmt={analysis.fmt} onInspect={inspect} />
        : <div className="ea-empty"><ScoreStatus analysis={analysis} /></div>}
    </dialog>
    {inspected && analysis.city && <BuildingInspector city={analysis.city} view={inspected}
      data={facts} close={() => inspect(undefined)} />}
  </>, document.body);
}
