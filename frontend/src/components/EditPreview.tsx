import { useEffect, useRef } from "react";
import { apiPreviewEdits, apiSaveEdits } from "../api";
import { emptyEdits, forServer, isEmptyEdits } from "../edits";
import { useCityStore } from "../stores/cityStore";
import { useT } from "../wizard/wizardStore";

export function canSubmitEdits({ edits, editReport, editError }: ReturnType<typeof useCityStore.getState>) {
  return isEmptyEdits(edits) || !!(editReport?.preview_id && !editError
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
        if (save && (!report || (report.space.fits_without_roads && !report.not_composable.length))) {
          saving = true;
          saves = saves.catch(() => {}).then(() => current() ? apiSaveEdits(city.city_id, body, report?.preview_id) : undefined);
          await saves;
        }
        if (current()) setEditReport(report);
      } catch {
        if (current()) setEditReport(null, saving ? "saveError" : "previewError");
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
  if (!error && isEmptyEdits(edits)) return null;
  return <div aria-live="polite">
    {error ? <>
      <p className="field-error">{t(error === "saveError" ? "buildings.saveError" : "buildings.previewError")}</p>
      <button type="button" className="btn" onClick={() => setEdits(edits)}>{t("buildings.retry")}</button>
    </> : !report ? <p>{t("buildings.pending")}</p> : report.not_composable?.length ?
      <p className="field-error">{t("buildings.chainConflict")}</p> : null}
    <button type="button" className="btn" onClick={() => setEdits(emptyEdits())}>{t("buildings.undo")}</button>
  </div>;
}
