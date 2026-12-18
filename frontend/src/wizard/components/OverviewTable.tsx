import type { BuildingView, MapView, RoadView } from "../../types";
import { CATEGORIES, CATEGORY_COLORS, countByCategory, largestFreeRect, roadsByLevel } from "../../overview";
import { useT } from "../wizardStore";

type Side = { buildings: BuildingView[]; roads: RoadView[] };

/** Before → after: roads by level, the largest free space, buildings per type. */
export function OverviewTable({ view, before, after }: { view: MapView; before: Side; after: Side }) {
  const t = useT();
  const rb = roadsByLevel(before.roads), ra = roadsByLevel(after.roads);
  const fb = largestFreeRect(view, before.buildings, before.roads);
  const fa = largestFreeRect(view, after.buildings, after.roads);
  const cb = countByCategory(before.buildings), ca = countByCategory(after.buildings);
  const rect = (r: { w: number; h: number }) => t("overview.freeRectValue", { w: r.w, h: r.h });
  return (
    <>
      <h3>{t("overview.title")}</h3>
      <table className="stats-table" data-testid="overview">
        <thead>
          <tr><th></th><th>{t("choose.before")}</th><th>{t("choose.after")}</th></tr>
        </thead>
        <tbody>
          <tr><th scope="row">{t("overview.roads1")}</th><td>{rb.one}</td><td>{ra.one}</td></tr>
          <tr><th scope="row">{t("overview.roads2")}</th><td>{rb.two}</td><td>{ra.two}</td></tr>
          <tr><th scope="row">{t("overview.freeRect")}</th><td>{rect(fb)}</td><td>{rect(fa)}</td></tr>
          <tr><th scope="row" colSpan={3} className="sub-head">{t("overview.buildings")}</th></tr>
          {CATEGORIES.filter((c) => cb[c] || ca[c]).map((c) => (
            <tr key={c}>
              <th scope="row"><span className="swatch" style={{ background: CATEGORY_COLORS[c] }} />{t(`cat.${c}`)}</th>
              <td>{cb[c] ?? 0}</td><td>{ca[c] ?? 0}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
