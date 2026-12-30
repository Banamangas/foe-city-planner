import { PopulationSummary } from "../../components/PopulationSummary";
import { useAnalysis } from "../../analysis/useAnalysis";
import { AnalysisButton } from "../../analysis/AnalysisButton";
import { PlannedCopies, useMaxCopies } from "../../components/PlannedCopies";
import { StoreCopiesButton } from "../../components/StoreCopiesDialog";
import { useEffect, useState } from "react";
import { PreviewStatus, useEditPreview } from "../../components/EditPreview";
import { CityMap } from "../../components/CityMap";
import { useCityStore } from "../../stores/cityStore";
import { StepNav } from "../StepNav";
import { SpaceSummary } from "../../components/SpaceSummary";
import { addCopies, catalogAdd, copiesLeft, isEmptyEdits } from "../../edits";
import { useT, useWizardStore } from "../wizardStore";
import { AddBuildingDialog } from "./AddBuildingDialog";

export function BuildingsStep() {
  const t = useT();
  const go = useWizardStore((s) => s.go);
  const city = useCityStore((s) => s.city);
  const analysis = useAnalysis(city);
  const edits = useCityStore((s) => s.edits);
  const setEdits = useCityStore((s) => s.setEdits);
  const editReport = useCityStore((s) => s.editReport);
  const ready = useEditPreview();
  const [adding, setAdding] = useState(false);
  const max = useMaxCopies();
  const setViewMode = useCityStore((s) => s.setViewMode);

  // Back from Choose leaves the optimized layout on the map; clicks remove buildings only on the current one.
  useEffect(() => { setViewMode("current"); }, [setViewMode]);

  const cityId = city?.city_id;
  const labels = {
    current: t("map.current"), optimized: t("map.optimized"), fit: t("map.fit"),
    townhall: t("map.townhall"), needsRoad: t("map.needsRoad"),
    removedClickToKeep: t("map.removedClickToKeep"),
  };
  const overflow = editReport && !editReport.space.fits_without_roads ? editReport.space.overflow : 0;
  const tooBig = editReport !== null && !editReport.space.fits_without_roads;

  return (
    <section className="step-body">
      <h2>{t("step.buildings")}</h2>
      <p>{t("buildings.intro")}</p>
      <div className="buildings-layout edit-layout">
        <div className="map-box"><CityMap defaultColor="hammer" analysis={analysis} labels={labels} editable tr={t} /></div>
        <aside className="changes-panel">
          <h3>{t("buildings.changes")}</h3>
          <AnalysisButton analysis={analysis} />
          <SpaceSummary />
          {city && <PopulationSummary city={city} report={editReport} hasEdits={!isEmptyEdits(edits)} />}
          <PlannedCopies />
          <div className="edit-actions">
            <button type="button" className="btn" onClick={() => setAdding(true)}>
              {t("buildings.add")}
            </button>
            <StoreCopiesButton />
          </div>
          {edits.remove.length === 0 && edits.add.length === 0 && <p className="private-note">{t("buildings.nothing")}</p>}
          {tooBig && <p className="field-error">{t("buildings.overflow", { n: overflow })}</p>}
          {editReport?.cascades.map((c) => (
            <p key={c.main} className="cascade-note">{t("buildings.cascade", { main: c.main_name })}</p>
          ))}
          <PreviewStatus />
        </aside>
      </div>
      {adding && cityId && (
        <AddBuildingDialog
          cityId={cityId}
          max={max}
          onPick={(entry, count) => {
            const spec = catalogAdd(entry, count);
            if (copiesLeft(edits, spec, max) < count) return t("buildings.copyLimit", { name: entry.name, n: max });
            setEdits(addCopies(edits, spec));
            return "";
          }}
          onClose={() => setAdding(false)}
        />
      )}
      <StepNav canBack={true} canNext={ready} onBack={() => go(1)} onNext={() => go(3)} />
    </section>
  );
}
