import { useEffect, useRef } from "react";
import { apiPreviewEdits, apiSaveEdits, RefusedError } from "../api";
import { emptyEdits, forServer, isEmptyEdits } from "../edits";
import { useCityStore } from "../stores/cityStore";
import { useT } from "../wizard/wizardStore";

type CityState = ReturnType<typeof useCityStore.getState>;

export function populationBlocked({ city, edits, editReport, populationUpdate }: CityState) {
  if (isEmptyEdits(edits)) {
    const free = (populationUpdate ?? city)?.population?.free;
    return free != null && free < 0;
  }
  return !!(editReport?.population?.shortfall || editReport?.population?.needs_proof);
}

export function canSubmitEdits(state: CityState) {
  if (state.populationPending || populationBlocked(state)) return false;
  const { edits, editReport, editError } = state;
  if (isEmptyEdits(edits)) return true;
  return !!(editReport?.preview_id && !editError
    && editReport.space.fits_without_roads && !editReport.not_composable.length);
}

// Serialize advanced editor writes so a slow request cannot overwrite a later undo.
let saves = Promise.resolve();
export function useEditPreview(persist = false) {
  const city = useCityStore((s) => s.city);
  const edits = useCityStore((s) => s.edits);
  const settled = useCityStore((s) => !!(s.editReport || s.editError));
  const loaded = useRef(city);
  const initial = useRef(edits);

  useEffect(() => {
    if (!city || settled) return;
    if (loaded.current !== city) {
      loaded.current = city;
      initial.current = edits;
    }
    const save = persist && edits !== initial.current;
    const empty = isEmptyEdits(edits);
    if (empty && !save) return;
    let active = true;
    const current = () => active && useCityStore.getState().edits === edits;
    const timer = setTimeout(async () => {
      if (!current()) return;
      const body = forServer(edits);
      const { setEditReport } = useCityStore.getState();
      let saving = false;
      try {
        const report = empty ? null : (await apiPreviewEdits(city.city_id, body)).report;
        if (!current()) return;
        if (!empty && (!report?.preview_id || !report.space || !Array.isArray(report.not_composable))) {
          throw new Error("Invalid preview");
        }
        if (save) {
          saving = true;
          saves = saves.catch(() => {}).then(() => current() ? apiSaveEdits(city.city_id, body, report?.preview_id) : undefined);
          await saves;
        }
        if (current()) setEditReport(report);
      } catch (err) {
        if (!current()) return;
        if (err instanceof RefusedError) {
          if (err.body.protected_id != null) {
            setEditReport(null, "protected");
            return;
          }
          setEditReport(null, err.body.space ? `overflow:${err.body.space.overflow}` : err.body.max_count ? `limit:${err.body.max_count}` : `refused:${err.message}`);
        } else setEditReport(null, saving ? "saveError" : "previewError");
      }
    }, persist ? 250 : 400);
    return () => { active = false; clearTimeout(timer); };
  }, [city, edits, settled, persist]);
  return useCityStore(canSubmitEdits);
}

export function PreviewStatus() {
  const t = useT();
  const edits = useCityStore((s) => s.edits);
  const report = useCityStore((s) => s.editReport);
  const error = useCityStore((s) => s.editError);
  const setEdits = useCityStore((s) => s.setEdits);
  const undoEdits = useCityStore((s) => s.undoEdits);
  const canUndo = useCityStore((s) => s.editHistory.length > 0);
  const empty = isEmptyEdits(edits);
  if (!error && empty && !canUndo) return null;
  const [kind, detail] = [error.split(":", 1)[0], error.slice(error.indexOf(":") + 1)];
  const refused = kind === "protected" ? t("gb.restore") : kind === "limit" ? t("buildings.limit", { n: detail })
    : kind === "overflow" ? t("buildings.overflow", { n: detail })
    : kind === "refused" ? t("buildings.refused", { reason: detail }) : "";
  return <div className="preview-status" aria-live="polite">
    {refused ? <p className="field-error">{refused}</p> : error ? <>
      <p className="field-error">{t(error === "saveError" ? "buildings.saveError" : "buildings.previewError")}</p>
      <button type="button" className="btn" onClick={() => setEdits(edits)}>{t("buildings.retry")}</button>
    </> : !report && !empty ? <p>{t("buildings.pending")}</p> : report?.not_composable?.length ?
      <p className="field-error">{t("buildings.chainConflict")}</p> : null}
    <div className="edit-actions">
      {canUndo && <button type="button" className="btn" onClick={undoEdits}>{t("buildings.undoLast")}</button>}
      {!empty && <button type="button" className="btn" onClick={() => setEdits(emptyEdits())}>{t("buildings.undo")}</button>}
    </div>
  </div>;
}
