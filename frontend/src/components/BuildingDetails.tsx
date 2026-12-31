import { isGreatBuilding } from "../edits";
import { BoostSources } from "./BoostSources";
import { GreatBuildingDialog } from "./GreatBuildings";
import { AllyRooms } from "./AllyRooms";
import { useMemo } from "react";
import type { BuildingSummary, BuildingView, GreatBuilding, LoadResponse, ProductionOverview } from "../types";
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
    {production.slice(0, 4).map(([key, base, total]) => {
      const row = data.resources.find(r => r.key === key);
      const applied = row?.boost && data.buildings[id].receives?.includes(row.boost);
      return <div key={key}>
        <StatLabel name={key} label={t("prod." + key)} /> {fmt(base)}
        {total === null ? " → ?" : (applied || total !== base) && ` → ${fmt(total)}`}
        {applied && row.percent !== null && ` (${fmt(row.percent, true)})`}
      </div>;
    })}
    {gives.map(([kind, n]) => <div key={kind}><StatLabel name={"boost." + kind} label={t("details.boostGiven", { what: t("prod.boost." + kind) })} /> {fmt(n, true)}</div>)}
    {more > 0 && <div>{t("details.more", { n: more })}</div>}
  </div>;
}

const missingGB: GreatBuilding = {
  source: "unknown", level: null, max_level: null, effects: [], partial: true,
};

export function greatBuildingFor(city: LoadResponse | null, view: BuildingView, building?: BuildingSummary) {
  if (isGreatBuilding(view) || (building && isGreatBuilding(building))) {
    return city?.great_buildings?.[String(view.id)] ?? missingGB;
  }
}

export function BuildingInspector({ city, view, data, close }: {
  city: LoadResponse; view: BuildingView; data: ProductionOverview | null | undefined; close: () => void;
}) {
  const id = String(view.id);
  const building = city.buildings.find(b => String(b.entity_id) === id);
  const gb = greatBuildingFor(city, view, building);
  if (gb) return <GreatBuildingDialog name={building?.name ?? view.name} gb={gb} close={close} />;
  return <BuildingDetailsDialog city={city} view={view} building={building} data={data} close={close} />;
}

function BuildingDetailsDialog({ city, view, data, building, close }: {
  city: LoadResponse; view: BuildingView; data: ProductionOverview | null | undefined;
  building?: BuildingSummary; close: () => void;
}) {
  const t = useT(), fmt = useNumber(), ref = useModalDialog();
  const id = String(view.id), { name, size } = view;
  const road = t(view.townhall ? "map.townhall" : !view.needs_road ? "map.plain"
    : (view.road_level ?? 1) >= 2 ? "map.twoLane" : "map.needsRoad");
  const names = useMemo(() => new Map(city.buildings.map(b => [String(b.entity_id), b.name])), [city]);
  const main = String(building?.chain_main ?? id);
  const chain = building?.chain_main != null ? names.get(main) : undefined;
  const item = data?.buildings?.[id];
  const seconds = data?.buildings?.[main]?.cycle_seconds;
  const { production, gives, stats } = data ? read(data, id) : { production: [], gives: [], stats: [] };
  const era = item?.era ?? building?.era;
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
      {(data === null || (data && !item?.era)) && <p className="gb-warning">{t(data ? "ea.missingStats" : "prod.unavailable")}</p>}
      {production.length > 0 && <div className="production-summary details-table"><table>
        <thead><tr><th scope="col">{t("details.daily")}</th><th scope="col">{t("details.base")}</th>
          <th scope="col">{t("details.boosted")}</th></tr></thead>
        <tbody>{production.map(([key, base, total]) => <tr key={key}>
          <th scope="row"><StatLabel name={key} label={t("prod." + key)} /></th>
          <td data-label={t("details.base")}>{fmt(base)}</td>
          <td data-label={t("details.boosted")} className="prod-total">{total === null ? "?" : fmt(total)}</td>
        </tr>)}</tbody>
      </table></div>}
      {seconds && production.length > 0 && <p className="gb-meta">{seconds % 86400 === 0
        ? t("prod.days", { days: seconds / 86400 })
        : t(seconds > 86400 ? "prod.long" : "prod.short", { hours: fmt(seconds / 3600) })}</p>}
      {data?.cycles_unknown?.includes(main) && <p className="gb-warning">{t("prod.cycleFallback")}</p>}
      {item?.boost_exempt && <p className="gb-meta">{t("details.exempt")}</p>}
      {data && !!item?.receives?.length && <section className="received-boosts">
        <h4>{t("details.received")}</h4>
        {item.receives.map(kind => {
          const sources = data.sources[kind];
          const rate = data.resources.find(r => r.boost === kind)?.percent;
          if (!sources?.length || rate == null) return null;
          return <details key={kind}>
            <summary>{t("prod.boost." + kind)} <strong>{fmt(rate, true)}</strong></summary>
            <BoostSources sources={sources} names={names} />
          </details>;
        })}
      </section>}
      {unboosted && <p className="gb-warning">{t("prod.noBoosts")}</p>}
      {gives.length > 0 && <h4>{t("details.provided")}</h4>}
      {gives.length > 0 && <ul className="details-stats">
        {gives.map(([kind, n]) => <li key={kind}><div className="gb-value">
          <StatLabel name={"boost." + kind} label={t("details.boostGiven", { what: t("prod.boost." + kind) })} /><strong>{fmt(n, true)}</strong></div></li>)}
      </ul>}
      {stats.length > 0 && <ul className="details-stats">
        {stats.map(([stat, n]) => <li key={stat}><div className="gb-value">
          <StatLabel name={stat} label={t("ea.metric." + stat)} /><strong>{fmt(n, / (Attack|Defense)$/.test(stat))}</strong></div></li>)}
      </ul>}
      <p className="gb-meta">{t("details.note")}</p>
    </dialog>
  );
}
