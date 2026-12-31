import { buildingCount } from "./buildingCount";
import { useMemo } from "react";
import type { EditReport, LoadResponse } from "../types";
import { useT, useWizardStore } from "../wizard/wizardStore";
import { useCityStore } from "../stores/cityStore";
import { PopulationEditor } from "./PopulationEditor";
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
  const update = useCityStore(s => s.city === city ? s.populationUpdate : null);
  const inputs = (update ?? city).population_inputs;
  const before = plan?.before ?? (update ?? city).population;
  if (!before) return null;

  const custom = report?.added?.filter(b => b.cityentity_id === "custom");
  const manual = inputs?.confirmed_at || custom?.some(b => b.custom_population != null);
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

  const shortfall = hasEdits ? plan?.shortfall : Math.max(0, -(before.free ?? 0));
  const warning = !!shortfall || !!plan?.needs_proof;
  let result = "";
  if (plan?.needs_proof) result = t(inputs?.free != null ? "population.missingChange" : "population.proof");
  else if (shortfall) result = t("population.short", { n: format(shortfall) });
  else if (plan?.after.free === null) result = t("population.unverified");
  else if (plan) result = t("population.after") + " " + format(plan.after.free);

  return (
    <section className="population-summary" aria-label={t("population.title")}>
      <header>
        <strong>{t("population.title")}</strong>
        <span>{t(manual ? "population.manual" : "population.estimate")}</span>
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
      {warning && hasEdits && <p>{t("population.correct")}</p>}
      {plan?.order && plan.order.length > 1 && <PopulationOrder city={city} report={report!} />}
      {plan?.order === null && !warning && plan.after.free !== null && <p>{t("population.noOrder")}</p>}
      {missing.size > 0 && (
        <details>
          <summary>{t("population.unknown", { n: format(missing.size) })}</summary>
          <p>{t("population.partial")}</p>
          <ul>{Array.from(names, ([name, count]) => (
            <li key={name}>{buildingCount(name, count)}</li>
          ))}</ul>
        </details>
      )}
      {!!custom?.length && <p>{t("population.customExport")}</p>}
      {inputs?.confirmed_at && <p>{t(inputs.free === null ? "population.amended" : "population.anchored", {
        time: new Date(inputs.confirmed_at).toLocaleString(lang),
      })}</p>}
      {inputs && <PopulationEditor city={city} inputs={inputs} key={inputs.revision} />}
      <p>{t("population.source")}</p>
    </section>
  );
}

function PopulationOrder({ city, report }: { city: LoadResponse; report: EditReport }) {
  const t = useT();
  const lang = useWizardStore(s => s.lang);
  const fmt = new Intl.NumberFormat(lang, { signDisplay: "always" });
  const byId = new Map([...city.buildings, ...report.added].map(b => [String(b.entity_id), b.name]));
  const steps: { store: boolean; name: string; delta: number; count: number }[] = [];
  for (const move of report.population?.order ?? []) {
    const name = byId.get(move.id) || "#" + move.id;
    const last = steps[steps.length - 1];
    if (last && last.name === name && last.store === move.store && last.delta === move.delta) {
      last.count++;
    } else steps.push({ ...move, name, count: 1 });
  }
  if (steps.length < 2) return null;
  return <details>
    <summary>{t("population.order")}</summary>
    <p>{t("population.orderNote")}</p>
    <ol>{steps.map(({ store, name, count, delta }, i) => <li key={i}>
      {t(store ? "population.store" : "population.place", {
        name: buildingCount(name, count),
        delta: fmt.format(delta * count).replace("-", "−"),
      })}
    </li>)}</ol>
  </details>;
}
