import { BoostSources } from "./BoostSources";
import { buildingCount } from "./buildingCount";
import { useMemo } from "react";
import type { LoadResponse, ProductionOverview } from "../types";
import { BonusCoverage } from "./BonusCoverage";
import { useProduction } from "../useProduction";
import { StatLabel, StatNamesToggle } from "./StatIcon";
import { useT, useWizardStore } from "../wizard/wizardStore";
import "./productionSummary.css";

/** What the loaded city produces in a day, before and after its boosts. */
export function ProductionSummary({ city }: { city: LoadResponse }) {
  const t = useT();
  const lang = useWizardStore((s) => s.lang);
  const format = useMemo(() => {
    const regular = new Intl.NumberFormat(lang, { maximumFractionDigits: 2 });
    const short = new Intl.NumberFormat(lang, { notation: "compact", maximumFractionDigits: 1 });
    return (n: number) => (Math.abs(n) >= 1e6 ? short : regular).format(n);
  }, [lang]);
  const percent = useMemo(() => new Intl.NumberFormat(lang, { style: "percent", maximumFractionDigits: 2 }), [lang]);
  const data = useProduction(city);
  const byId = useMemo(() => new Map(city.buildings.map((b) => [String(b.entity_id), b.name])), [city]);
  const periods = useMemo(() => {
    const groups = new Map<number, string[]>();
    for (const [id, item] of Object.entries(data?.buildings ?? {})) {
      const seconds = item.cycle_seconds;
      if (!seconds) continue;
      if (!groups.has(seconds)) groups.set(seconds, []);
      groups.get(seconds)!.push(id);
    }
    return [...groups].sort(([a], [b]) => a - b);
  }, [data]);
  /** Names with their number of copies, the most frequent first. */
  const count = (ids: string[]) => {
    const n = new Map<string, number>();
    for (const id of ids) n.set(byId.get(id) ?? id, (n.get(byId.get(id) ?? id) ?? 0) + 1);
    return [...n].sort((a, b) => b[1] - a[1]);
  };

  return (
    <section className="production-summary" aria-label={t("prod.title")}>
      <header><strong>{t("prod.title")}</strong><span>{t("population.estimate")}</span>{data && <StatNamesToggle />}</header>
      {data === undefined && <p>{t("prod.loading")}</p>}
      {data === null && <p>{t("prod.unavailable")}</p>}
      {data && <>
        <BonusCoverage city={city} scope="production" />
        {data.resources.length > 0 && <table>
          <thead><tr>
            <th scope="col">{t("prod.resource")}</th>
            <th scope="col">{t("prod.base")}</th>
            <th scope="col">{t("prod.boost")}</th>
            <th scope="col">{t("prod.great")}</th>
            <th scope="col">{t("prod.total")}</th>
          </tr></thead>
          <tbody>
            {data.resources.map((r) => (
              <tr key={r.key}>
                <th scope="row"><StatLabel name={r.key} label={t(`prod.${r.key}`)} /></th>
                <td data-label={t("prod.base")}>{format(r.base)}</td>
                <td data-label={t("prod.boost")}>
                  {r.percent === null ? "?" : r.boost === null || !r.percent ? "—" : percent.format(r.percent / 100)}
                </td>
                <td data-label={t("prod.great")}>{r.great ? format(r.great) : "—"}</td>
                <td data-label={t("prod.total")} className="prod-total">{r.total === null ? "?" : format(r.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>}
        <BaseBreakdown data={data} format={format} />
        {!!data.goods_by_era?.length && <details>
          <summary>{t("prod.byEra")}</summary>
          <table aria-label={t("prod.byEra")}>
            <thead><tr>
              <th scope="col">{t("prod.rewardEra")}</th>
              <th scope="col">{t("prod.base")}</th>
              <th scope="col">{t("prod.great")}</th>
              <th scope="col">{t("prod.total")}</th>
            </tr></thead>
            <tbody>{data.goods_by_era.map((r) => (
              <tr key={r.key + r.era}>
                <th scope="row">{r.era ? t("ea.era." + r.era) : t("ea.missingEra")}
                  <small>{t("prod." + r.key)}</small>
                </th>
                <td data-label={t("prod.base")}>{format(r.base)}</td>
                <td data-label={t("prod.great")}>{r.great ? format(r.great) : "—"}</td>
                <td data-label={t("prod.total")} className="prod-total">{r.total === null ? "?" : format(r.total)}</td>
              </tr>
            ))}</tbody>
          </table>
        </details>}
        {periods.length > 0 && <details>
          <summary>{t("prod.cycles")}</summary>
          <ul>{periods.map(([seconds, ids]) => <li key={seconds}>
            <strong>{seconds % 86400 === 0
              ? t("prod.days", { days: seconds / 86400 })
              : t(seconds > 86400 ? "prod.long" : "prod.short", { hours: format(seconds / 3600) })}</strong>
            {" · "}{count(ids).map(([name, n]) => buildingCount(name, n)).join(", ")}
          </li>)}</ul>
        </details>}
        {!!data.cycles_unknown?.length && <details>
          <summary className="prod-warning">{t("prod.cycleUnknown", { n: data.cycles_unknown.length })}</summary>
          <p>{t("prod.cycleFallback")}</p>
          <ul>{count(data.cycles_unknown).map(([name, n]) => <li key={name}>{buildingCount(name, n)}</li>)}</ul>
        </details>}
        {data.resources.some((r) => r.percent === null) && <p className="prod-warning">{t("prod.noBoosts")}</p>}
        {Object.keys(data.sources).length > 0 && (
          <details>
            <summary>{t("prod.sources")}</summary>
            {Object.entries(data.sources).map(([kind, list]) => (
              <div key={kind}>
                <StatLabel name={"boost." + kind} label={t(`prod.boost.${kind}`)} />
                <BoostSources sources={list} names={byId} />
              </div>
            ))}
          </details>
        )}
        {data.unknown.length > 0 && (
          <details>
            <summary className="prod-warning">{t("prod.unknown", { n: data.unknown.length })}</summary>
            <p>{t("prod.partial")}</p>
            <ul>{count(data.unknown).map(([name, n]) => <li key={name}>{buildingCount(name, n)}</li>)}</ul>
          </details>
        )}
        <p>{t("prod.note")}</p>
      </>}
    </section>
  );
}

function BaseBreakdown({ data, format }: { data: ProductionOverview; format: (n: number) => string }) {
  const t = useT();
  const split = data.base_breakdown;
  if (!split) return null;
  const rows = data.resources.filter(r => split[r.key]);
  if (!rows.length) return null;
  const known = rows.filter(r => Object.keys(split[r.key]).some(k => k !== "unknown"));
  const unknown = rows.filter(r => split[r.key].unknown != null);
  const linked = known.some(r => split[r.key].linked != null);
  const amount = (n?: number) => n == null ? <span className="no-reward">—</span> : format(n);
  return <details className="base-breakdown">
    <summary>{t("prod.breakdown")}</summary>
    {known.length > 0 && <>
      <p>{t("prod.splitNote")}</p>
      <table aria-label={t("prod.breakdown")}>
        <thead>
          <tr>
            <th scope="col" rowSpan={2}>{t("prod.resource")}</th>
            <th colSpan={2}>{t("prod.regular")}</th>
            <th colSpan={2} className="motivated">{t("prod.motivated")}</th>
            {linked && <th scope="col" rowSpan={2}>{t("prod.linked")}</th>}
          </tr>
          <tr>
            <th scope="col">{t("prod.fixed")}</th><th scope="col">{t("prod.random")}</th>
            <th scope="col" className="motivated">{t("prod.fixed")}</th>
            <th scope="col" className="motivated">{t("prod.random")}</th>
          </tr>
        </thead>
        <tbody>{known.map(({ key }) => {
          const r = split[key];
          return <tr key={key}>
            <th scope="row"><StatLabel name={key} label={t("prod." + key)} /></th>
            <td data-label={t("prod.regular") + " · " + t("prod.fixed")}>{amount(r.fixed)}</td>
            <td data-label={t("prod.regular") + " · " + t("prod.random")}>{amount(r.random)}</td>
            <td data-label={t("prod.motivated") + " · " + t("prod.fixed")} className="motivated">{amount(r.motivated)}</td>
            <td data-label={t("prod.motivated") + " · " + t("prod.random")} className="motivated">{amount(r.motivated_random)}</td>
            {linked && <td data-label={t("prod.linked")}>{amount(r.linked)}</td>}
          </tr>;
        })}</tbody>
      </table>
    </>}
    {unknown.length > 0 && <>
      <p className="prod-warning"><strong>{t("prod.unclassified")}</strong> · {t("prod.splitMissing")}</p>
      <ul>{unknown.map(({ key }) => <li key={key}>{t("prod." + key)} · {amount(split[key].unknown)}</li>)}</ul>
    </>}
  </details>;
}
