import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useT, useWizardStore } from "../wizard/wizardStore";
import type { LoadResponse } from "../types";
import { HeatMap } from "./HeatMap";
import { heat, rank, type Metric, type Row, type Scope, type Snapshot, type Weights } from "./score";
import "./analysis.css";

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

function Details({ row, fmt }: { row: Row; fmt: (n: number) => string }) {
  const t = useT();
  const stats = row.stats;
  return <section className="ea-detail" aria-live="polite">
    <div className="ea-line">
      <span className="ea-dot" style={{ backgroundColor: heat(row.percentile) }} />
      <strong>{row.building.name}</strong>
      {row.percentile !== null && <span className="ea-badge">{t("ea.rank", { n: Math.round(row.percentile) })}</span>}
    </div>
    <div className="ea-meta">{row.era ? t("ea.era." + row.era) : t("ea.missingEra")} · {row.building.size}
      {stats?.[3] && <b> · {t("ea.limited")}</b>}</div>
    {stats ? <>
      <dl>
        <div><dt>{t("ea.total")}</dt><dd>{fmt(row.total)}</dd></div>
        <div title={t("ea.areaHelp")}><dt>{t("ea.area")}</dt>
          <dd>{fmt(row.area)}<small> ({stats[0] * stats[1]} + {fmt(row.area - stats[0] * stats[1])})</small></dd></div>
        <div><dt>{t("ea.efficiency")}</dt><dd>{fmt(row.efficiency)}</dd></div>
      </dl>
      {row.parts.length > 0 ? <details>
        <summary>{t("ea.breakdown", { n: row.parts.length })}</summary>
        <table>
          <thead><tr><th>{t("ea.stat")}</th><th>{t("ea.value")}</th><th>{t("ea.points")}</th></tr></thead>
          <tbody>{row.parts.map(part => <tr key={part.name}>
            <td>{t("ea.metric." + part.name)}</td><td>{fmt(part.value)}</td><td>{fmt(part.points)}</td>
          </tr>)}</tbody>
        </table>
      </details> : <span className="ea-meta">{t("ea.noPoints")}</span>}
    </> : <p>{t("ea." + row.reason)}</p>}
  </section>;
}

function Workspace({ city, data }: { city: LoadResponse; data: Snapshot }) {
  const t = useT();
  const lang = useWizardStore(s => s.lang);
  const fmt = useMemo(() => new Intl.NumberFormat(lang, { maximumFractionDigits: 3 }).format, [lang]);
  const [{ preset, custom }, setPrefs] = useState(() => preferences(data));
  const [scope, setScope] = useState<Scope>(data.reference.length ? "catalog" : "city");
  const [metric, setMetric] = useState<Metric>("efficiency");
  const [selected, setSelected] = useState<string>();
  const [query, setQuery] = useState("");
  const [descending, setDescending] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Weights>({});
  const list = useRef<HTMLDivElement>(null);
  const weights = custom[preset] ?? data.presets[preset].weights;
  const { rows, count, population } = useMemo(() => rank(city.map_view.buildings, data, preset, weights, metric, scope),
    [city, data, preset, weights, metric, scope]);

  useEffect(() => {
    try { localStorage.setItem(storageKey, JSON.stringify({ preset, custom })); }
    catch { /* Keep the active weights in memory in private browsing. */ }
  }, [preset, custom]);

  const filter = query.trim().toLowerCase();
  const matches = filter ? rows.filter(r => r.building.name.toLowerCase().includes(filter)) : rows;
  const visible = descending ? [...matches.filter(r => r.stats).reverse(), ...matches.filter(r => !r.stats)] : matches;
  const current = visible.find(r => r.id === selected) ?? visible[0];

  function inspect(row: Row) {
    if (editing) return;
    setQuery("");
    setSelected(row.id);
    requestAnimationFrame(() => {
      const match = Array.from(list.current?.children ?? []).find(el => (el as HTMLElement).dataset.id === row.id);
      match?.scrollIntoView?.({ block: "nearest" });
    });
  }

  return <>
    <div className="ea-controls">
      <label>{t("ea.playstyle")}
        <select value={preset} onChange={e => {
          setPrefs({ preset: e.target.value, custom }); setEditing(false); setSelected(undefined);
        }}>
          {Object.keys(data.presets).map(p => <option key={p} value={p}>
            {t("ea.preset." + p)}{custom[p] ? " *" : ""}
          </option>)}
        </select>
      </label>
      <label>{t("ea.compare")}
        <select value={scope} onChange={e => setScope(e.target.value as Scope)}>
          <option value="city">{t("ea.city")}</option>
          <option value="catalog" disabled={!data.reference.length}>{t("ea.catalog")}</option>
        </select>
      </label>
      <label>{t("ea.measure")}
        <select value={metric} onChange={e => { setSelected(undefined); setMetric(e.target.value as Metric); }}>
          <option value="efficiency">{t("ea.efficiency")}</option>
          <option value="total">{t("ea.total")}</option>
        </select>
      </label>
      <button aria-pressed={editing} onClick={() => { setDraft(weights); setEditing(!editing); }}>
        {editing ? t("ea.cancel") : t("ea.weights")}
      </button>
    </div>
    {!count && <p role="status">{t("ea.noneScored")}</p>}
    <div className="ea-body">
      <section className="ea-visual">
        <div className="ea-caption">
          <strong>{t("ea.scored", { n: count, all: rows.length })}</strong>
          <span>{scope === "catalog" ? t("ea.through", { n: population, era: t("ea.era." + data.era) })
            : t("ea.againstCity", { n: population })}</span>
        </div>
        <HeatMap view={city.map_view} rows={rows} selected={current} metric={metric} onSelect={inspect} fmt={fmt} />
        <div className="ea-legend">
          {t("ea.low")}<i />{t("ea.high")}<span className="ea-dot" style={{ background: heat(null) }} />{t("ea.unrated")}
        </div>
      </section>
      {editing ? <form className="ea-panel" onSubmit={event => {
        event.preventDefault();
        const next = { ...custom, [preset]: draft };
        if (data.metrics.every(k => (draft[k] ?? 0) === (data.presets[preset].weights[k] ?? 0))) delete next[preset];
        setPrefs({ preset, custom: next }); setEditing(false); setSelected(undefined);
      }}>
        <h3>{t("ea.weights")}</h3>
        <p>{t("ea.weightHint")}</p>
        <div className="ea-inputs">
          {data.metrics.map(key => <label key={key}>{t("ea.metric." + key)}
            <input type="number" step="any" min={0} max={10000} required value={draft[key] ?? 0}
              onChange={e => setDraft({ ...draft, [key]: e.target.valueAsNumber || 0 })} />
          </label>)}
        </div>
        <div className="ea-actions">
          <button type="button" onClick={() => setDraft(data.presets[preset].weights)}>{t("ea.reset")}</button>
          <button className="ea-apply" disabled={!Object.values(draft).some(n => n > 0)}>{t("ea.apply")}</button>
        </div>
      </form> : <aside className="ea-panel">
        {current && <Details key={current.id} row={current} fmt={fmt} />}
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
            <span>{r.building.name}<small>{r.era ? t("ea.era." + r.era) : t("ea.missingEra")} · {r.building.size}</small></span>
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

export default function Analysis({ city, close }: { city: LoadResponse; close: () => void }) {
  const t = useT();
  const dialog = useRef<HTMLDialogElement>(null);
  const [data, setData] = useState<Snapshot>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    fetch("/api/cities/" + encodeURIComponent(city.city_id) + "/efficiency", { signal: controller.signal })
      .then(async response => {
        if (!response.ok) throw new Error(response.status === 503 ? "ea.unavailable" : "ea.failed");
        const snapshot: Snapshot = await response.json();
        if (!controller.signal.aborted) setData(snapshot);
      }).catch(e => {
        if (!controller.signal.aborted) setError(e.message === "ea.unavailable" ? e.message : "ea.failed");
      });
    return () => controller.abort();
  }, [city.city_id, attempt]);

  return createPortal(<dialog className="ea" ref={dialog} onCancel={close} aria-labelledby="ea-title">
    <header>
      <div><h2 id="ea-title">{t("ea.title")}</h2><span>{t("ea.intro")}</span></div>
      <button onClick={close}>{t("ea.close")} ×</button>
    </header>
    {data ? <Workspace city={city} data={data} /> : <div className="ea-empty" role="status">
      <p>{t(error || "ea.loading")}</p>
      {error && <button onClick={() => setAttempt(n => n + 1)}>{t("ea.retry")}</button>}
    </div>}
  </dialog>, document.body);
}
