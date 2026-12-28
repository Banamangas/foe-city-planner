import { useMemo } from "react";
import type { EditReport, LoadResponse } from "../types";
import { useT, useWizardStore } from "../wizard/wizardStore";
import "./populationSummary.css";

type Props = { city: LoadResponse; hasEdits?: boolean; report?: EditReport | null };

export function PopulationSummary({ city, hasEdits = false, report }: Props) {
  const t = useT();
  const lang = useWizardStore((s) => s.lang);
  const numbers = useMemo(() => new Intl.NumberFormat(lang), [lang]);
  const changes = useMemo(() => new Intl.NumberFormat(lang, { signDisplay: "exceptZero" }), [lang]);
  const format = (n: number | null, signed = false) =>
    n === null ? "—" : (signed ? changes : numbers).format(n).replace("-", "−");
  const plan = hasEdits ? report?.population : undefined;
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
  const rows = hasEdits ? [
    { label: t("population.before"), value: before.free },
    { label: t("population.change"), value: plan?.delta ?? null, signed: true },
    { label: t("population.after"), value: plan?.after.free ?? null },
  ] : [
    { label: missing.size ? t("population.knownProvided") : t("population.provided"), value: before.provided },
    { label: missing.size ? t("population.knownRequired") : t("population.required"), value: before.required },
    { label: t("population.free"), value: before.free },
  ];

  const shortfall = hasEdits ? plan?.shortfall : -(before.free ?? 0);
  const warning = shortfall != null && shortfall > 0;
  let result = "";
  if (warning) result = t("population.short", { n: format(shortfall) });
  else if (plan?.after.free === null) result = t("population.unverified");
  else if (plan) result = t("population.after") + " " + format(plan.after.free);

  return (
    <section className="population-summary" aria-label={t("population.title")}>
      <header>
        <strong>{t("population.title")}</strong>
        <span>{t("population.estimate")}</span>
      </header>
      <dl>
        {rows.map(({ label, value, signed }) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd className={value !== null && value < 0 ? "loss" : undefined}>{format(value, signed)}</dd>
          </div>
        ))}
      </dl>
      <p aria-live="polite" aria-atomic="true" className={hasEdits ? "population-result" : undefined}>
        <span className={warning ? "population-warning" : "population-sr"}>{result}</span>
      </p>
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
