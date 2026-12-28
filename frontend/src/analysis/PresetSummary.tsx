import { useMemo, useState } from "react";
import { FAMILIES, StatIcon, familyOf } from "../components/StatIcon";
import { useT, useWizardStore } from "../wizard/wizardStore";
import { influence, LEVELS, type Level, type Snapshot, type Weights } from "./score";
import "./presetSummary.css";

const storageKey = "foeopt.statNames";
const savedNames = () => { try { return localStorage.getItem(storageKey) === "1"; } catch { return false; } };

/** What a playstyle rewards, as icons sorted by their weight in the score. */
export function PresetSummary({ data, preset, weights }: { data: Snapshot; preset: string; weights: Weights }) {
  const t = useT();
  const lang = useWizardStore((s) => s.lang);
  const fmt = useMemo(() => new Intl.NumberFormat(lang, { maximumFractionDigits: 3 }).format, [lang]);
  const [names, setNames] = useState(savedNames);
  const [open, setOpen] = useState<string>();
  const groups = useMemo(() => {
    const levels = influence(data, preset, weights);
    const best = new Map<string, Level>();   // a family shows at its strongest stat
    for (const stat of data.metrics) {
      const family = familyOf(stat), seen = best.get(family);
      if (!seen || LEVELS.indexOf(levels[stat]) < LEVELS.indexOf(seen)) best.set(family, levels[stat]);
    }
    const order = [...Object.keys(FAMILIES), ...best.keys()];
    return LEVELS.map((level) => [level, [...new Set(order)].filter((f) => best.get(f) === level)] as const)
      .filter(([, families]) => families.length);
  }, [data, preset, weights]);
  const title = (f: string) => t(FAMILIES[f] ? `stat.${f}` : `ea.metric.${f}`);
  const exact = (f: string) => (FAMILIES[f]?.stats ?? [f]).filter((s) => data.metrics.includes(s))
    .map((s) => `${t("ea.metric." + s)} ${fmt(weights[s] ?? 0)}`).join(" · ");

  return (
    <section className="preset-summary" aria-label={t("stat.title")}>
      <div className="preset-head">
        <span>{t(`ea.about.${preset}`)}</span>
        <button type="button" aria-pressed={names} onClick={() => {
          setNames(!names);
          try { localStorage.setItem(storageKey, names ? "0" : "1"); } catch { /* This visit only. */ }
        }}>{t("stat.showNames")}</button>
      </div>
      <dl>
        {groups.map(([level, families]) => (
          <div key={level} className={level}>
            <dt>{t(`stat.level.${level}`)}</dt>
            <dd>{families.map((f) => (
              <button type="button" key={f} aria-expanded={open === f} title={`${title(f)}: ${exact(f)}`}
                aria-label={names ? undefined : title(f)} onClick={() => setOpen(open === f ? undefined : f)}>
                <StatIcon name={f} />{names && title(f)}
              </button>
            ))}</dd>
          </div>
        ))}
      </dl>
      <p role="status">{open && groups.some(([, fs]) => fs.includes(open))
        ? <><strong>{title(open)}</strong> · {t("stat.weights")}: {exact(open)}</> : t("stat.boostsNote")}</p>
    </section>
  );
}
