import { useMemo, useState } from "react";
import type { GreatBuilding, GreatEffect, LoadResponse } from "../types";
import { useT, useWizardStore } from "../wizard/wizardStore";
import { useCityStore } from "../stores/cityStore";
import { useModalDialog } from "./useModalDialog";
import { effectIcon, StatLabel } from "./StatIcon";
import "./greatBuildings.css";

type T = ReturnType<typeof useT>;

export function levelText(gb: GreatBuilding, t: T) {
  return gb.level === null ? t("gb.noLevel") : t("gb.level", { n: gb.level });
}

type Quantity = (value: number | null, unit: GreatEffect["unit"]) => string;

// Only these powers have verified triggers. Never derive them from the display name.
const powers: Record<string, string> = {
  critical_hit_chance: "gb.critical", all_units_critical_hit_chance: "gb.otherCritical",
  double_collection: "gb.double", guild_raids_double_collection: "gb.quantum",
  first_strike: "gb.first", second_strike: "gb.second",
  spoils_of_war: "gb.spoils", spoils_of_war_enhanced: "gb.spoils",
  diplomatic_gifts: "gb.diplomacy", plunder_repel: "gb.repel",
  helping_hands: "gb.help", helping_hands_boosted: "gb.better",
  algorithmic_core: "gb.core", aid_goods: "gb.aid",
  totem_drop: "gb.relic", mysterious_shards: "gb.shards",
};

function isPower(e: GreatEffect) {
  return e.unit && !e.multiplier && e.category === "passiveBonus" && Object.hasOwn(powers, e.type);
}

function BonusInput({ effect, field, entered }: {
  effect: GreatEffect; field: "amount" | "value"; entered?: number;
}) {
  const t = useT();
  const [text, setText] = useState(String(entered ?? ""));
  const [invalid, setInvalid] = useState(false);
  const percent = (field === "amount" ? effect.amount_unit : effect.unit) === "percent";
  const key = effect.gap?.key;
  const label = t(percent ? "gb.percentField" : "gb.numberField");
  const save = (reset: boolean) => {
    const raw = text.trim().replace(",", ".");
    const n = Number(raw);
    const valid = percent ? /^\d+(?:\.\d+)?$/.test(raw) && n <= (key ? Number.MAX_SAFE_INTEGER : 100)
      : /^\d+$/.test(raw) && Number.isSafeInteger(n);
    if (!reset && !valid) {
      setInvalid(true);
      return;
    }
    useCityStore.setState(s => {
      if (key) {
        if (!s.bonusInputs) return s;
        const values = { ...s.bonusInputs.values };
        if (reset) delete values[key];
        else values[key] = n;
        return { bonusInputs: { ...s.bonusInputs, values } };
      }
      const powerValues = new Map(s.powerValues);
      if (reset) powerValues.delete(effect);
      else powerValues.set(effect, n);
      return { powerValues };
    });
  };
  return <details className="gb-entry">
    <summary>{t("gb.correct")}</summary>
    <p>{key && t("gb.recalculate") + " "}{t("gb.local")}</p>
    <label>{label}
      <input type="text" inputMode={percent ? "decimal" : "numeric"} value={text} aria-invalid={invalid}
        onChange={e => { setText(e.target.value); setInvalid(false); }} />
    </label>
    {invalid && <p role="alert" className="gb-warning">{t(!percent ? "gb.numberError" : key ? "gb.boostError" : "gb.percentError")}</p>}
    <button type="button" onClick={() => save(false)}>{t("gb.apply")}</button>
    {entered !== undefined && <button type="button" onClick={() => save(true)}>{t("gb.clear")}</button>}
  </details>;
}

function Effect({ effect, quantity, t }: { effect: GreatEffect; quantity: Quantity; t: T }) {
  const { type, unit, amount_unit, multiplier, target, category, gap } = effect;
  const entered = useCityStore(s => gap?.key ? s.bonusInputs?.values[gap.key] : s.powerValues.get(effect));
  const supplied = entered ?? gap?.reference ?? null;
  const value = gap?.field === "value" ? supplied : effect.value;
  const amount = gap?.field === "amount" ? supplied : effect.amount;
  const conditional = isPower(effect);
  // Counts appear in the trigger text. Relics and shards report their chance in amount.
  const showAmount = conditional ? amount_unit === "percent" : amount !== null;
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
        {conditional ? t(powers[type], { n: quantity(amount, amount_unit) }) : t(categoryLabel)}
        {!conditional && target && <> · {label("gb.target.", target)}</>}
        {showAmount && <> · {t(amount_unit === "percent" ? "gb.chance" : "gb.amount",
          { n: quantity(amount, amount_unit) })}</>}
        {!unit && <> · {t("gb.unknown")}</>}
      </div>
      {gap && (conditional || gap.direct) && <>
        <p className="gb-origin">{t(entered !== undefined ? "gb.entered" :
          gap.reference !== null ? "gb.reference" : "gb.unreported", {
            field: t(gap.field === "value" ? "gb.mainValue" : amount_unit === "percent" ? "gb.probability" : "gb.count"),
            n: quantity(supplied, gap.field === "value" ? unit : amount_unit),
          })}</p>
        <BonusInput key={entered ?? "empty"} effect={effect} field={gap.field} entered={entered} />
      </>}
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
    return (n, unit) => n === null ? "—" : unit === "percent" ? percent.format(n / 100) : number.format(n);
  }, [lang]);
  const ref = useModalDialog();
  const regular = gb.effects.filter(e => !isPower(e));
  const conditional = gb.effects.filter(isPower);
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
      {regular.length > 0 && <ul>{regular.map((effect, i) =>
        <Effect key={i} effect={effect} quantity={quantity} t={t} />)}</ul>}
      {conditional.length > 0 && <section className="gb-powers">
        <h4>{t("gb.conditional")}</h4>
        <p className="gb-meta">{t("gb.separate")}</p>
        <ul>{conditional.map(effect =>
          <Effect key={effect.type} effect={effect} quantity={quantity} t={t} />)}</ul>
      </section>}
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
