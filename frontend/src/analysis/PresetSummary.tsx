import { useMemo, useState } from "react";
import { FAMILIES, StatIcon, StatNamesToggle, useStatNames, familyOf } from "../components/StatIcon";
import { useT, useWizardStore } from "../wizard/wizardStore";
import { BOOST_OUTPUTS, PERCENT, scoringWeights, influence, LEVELS, type Level, type Snapshot, type Weights } from "./score";
import "./presetSummary.css";

/** What a playstyle rewards, as icons sorted by their weight in the score. */
export function PresetSummary({ data, preset, weights }: { data: Snapshot; preset: string; weights: Weights }) {
  const t = useT();
  const lang = useWizardStore((s) => s.lang);
  const fmt = useMemo(() => new Intl.NumberFormat(lang, { maximumFractionDigits: 3 }).format, [lang]);
  const names = useStatNames(s => s.show);
  const [open, setOpen] = useState<string>();
  const [focus, setFocus] = useState<string>();
  const selected = focus ?? open;
  const groups = useMemo(() => {
    const levels = influence(data, preset, weights);
    const best = new Map<string, Level>();   // a family shows at its strongest stat
    for (const stat of Object.keys(levels)) {
      if (data.boostPeaks && Object.values(PERCENT).includes(stat)) continue;
      const family = familyOf(stat), seen = best.get(family);
      if (!seen || LEVELS.indexOf(levels[stat]) < LEVELS.indexOf(seen)) best.set(family, levels[stat]);
    }
    const order = [...Object.keys(FAMILIES), ...best.keys()];
    return LEVELS.map((level) => [level, [...new Set(order)].filter((f) => best.get(f) === level)] as const)
      .filter(([, families]) => families.length);
  }, [data, preset, weights]);
  const active = scoringWeights(data, weights);
  const title = (f: string) => BOOST_OUTPUTS[f] ? t("details.boostGiven", { what: t("prod." + f) })
    : t(FAMILIES[f] ? `stat.${f}` : `ea.metric.${f}`);
  const exact = (f: string) => {
    const stats = BOOST_OUTPUTS[f] ? [...BOOST_OUTPUTS[f], PERCENT[f]] : FAMILIES[f]?.stats ?? [f];
    return stats.filter(s => data.metrics.includes(s))
      .map(s => `${t("ea.metric." + s)} ${fmt(active[s] ?? 0)}`).join(" · ");
  };

  return (
    <section className="preset-summary" aria-label={t("stat.title")}>
      <div className="preset-head">
        <span>{t(`ea.about.${preset}`)}</span>
        <StatNamesToggle />
      </div>
      <dl>
        {groups.map(([level, families]) => (
          <div key={level} className={level}>
            <dt>{t(`stat.level.${level}`)}</dt>
            <dd>{families.map((f) => (
              <button type="button" key={f} aria-expanded={selected === f} title={`${title(f)}: ${exact(f)}`}
                aria-label={names ? undefined : title(f)} onFocus={() => setFocus(f)} onBlur={() => setFocus(undefined)}
                onClick={() => { setFocus(undefined); setOpen(open === f ? undefined : f); }}>
                <StatIcon name={f} />{names && title(f)}
              </button>
            ))}</dd>
          </div>
        ))}
      </dl>
      <p role="status">{selected && groups.some(([, fs]) => fs.includes(selected))
        ? <><strong>{title(selected)}</strong> · {t("stat.weights")}: {exact(selected)}. {t("stat.scale")}</> : t("stat.boostsNote")}</p>
      {data.missingBoosts && <p>{t("stat.missingBoosts")}</p>}
      {data.partialProduction && <p>{t("stat.partialProduction")}</p>}
    </section>
  );
}
