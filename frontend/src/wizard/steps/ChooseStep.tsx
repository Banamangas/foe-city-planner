import { useEffect, useState } from "react";
import { CityMap } from "../../components/CityMap";
import { useCityStore } from "../../stores/cityStore";
import { StepNav } from "../StepNav";
import { RunSummary } from "../components/RunTraceView";
import { LayoutThumb } from "../components/LayoutThumb";
import { OverviewTable } from "../components/OverviewTable";
import { CARD_SORTS, cardFacts, sortLayouts, type CardSort } from "../cards";
import { statRows } from "../stats";
import { useT, useWizardStore } from "../wizardStore";

export function ChooseStep() {
  const t = useT();
  const lang = useWizardStore((s) => s.lang);
  const go = useWizardStore((s) => s.go);
  const layouts = useWizardStore((s) => s.layouts);
  const selectedId = useWizardStore((s) => s.selectedId);
  const select = useWizardStore((s) => s.select);
  const report = useWizardStore((s) => s.report);
  const [sortBy, setSortBy] = useState<CardSort>("roads");
  const city = useCityStore((s) => s.city);
  const applyImprovement = useCityStore((s) => s.applyImprovement);
  const optimized = useCityStore((s) => s.optimized);
  const setViewMode = useCityStore((s) => s.setViewMode);

  const selected = typeof selectedId === "number" ? layouts.find((l) => l.id === selectedId) ?? null : null;
  const onPlayer = selectedId === "player";
  const entry = selected;

  useEffect(() => {
    if (entry) {
      applyImprovement({
        k: entry.k ?? 0, achieved: entry.achieved, roads: entry.roads, buildings: entry.buildings,
        to_store: entry.to_store, added: entry.added,
      }, undefined, ` ${t("map.newSuffix")}`);
    } else if (onPlayer) {
      setViewMode("current");
    }
    // The entry object is stable per id; re-apply only when the choice (or the language) changes.
  }, [entry?.id, onPlayer, lang, applyImprovement, setViewMode]); // eslint-disable-line react-hooks/exhaustive-deps

  const labels = {
    current: t("map.current"), optimized: t("map.optimized"), fit: t("map.fit"),
    townhall: t("map.townhall"), needsRoad: t("map.needsRoad"),
    removedClickToKeep: t("map.removedClickToKeep"),
  };
  const before = city?.stats;
  const after = entry?.stats ?? before;
  const rows = before && after ? statRows(before, after, lang) : [];
  const best = layouts.length ? sortLayouts(layouts, "roads")[0].id : null;
  const view = city?.map_view ?? null;

  return (
    <section className="step-body">
      <h2>{t("step.choose")}</h2>
      <p>{t("choose.intro")}</p>
      {report && <RunSummary report={report} />}
      <div className="card-sort">
        <label>
          {t("choose.sort")}{" "}
          <select value={sortBy} onChange={(e) => setSortBy(e.target.value as CardSort)}>
            {CARD_SORTS.map((k) => <option key={k} value={k}>{t(`choose.sort.${k}`)}</option>)}
          </select>
        </label>
      </div>
      <div className="layout-cards" role="listbox" aria-label={t("step.choose")}>
        {sortLayouts(layouts, sortBy).map((l) => {
          const f = cardFacts(l, before);
          return (
            <button
              key={l.id}
              type="button"
              role="option"
              aria-selected={selectedId === l.id}
              className={`layout-card${selectedId === l.id ? " on" : ""}`}
              onClick={() => select(l.id)}
            >
              {view && <LayoutThumb entry={l} view={view} />}
              {l.packed && <span className="card-badge">{t("choose.packed")}</span>}
              <span className="card-title">{t(l.id === best ? "choose.cardBest" : "choose.card", { n: f.roads })}</span>
              {f.gain !== null && f.gain > 0 && <span className="card-fact">{t("choose.gain", { n: f.gain })}</span>}
              {f.moved !== null && <span className="card-fact">{t("choose.moved", { n: f.moved })}</span>}
              {f.area && <span className="card-fact">{t("choose.area", { w: f.area[0], h: f.area[1] })}</span>}
              {f.freeGain !== null && f.freeGain > 0 && <span className="card-fact">{t("choose.free", { n: f.freeGain })}</span>}
            </button>
          );
        })}
        <button
          type="button"
          role="option"
          aria-selected={onPlayer}
          className={`layout-card player${onPlayer ? " on" : ""}`}
          onClick={() => select("player")}
        >
          {view && <LayoutThumb entry={null} view={view} />}
          <span className="card-title">{t(city?.start_from === "plan" ? "choose.plan" : "choose.player", { n: before?.roads ?? "–" })}</span>
        </button>
      </div>
      <div className="buildings-layout">
        <div className="map-box"><CityMap labels={labels} editable={false} tr={t} /></div>
        <aside className="changes-panel">
          <h3>{t("choose.beforeAfter")}</h3>
          <table className="stats-table">
            <thead>
              <tr><th></th><th>{t("choose.before")}</th><th>{t("choose.after")}</th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.key}><th scope="row">{t(r.key)}</th><td>{r.before}</td><td>{r.after}</td></tr>
              ))}
            </tbody>
          </table>
          {view && view.buildings && (
            <OverviewTable
              view={view}
              before={{ buildings: view.buildings, roads: view.current_roads }}
              after={entry && optimized ? { buildings: optimized.buildings, roads: optimized.roads }
                : { buildings: view.buildings, roads: view.current_roads }}
            />
          )}
        </aside>
      </div>
      <StepNav canBack={true} canNext={entry !== null} onBack={() => go(3)} onNext={() => go(5)} />
    </section>
  );
}
