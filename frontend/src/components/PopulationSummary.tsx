import { useMemo } from "react";
import type { EditReport, LoadResponse } from "../types";
import { useT, useWizardStore } from "../wizard/wizardStore";
import "./populationSummary.css";

type Props = { city: LoadResponse; report?: EditReport | null };

export function PopulationSummary({ city, report }: Props) {
  const t = useT();
  const lang = useWizardStore((s) => s.lang);
  const numbers = useMemo(() => new Intl.NumberFormat(lang), [lang]);
  const format = (n: number | null) => n === null ? "—" : numbers.format(n);
  const plan = report?.population;
  const before = plan?.before ?? city.population;
  if (!before) return null;

  const missing = new Set([...before.unknown, ...(plan?.after.unknown ?? [])]);
  const names = new Map<string, number>();
  if (missing.size) {
    for (const b of [...city.buildings, ...(report?.added ?? [])]) {
      if (!missing.has(String(b.entity_id))) continue;
      const name = b.name || b.cityentity_id || String(b.entity_id);
      names.set(name, (names.get(name) ?? 0) + 1);
    }
  }
  const shortfall = plan ? plan.shortfall : before.free === null ? null : Math.max(0, -before.free);
  const final = plan?.after ?? before;
  const delta = plan?.delta ?? null;
  const rows = plan ? [
    ["before", format(before.free)], ["change", (delta !== null && delta > 0 ? "+" : "") + format(delta)],
    ["after", format(final.free)],
  ] : [
    [missing.size ? "knownProvided" : "provided", format(before.provided)],
    [missing.size ? "knownRequired" : "required", format(before.required)],
    ["free", format(before.free)],
  ];

  return (
    <section className="population-summary" aria-label={t("population.title")}>
      <header>
        <strong>{t("population.title")}</strong>
        <span>{t("population.estimate")}</span>
      </header>
      <dl aria-live="polite" aria-atomic="true">
        {rows.map(([key, value]) => (
          <div key={key}>
            <dt>{t("population." + key)}</dt>
            <dd className={value.startsWith("-") ? "loss" : undefined}>{value}</dd>
          </div>
        ))}
      </dl>
      {shortfall !== null && shortfall > 0 && (
        <p className="population-warning" role="alert">{t("population.short", { n: format(shortfall) })}</p>
      )}
      {missing.size > 0 && (
        <details>
          <summary>{t("population.unknown", { n: format(missing.size) })}</summary>
          <p>{t("population.partial")}</p>
          <ul>{Array.from(names, ([name, count]) => (
            <li key={name}>{name}{count > 1 && " × " + format(count)}</li>
          ))}</ul>
        </details>
      )}
      <p>{t("population.source")}</p>
    </section>
  );
}
