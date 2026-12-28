import "./spaceSummary.css";
import { useCityStore } from "../stores/cityStore";
import { isEmptyEdits } from "../edits";
import { changesSummary } from "../wizard/edits";
import { useT } from "../wizard/wizardStore";
import type { EditReport } from "../types";

/** What a set of changes does to the physical space of the city. */
export function spaceTotals(report: EditReport) {
  const { space, to_store, added } = report;
  // Linked pieces that leave with their main building, on top of the clicks.
  const clicked = new Set(report.removed);
  return {
    stored: to_store.length,
    linked: to_store.filter((b) => !clicked.has(b.entity_id)).length,
    added: added.length,
    freed: space.removed_cells,
    used: space.added_cells,
    net: space.removed_cells - space.added_cells,
    free: space.free_cells,
    roads: space.upload_roads,
  };
}

const signed = (n: number) => (n > 0 ? `+${n}` : n < 0 ? `\u2212${-n}` : "0");

/** Shared by both editors, so they can never show different numbers. Counts
 *  come from the server report; before it arrives only the clicks are known. */
export function SpaceSummary() {
  const t = useT();
  const edits = useCityStore((s) => s.edits);
  const report = useCityStore((s) => s.editReport);
  const picked = changesSummary(edits);
  const s = report && spaceTotals(report);
  const active = !isEmptyEdits(edits);
  return (
    <div className="space-summary">
      <dl>
        <dt>{t("space.removed", { n: s ? s.stored : picked.removed })}</dt>
        <dd>{active && t("space.freed", { n: s?.freed ?? "—" })}</dd>
        <dt>{t("space.added", { n: s ? s.added : picked.added })}</dt>
        <dd>{active && t("space.used", { n: s?.used ?? "—" })}</dd>
        {active && <>
          <dt className="space-net">{t("space.net")}</dt><dd className="space-net">{s ? signed(s.net) : "—"}</dd>
          <dt>{t("space.free")}</dt><dd>{s ? signed(s.free).replace("+", "") : "—"}</dd>
          <dt>{t("space.roads")}</dt><dd>{s?.roads ?? "—"}</dd>
        </>}
      </dl>
      {s && s.linked > 0 && <p className="space-note">{t("space.linked", { n: s.linked })}</p>}
      {active && (!s || s.free >= 0) && <p className="space-note">{t("space.note")}</p>}
    </div>
  );
}
