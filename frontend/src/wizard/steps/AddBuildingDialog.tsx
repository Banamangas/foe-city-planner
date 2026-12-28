import { BuildingPicture } from "../../components/BuildingPicture";
import { useEffect, useState } from "react";
import { apiCatalog } from "../../api";
import { parseCount } from "../../edits";
import type { CatalogEntry } from "../../types";
import { useT, useWizardStore } from "../wizardStore";

type Props = {
  cityId: string;
  /** Most copies of one building. */
  max: number;
  /** Adds the copies, or returns why it could not. */
  onPick: (entry: CatalogEntry, count: number) => string;
  onClose: () => void;
};

export function AddBuildingDialog({ cityId, max, onPick, onClose }: Props) {
  const t = useT();
  const lang = useWizardStore((s) => s.lang);
  const [q, setQ] = useState("");
  const [rows, setRows] = useState<CatalogEntry[]>([]);
  const [failed, setFailed] = useState(false);
  const [pending, setPending] = useState(true);
  const [count, setCount] = useState("1");
  const [error, setError] = useState("");
  const [added, setAdded] = useState("");

  const pick = (entry: CatalogEntry) => {
    const n = parseCount(count, max);
    const problem = n === null ? t("qty.error", { n: max }) : onPick(entry, n);
    setError(problem);
    setAdded(problem ? "" : t("qty.added", { n: n!, name: entry.name }));
    // Back to one, so a large quantity never carries over to the next building.
    if (!problem) setCount("1");
  };

  useEffect(() => {
    let stale = false;
    setPending(true);
    const timer = setTimeout(() => {
      apiCatalog(q.trim(), cityId, lang)
        .then((r) => { if (!stale) { setRows(r.results); setFailed(false); setPending(false); } })
        .catch(() => { if (!stale) { setFailed(true); setPending(false); } });
    }, 300);
    return () => { stale = true; clearTimeout(timer); };
  }, [q, cityId, lang]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const empty = !pending && !failed && rows.length === 0;

  return (
    <div className="guide-backdrop" role="dialog" aria-modal="true" aria-label={t("buildings.addTitle")}>
      <div className="guide-modal add-dialog">
        <h3>{t("buildings.addTitle")}</h3>
        <input
          type="search" autoFocus value={q} placeholder={t("buildings.search")}
          aria-label={t("buildings.search")} onChange={(e) => setQ(e.target.value)}
        />
        <label className="count-field">{t("qty.new")}
          <input type="number" min={1} max={max} step={1} value={count} aria-invalid={!!error}
            onChange={(e) => { setCount(e.target.value); setError(""); }} />
        </label>
        <p className="private-note">{t("qty.pick")}</p>
        {failed && <p className="field-error">{t("buildings.catalogError")}</p>}
        {pending && <p className="private-note">{t("buildings.searching")}</p>}
        {empty && (
          <p className="private-note">{t(q.trim() === "" ? "buildings.searchHint" : "buildings.noneFound")}</p>
        )}
        <ul className="catalog-list">
          {!pending && !failed && rows.map((r) => (
            <li key={r.id}>
              <button type="button" className="catalog-row" onClick={() => pick(r)}>
                <BuildingPicture cityentityId={r.id} size={40} />
                <span className="catalog-name">{r.name}</span>
                <span className="catalog-size">{r.length}x{r.width}</span>
                {(r.stored ?? 0) > 0 && (
                  <span className="catalog-stored">{t("buildings.stored", { n: r.stored ?? 0 })}</span>
                )}
              </button>
            </li>
          ))}
        </ul>
        <div role="status">{error ? <p className="field-error">{error}</p> : added && <p>{added}</p>}</div>
        <button type="button" className="btn" onClick={onClose}>{t("buildings.done")}</button>
      </div>
    </div>
  );
}
