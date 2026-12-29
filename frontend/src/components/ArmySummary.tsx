import { useMemo, useState } from "react";
import type { ArmyMode, LoadResponse } from "../types";
import { useProduction } from "../useProduction";
import { useT, useWizardStore } from "../wizard/wizardStore";
import { StatLabel, effectIcon } from "./StatIcon";
import "./productionSummary.css";

export const ARMY_MODES: ArmyMode[] = ["all", "battleground", "guild_expedition", "guild_raids"];
const CHANNELS = ["Red Attack", "Red Defense", "Blue Attack", "Blue Defense"] as const;

export function ArmySummary({ city }: { city: LoadResponse }) {
  const t = useT();
  const lang = useWizardStore((s) => s.lang);
  const [raw, setRaw] = useState(false);
  const percent = useMemo(() => {
    const f = new Intl.NumberFormat(lang, { style: "percent", maximumFractionDigits: 2 });
    return (n: number) => (n ? f.format(n / 100) : "—");
  }, [lang]);
  const army = useProduction(city)?.army;
  if (!army) return null;
  const names = new Map(city.buildings.map((b) => [String(b.entity_id), b.name]));
  return (
    <section className="production-summary" aria-label={t("army.title")}>
      <header>
        <strong>{t("army.title")}</strong><span>{t("population.estimate")}</span>
        <button type="button" className="stat-names" aria-pressed={raw} onClick={() => setRaw(!raw)}>
          {t("army.raw")}
        </button>
      </header>
      <table>
        <thead><tr>
          <th scope="col">{t("army.bonus")}</th>
          {ARMY_MODES.map((m) => <th scope="col" key={m} title={m === "all" ? undefined : t(`gb.target.${m}`)}>{t(`army.mode.${m}`)}</th>)}
        </tr></thead>
        <tbody>{CHANNELS.map((c) => (
          <tr key={c}>
            <th scope="row"><StatLabel name={c} label={t(`army.${c}`)} /></th>
            {ARMY_MODES.map((m) => {
              const [own, great] = army.bonuses[m][c];
              return <td key={m} data-label={t(`army.mode.${m}`)}
                title={raw ? t("army.split", { own: percent(own), great: percent(great) }) : undefined}>
                {percent(raw ? own + great : army.totals[m][c])}</td>;
            })}
          </tr>
        ))}</tbody>
      </table>
      <p>{t(raw ? "army.rawNote" : "army.note")}</p>
      {army.multipliers.length > 0 && (
        <details>
          <summary>{t("army.multipliers", { n: army.multipliers.length })}</summary>
          <p>{t("army.multipliersNote")}</p>
          <ul>{army.multipliers.map((x, i) => (
            <li key={i}>{names.get(x.entity) ?? x.entity} ·{" "}
              <StatLabel name={effectIcon(x.type, x.mode, true)} label={t(`gb.effect.${x.type}`)} />
              {" · "}{t(`gb.target.${x.mode}`)} · {percent(x.value)}</li>
          ))}</ul>
        </details>
      )}
    </section>
  );
}
