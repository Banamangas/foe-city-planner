import { useEffect, useMemo, useState } from "react";
import { apiProduction } from "../api";
import type { LoadResponse, ProductionOverview } from "../types";
import { useT, useWizardStore } from "../wizard/wizardStore";
import "./productionSummary.css";

/** What the loaded city produces in a day, before and after its boosts. */
export function ProductionSummary({ city }: { city: LoadResponse }) {
  const t = useT();
  const lang = useWizardStore((s) => s.lang);
  const format = useMemo(() => {
    const whole = new Intl.NumberFormat(lang, { maximumFractionDigits: 0 });
    const short = new Intl.NumberFormat(lang, { notation: "compact", maximumFractionDigits: 1 });
    return (n: number) => (Math.abs(n) >= 1e6 ? short : whole).format(n);
  }, [lang]);
  const [state, setState] = useState<{ city: LoadResponse; data: ProductionOverview | null }>();

  useEffect(() => {
    let active = true;
    apiProduction(city.city_id)
      .then((data) => { if (active) setState({ city, data }); })
      .catch(() => { if (active) setState({ city, data: null }); });
    return () => { active = false; };
  }, [city]);

  const data = state?.city === city ? state.data : undefined;
  const byId = useMemo(() => new Map(city.buildings.map((b) => [String(b.entity_id), b.name])), [city]);
  /** Names with their number of copies, the most frequent first. */
  const count = (ids: string[]) => {
    const n = new Map<string, number>();
    for (const id of ids) n.set(byId.get(id) ?? id, (n.get(byId.get(id) ?? id) ?? 0) + 1);
    return [...n].sort((a, b) => b[1] - a[1]);
  };

  return (
    <section className="production-summary" aria-label={t("prod.title")}>
      <header><strong>{t("prod.title")}</strong><span>{t("population.estimate")}</span></header>
      {data === undefined && <p>{t("prod.loading")}</p>}
      {data === null && <p>{t("prod.unavailable")}</p>}
      {data && <>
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
                <th scope="row">{t(`prod.${r.key}`)}</th>
                <td data-label={t("prod.base")}>{format(r.base)}</td>
                <td data-label={t("prod.boost")}>
                  {r.percent === null ? "?" : r.boost === null || !r.percent ? "—" : `+${format(r.percent)}%`}
                </td>
                <td data-label={t("prod.great")}>{r.great ? format(r.great) : "—"}</td>
                <td data-label={t("prod.total")} className="prod-total">{r.total === null ? "?" : format(r.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>}
        {data.resources.some((r) => r.percent === null) && <p className="prod-warning">{t("prod.noBoosts")}</p>}
        {Object.keys(data.sources).length > 0 && (
          <details>
            <summary>{t("prod.sources")}</summary>
            {Object.entries(data.sources).map(([kind, list]) => {
              const byName = new Map<string, [number, number]>();
              for (const [id, value] of list) {
                const name = byId.get(id) ?? id, [n, sum] = byName.get(name) ?? [0, 0];
                byName.set(name, [n + 1, sum + value]);
              }
              return <div key={kind}>
                <strong>{t(`prod.boost.${kind}`)}</strong>
                <ul>{[...byName].sort((a, b) => b[1][1] - a[1][1]).map(([name, [n, sum]]) => (
                  <li key={name}>{name}{n > 1 && ` × ${n}`}: +{format(sum)}%</li>
                ))}</ul>
              </div>;
            })}
          </details>
        )}
        {data.unknown.length > 0 && (
          <details>
            <summary className="prod-warning">{t("prod.unknown", { n: data.unknown.length })}</summary>
            <p>{t("prod.partial")}</p>
            <ul>{count(data.unknown).map(([name, n]) => <li key={name}>{name}{n > 1 && ` × ${n}`}</li>)}</ul>
          </details>
        )}
        <p>{t("prod.note")}</p>
      </>}
    </section>
  );
}
