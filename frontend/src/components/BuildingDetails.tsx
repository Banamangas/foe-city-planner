import { AllyRooms } from "./AllyRooms";
import { useMemo } from "react";
import type { BuildingSummary, ProductionOverview } from "../types";
import { useT, useWizardStore } from "../wizard/wizardStore";
import { StatLabel } from "./StatIcon";
import { useModalDialog } from "./useModalDialog";
import "./greatBuildings.css";
import "./productionSummary.css";

// Shown with their boost in the production part, not again as plain numbers.
const PRODUCED = new Set(["forge_points", "forgepoint_package", "coins", "supplies", "medals", "goods",
  "next_age_goods", "prev_age_goods", "special_goods", "guild_goods", "Coin %", "Supplies %", "Medal Boost"]);

function useNumber() {
  const lang = useWizardStore((s) => s.lang);
  return useMemo(() => {
    const number = new Intl.NumberFormat(lang, { maximumFractionDigits: 1 });
    const percentage = new Intl.NumberFormat(lang, { style: "percent", maximumFractionDigits: 2 });
    return (n: number, asPercent = false) => asPercent ? percentage.format(n / 100) : number.format(n);
  }, [lang]);
}

function read(data: ProductionOverview, id: string) {
  const item = data.buildings?.[id], stats: [string, number][] = [];
  for (let i = 0; i < (item?.stats?.length ?? 0); i += 2) {
    const name = data.metrics[item!.stats![i]];
    if (!PRODUCED.has(name)) stats.push([name, item!.stats![i + 1]]);
  }
  return { era: item?.era, production: item?.production ?? [], gives: item?.gives ?? [], stats };
}

/** Short lines for the map tooltip. Great Buildings keep their own. */
export function BuildingFacts({ data, id }: { data: ProductionOverview; id: string }) {
  const t = useT(), fmt = useNumber();
  const { era, production, gives, stats } = read(data, id);
  if (!era) return null;
  const more = stats.length + Math.max(0, production.length - 4);
  return <div className="building-facts">
    <div>{t("ea.era." + era)}</div>
    {production.slice(0, 4).map(([key, base, total]) => <div key={key}>
      <StatLabel name={key} label={t("prod." + key)} /> {fmt(base)}{total !== null && total !== base && ` → ${fmt(total)}`}
    </div>)}
    {gives.map(([kind, n]) => <div key={kind}><StatLabel name={"boost." + kind} label={t("details.boostGiven", { what: t("prod.boost." + kind) })} /> {fmt(n, true)}</div>)}
    {more > 0 && <div>{t("details.more", { n: more })}</div>}
  </div>;
}

export function BuildingDetailsDialog({ data, building, id, name, size, road, chain, close }: {
  data: ProductionOverview | null | undefined; id: string; name: string; size: string; road: string;
  building?: BuildingSummary; chain?: string; close: () => void;
}) {
  const t = useT(), fmt = useNumber(), ref = useModalDialog();
  const { era, production, gives, stats } = data ? read(data, id) : { era: undefined, production: [], gives: [], stats: [] };
  const unboosted = production.some(([, , total]) => total === null);
  return (
    <dialog className="gb-dialog" ref={ref} aria-label={name} onCancel={close}>
      <header>
        <div>
          <h3>{name}{!!building?.ally_rooms?.length && <small className="gb-meta"> #{building.entity_id}</small>}</h3>
          <span className="gb-meta">{era ? t("ea.era." + era) : t("ea.missingEra")} · {size} · {road}</span>
        </div>
        <button type="button" onClick={close}>{t("ea.close")}</button>
      </header>
      {!!building?.ally_rooms?.length && <>
        <AllyRooms building={building} />
        <p className="gb-meta">{t("ally.note")}</p>
      </>}
      {chain && <p>{t("ea.chainHead", { name: chain })}</p>}
      {data === undefined && <p>{t("ea.loading")}</p>}
      {(data === null || (data && !era)) && <p className="gb-warning">{t(data ? "ea.missingStats" : "prod.unavailable")}</p>}
      {production.length > 0 && <div className="production-summary details-table"><table>
        <thead><tr><th scope="col">{t("details.daily")}</th><th scope="col">{t("details.base")}</th>
          <th scope="col">{t("details.boosted")}</th></tr></thead>
        <tbody>{production.map(([key, base, total]) => <tr key={key}>
          <th scope="row"><StatLabel name={key} label={t("prod." + key)} /></th>
          <td data-label={t("details.base")}>{fmt(base)}</td>
          <td data-label={t("details.boosted")} className="prod-total">{total === null ? "?" : fmt(total)}</td>
        </tr>)}</tbody>
      </table></div>}
      {unboosted && <p className="gb-warning">{t("prod.noBoosts")}</p>}
      {(gives.length > 0 || stats.length > 0) && <ul className="details-stats">
        {gives.map(([kind, n]) => <li key={kind}><div className="gb-value">
          <StatLabel name={"boost." + kind} label={t("details.boostGiven", { what: t("prod.boost." + kind) })} /><strong>{fmt(n, true)}</strong></div></li>)}
        {stats.map(([stat, n]) => <li key={stat}><div className="gb-value">
          <StatLabel name={stat} label={t("ea.metric." + stat)} /><strong>{fmt(n, / (Attack|Defense)$/.test(stat))}</strong></div></li>)}
      </ul>}
      <p className="gb-meta">{t("details.note")}</p>
    </dialog>
  );
}
