import { useMemo, useState } from "react";
import type { GreatBuilding, GreatEffect, LoadResponse } from "../types";
import { useT, useWizardStore } from "../wizard/wizardStore";
import { useModalDialog } from "./useModalDialog";
import { effectIcon, StatLabel } from "./StatIcon";
import "./greatBuildings.css";

type T = ReturnType<typeof useT>;

export function levelText(gb: GreatBuilding, t: T) {
  return gb.level === null ? t("gb.noLevel") : t("gb.level", { n: gb.level });
}

type Quantity = (value: number, unit: GreatEffect["unit"]) => string;

function Effect({ effect, quantity, t }: { effect: GreatEffect; quantity: Quantity; t: T }) {
  const { type, value, unit, amount, amount_unit, multiplier, target, category } = effect;
  const label = (key: string, raw: string) => {
    const name = t(key + raw);
    return name === key + raw ? raw : name;
  };
  const categoryLabel = multiplier ? "gb.multiplier" :
    category === "productionBonus" ? "gb.production" : "gb.passive";
  return (
    <li>
      <div className="gb-value">
        <StatLabel name={effectIcon(type, target, multiplier)} label={label("gb.effect.", type)} />
        <strong>{quantity(value, unit)}</strong>
      </div>
      <div className="gb-meta">
        {t(categoryLabel)}
        {target && <> · {label("gb.target.", target)}</>}
        {amount !== null && <> · {t(amount_unit === "percent" ? "gb.chance" : "gb.amount",
          { n: quantity(amount, amount_unit) })}</>}
        {!unit && <> · {t("gb.unknown")}</>}
      </div>
      {type === "critical_hit_chance" && <p>{t("gb.critical")}</p>}
      {type === "all_units_critical_hit_chance" && <p>{t("gb.otherCritical")}</p>}
    </li>
  );
}

export function GreatBuildingDialog({ name, gb, close }: {
  name: string; gb: GreatBuilding; close: () => void;
}) {
  const t = useT();
  const lang = useWizardStore(s => s.lang);
  const quantity = useMemo<Quantity>(() => {
    const number = new Intl.NumberFormat(lang, { maximumFractionDigits: 6 });
    const percent = new Intl.NumberFormat(lang, { style: "percent", maximumFractionDigits: 6 });
    return (n, unit) => unit === "percent" ? percent.format(n / 100) : number.format(n);
  }, [lang]);
  const ref = useModalDialog();
  return (
    <dialog className="gb-dialog" ref={ref} aria-label={name} onCancel={close}>
      <header>
        <div>
          <div className="gb-meta">{t("gb.source")}</div>
          <h3>{name}</h3>
          <strong>{levelText(gb, t)}</strong>
          {gb.max_level !== null && <span className="gb-meta"> · {t("gb.maximum", { n: gb.max_level })}</span>}
        </div>
        <button type="button" onClick={close}>{t("ea.close")}</button>
      </header>
      {gb.partial && <p className="gb-warning">{t("gb.partial")}</p>}
      <ul>{gb.effects.map((effect, i) => <Effect key={i} effect={effect} quantity={quantity} t={t} />)}</ul>
      <p className="gb-meta">{t("gb.note")}</p>
    </dialog>
  );
}

export function GreatBuildings({ city }: { city: LoadResponse }) {
  const t = useT();
  const [selected, select] = useState<string>();
  const records = city.great_buildings;
  if (!records || !Object.keys(records).length) return null;
  const items = city.buildings.filter(b => records[String(b.entity_id)]);
  const active = items.find(b => String(b.entity_id) === selected);
  const missing = items.filter(b => {
    const gb = records[String(b.entity_id)];
    return gb.level === null || gb.partial;
  }).length;
  return (
    <details className="gb-list">
      <summary>
        {t("gb.title", { n: items.length })}
        {missing > 0 && <span className="gb-warning"> · {t("gb.missing", { n: missing })}</span>}
      </summary>
      <p>{t("gb.intro")}</p>
      <div className="gb-grid">
        {items.map(b => {
          const id = String(b.entity_id);
          const gb = records[id];
          return <button type="button" key={id} onClick={() => select(id)} aria-haspopup="dialog">
            <span>{b.name}</span>
            <strong>{levelText(gb, t)}</strong>
            {gb.partial && <small className="gb-warning">{t("gb.incomplete")}</small>}
          </button>;
        })}
      </div>
      {active && <GreatBuildingDialog name={active.name} gb={records[String(active.entity_id)]}
        close={() => select(undefined)} />}
    </details>
  );
}
