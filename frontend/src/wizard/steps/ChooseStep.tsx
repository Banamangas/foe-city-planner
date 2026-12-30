import { useEffect, useState, type CSSProperties } from "react";
import { CityMap } from "../../components/CityMap";
import { useCityStore } from "../../stores/cityStore";
import { StepNav } from "../StepNav";
import { RunSummary } from "../components/RunTraceView";
import { LayoutThumb } from "../components/LayoutThumb";
import { OverviewTable } from "../components/OverviewTable";
import { RoadAccess } from "../components/RoadAccess";
import { RepackPanel } from "../components/RepackPanel";
import { PackTime } from "../components/RunOptions";
import { CARD_SORTS, cardFacts, sortLayouts, type CardSort } from "../cards";
import { leading, useRepackStore } from "../repackStore";
import { DEFAULT_PACK_S } from "../run";
import { statRows } from "../stats";
import { useSavedFlag } from "../useSavedFlag";
import type { LayoutEntry } from "../types";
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

  const [showFacts, setShowFacts] = useSavedFlag("foeopt.choose.details", false);
  const [showCompare, setShowCompare] = useSavedFlag("foeopt.choose.compare", true);
  const [repackS, setRepackS] = useState(DEFAULT_PACK_S);
  const repack = useRepackStore();
  const repacking = repack.starting || repack.jobId !== null;
  // The attempt on the map, as it is right now; null shows the selected card.
  const live = !repack.jobId ? null : repack.watch === "best" ? leading(repack.attempts)
    : repack.attempts.find((a) => a.attempt === repack.watch) ?? null;
  const pick = (id: number | "player") => {
    repack.setWatch(null);
    select(id);
  };
  const startRepack = (l: LayoutEntry) => {
    select(l.id);
    void repack.start(l, repackS);
  };

  useEffect(() => {
    if (live && repack.source) {
      applyImprovement({
        k: repack.source.k ?? 0, achieved: live.roads.length, roads: live.roads, buildings: live.buildings,
        to_store: repack.source.to_store, added: repack.source.added,
      }, undefined, ` ${t("map.newSuffix")}`);
    } else if (entry) {
      applyImprovement({
        k: entry.k ?? 0, achieved: entry.achieved, roads: entry.roads, buildings: entry.buildings,
        to_store: entry.to_store, added: entry.added,
      }, undefined, ` ${t("map.newSuffix")}`);
    } else if (onPlayer) {
      setViewMode("current");
    }
    // The entry object is stable per id; re-apply only when the choice (or the language) changes.
  }, [live, entry, onPlayer, lang, applyImprovement, setViewMode]); // eslint-disable-line react-hooks/exhaustive-deps

  const labels = {
    current: t("map.current"), optimized: t("map.optimized"), fit: t("map.fit"),
    townhall: t("map.townhall"), needsRoad: t("map.needsRoad"),
    removedClickToKeep: t("map.removedClickToKeep"),
  };
  const before = city?.stats;
  const after = live ? live.stats : entry?.stats ?? before;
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
        <button type="button" className="link" onClick={() => setShowFacts(!showFacts)}>
          {t(showFacts ? "choose.hideFacts" : "choose.showFacts")}
        </button>
      </div>
      <p className="private-note">{t("repack.hint")}</p>
      {(showFacts || live) && <p className="private-note">{t("access.hint")}</p>}
      <div className="layout-cards" role="listbox" aria-label={t("step.choose")}>
        {sortLayouts(layouts, sortBy).map((l) => {
          const f = cardFacts(l, before);
          return (
            <div key={l.id} className="card-box" role="presentation">
            <button
              type="button"
              role="option"
              aria-selected={selectedId === l.id}
              className={`layout-card${selectedId === l.id ? " on" : ""}`}
              onClick={() => pick(l.id)}
            >
              {view && <LayoutThumb entry={l} view={view} area={showFacts ? l.stats : undefined} />}
              <span className="card-title">{t(l.id === best ? "choose.cardBest" : "choose.card", { n: f.roads })}</span>
              {showFacts && <>
              {l.packed && <span className="card-badge">{t("choose.packed")}</span>}
              {f.gain !== null && f.gain > 0 && <span className="card-fact">{t("choose.gain", { n: f.gain })}</span>}
              {f.moved !== null && <span className="card-fact">{t("choose.moved", { n: f.moved })}</span>}
              {f.area && <span className="card-fact">{t("choose.area", { w: f.area[0], h: f.area[1] })}</span>}
              <RoadAccess stats={l.stats} />
              {f.wasted !== null && f.wasted > 0 && <span className="card-fact">{t("choose.wasted", { n: f.wasted })}</span>}
              {f.freeGain !== null && f.freeGain > 0 && <span className="card-fact">{t("choose.free", { n: f.freeGain })}</span>}
              </>}
            </button>
            {selectedId === l.id && <>
              <button type="button" className="btn" disabled={repacking} onClick={() => startRepack(l)}
                aria-label={t("repack.buttonLabel", { n: f.roads })}>
                {t("repack.button")}
              </button>
              <PackTime seconds={repackS} onChange={setRepackS} label={t("repack.time")} extra={false} disabled={repacking} />
            </>}
            </div>
          );
        })}
        <button
          type="button"
          role="option"
          aria-selected={onPlayer}
          className={`layout-card player${onPlayer ? " on" : ""}`}
          onClick={() => pick("player")}
        >
          {view && <LayoutThumb entry={null} view={view} area={showFacts ? before : undefined} />}
          <span className="card-title">{t(city?.start_from === "plan" ? "choose.plan" : "choose.player", { n: before?.roads ?? "–" })}</span>
          {showFacts && before?.free_rect && before.free_rect[0] > 0 && <>
            <span className="card-fact">{t("choose.area", { w: before.free_rect[0], h: before.free_rect[1] })}</span>
            <RoadAccess stats={before} />
          </>}
        </button>
      </div>
      <RepackPanel view={view} />
      <div className="buildings-layout choose-layout"
        style={view?.width && view.height ? { "--city-shape": view.width / view.height } as CSSProperties : undefined}>
        <div className="map-box"><CityMap defaultColor="hammer" labels={labels} editable={false} tr={t} freeArea={showFacts || live ? after : undefined} /></div>
        <aside className={`changes-panel${showCompare ? "" : " folded"}`}>
          <button type="button" className="compare-toggle" aria-expanded={showCompare}
            onClick={() => setShowCompare(!showCompare)}>
            <span>{t("choose.beforeAfter")}</span>
            <span className="compare-arrow" aria-hidden="true">{showCompare ? "»" : "«"}</span>
          </button>
          {showCompare && <>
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
              after={(entry || live) && optimized ? { buildings: optimized.buildings, roads: optimized.roads }
                : { buildings: view.buildings, roads: view.current_roads }}
            />
          )}
          </>}
        </aside>
      </div>
      <StepNav canBack={true} canNext={entry !== null && !live} onBack={() => go(3)} onNext={() => go(5)} />
    </section>
  );
}
