import { useMemo } from "react";
import type { ArmyMode, LoadResponse } from "../types";
import { useProduction } from "../useProduction";
import { useT, useWizardStore } from "../wizard/wizardStore";
import { StatIcon } from "./StatIcon";
import "./productionSummary.css";

export const ARMY_MODES: ArmyMode[] = ["all", "battleground", "guild_expedition", "guild_raids"];
const CHANNELS = ["Red Attack", "Red Defense", "Blue Attack", "Blue Defense"] as const;

/** Army bonuses of the loaded city. Multipliers are listed, never applied. */
export function ArmySummary({ city }: { city: LoadResponse }) {
  const t = useT();
  const lang = useWizardStore((s) => s.lang);
  const percent = useMemo(() => {
    const f = new Intl.NumberFormat(lang, { maximumFractionDigits: 1 });
    return (n: number) => (n ? `+${f.format(n)}%` : "—");
  }, [lang]);
  const army = useProduction(city)?.army;
  if (!army) return null;  // the production card explains missing statistics
  const names = new Map(city.buildings.map((b) => [String(b.entity_id), b.name]));
  return (
    <section className="production-summary" aria-label={t("army.title")}>
      <header><strong>{t("army.title")}</strong><span>{t("population.estimate")}</span></header>
      <table>
        <thead><tr>
          <th scope="col">{t("army.bonus")}</th>
          {ARMY_MODES.map((m) => <th scope="col" key={m}>{t(`army.mode.${m}`)}</th>)}
        </tr></thead>
        <tbody>{CHANNELS.map((c) => (
          <tr key={c}>
            <th scope="row"><StatIcon name={c} /> {t(`army.${c}`)}</th>
            {ARMY_MODES.map((m) => {
              const [own, great] = army.bonuses[m][c];
              return <td key={m} data-label={t(`army.mode.${m}`)}
                title={great ? t("army.split", { own: percent(own), great: percent(great) }) : undefined}>
                {percent(own + great)}</td>;
            })}
          </tr>
        ))}</tbody>
      </table>
      {army.multipliers.length > 0 && (
        <details>
          <summary className="prod-warning">{t("army.multipliers", { n: army.multipliers.length })}</summary>
          <p>{t("army.multipliersNote")}</p>
          <ul>{army.multipliers.map((x, i) => (
            <li key={i}>{names.get(x.entity) ?? x.entity}: {t(`gb.effect.${x.type}`)} · {t(`gb.target.${x.mode}`)} · {percent(x.value)}</li>
          ))}</ul>
        </details>
      )}
      <p>{t("army.note")}</p>
    </section>
  );
}
