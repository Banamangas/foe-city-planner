import { useState, type ReactNode } from "react";
import { create } from "zustand";
import { useT } from "../wizard/wizardStore";
import "./statIcon.css";

/** Local vector fallbacks for unavailable images. */
type Icon = { shape: keyof typeof SHAPES; color?: "red" | "blue"; badge?: string };

const SHAPES = {
  bolt: <path d="M13 2 4 14h6l-1 8 9-12h-6z" />,
  pack: <><path d="M3 8l9-5 9 5v9l-9 5-9-5z" /><path className="cut" d="M13 7l-4 6h3l-1 5 5-7h-3z" /></>,
  coin: <><circle cx="12" cy="12" r="9.5" /><circle className="line" cx="12" cy="12" r="5.5" /></>,
  hammer: <path d="M4 3h13l3 4v3h-6v11h-4V10H4z" />,
  medal: <><path d="M6 2h4l2 6 2-6h4l-3 9H9z" /><circle cx="12" cy="16" r="6" /></>,
  crate: <><path d="M3 5h18v15H3z" /><path className="line" d="M3 10h18M3 15h18M9 5v15M15 5v15" /></>,
  gem: <><path d="M7 3h10l5 7-10 12L2 10z" /><path className="line" d="M2 10h20M8 10l4 12 4-12" /></>,
  banner: <path d="M5 2h14v19l-7-5-7 5z" />,
  mask: <><path d="M2 8c6-3 14-3 20 0 0 7-4 10-7 10-2 0-2-2-3-2s-1 2-3 2c-3 0-7-3-7-10z" /><path className="cut" d="M5 11h5l-2 3zM19 11h-5l2 3z" /></>,
  helmet: <><path d="M3 15C3 7 7 3 12 3s9 4 9 12v5h-6v-6H9v6H3z" /></>,
  person: <><circle cx="12" cy="7" r="5" /><path d="M2 22c0-6 4-9 10-9s10 3 10 9z" /></>,
  sword: <path d="M21 2l-1 6-9 9 2 2-2 2-3-3-4 4-2-2 4-4-3-3 2-2 2 2 9-9z" />,
  shield: <path d="M12 2l9 3v7c0 5-4 8-9 10-5-2-9-5-9-10V5z" />,
  flag: <path d="M4 2h3v2h13l-4 5 4 5H7v8H4z" />,
  clock: <><circle cx="12" cy="12" r="10" /><path className="line" d="M12 6v6l4 3" /></>,
  skip: <path d="M3 4l8 8-8 8zM11 4l8 8-8 8zM19 4h3v16h-3z" />,
  other: <circle cx="12" cy="12" r="6" />,
} satisfies Record<string, ReactNode>;

/** Stats shown as one icon in the playstyle summary, in display order. */
export const FAMILIES: Record<string, Icon & { stats: string[] }> = {
  forge_points: { shape: "bolt", stats: ["forge_points"] },
  forgepoint_package: { shape: "pack", stats: ["forgepoint_package"] },
  goods: { shape: "crate", stats: ["goods", "next_age_goods", "prev_age_goods"] },
  special_goods: { shape: "gem", stats: ["special_goods"] },
  guild_goods: { shape: "banner", stats: ["guild_goods"] },
  coins: { shape: "coin", stats: ["coins"] },
  supplies: { shape: "hammer", stats: ["supplies"] },
  medals: { shape: "medal", stats: ["medals"] },
  ...Object.fromEntries(["", "GBG", "GE", "QI"].flatMap((mode) => (["Red", "Blue"] as const).map((army) => {
    const name = [army, mode].filter(Boolean).join(" ");
    return [name, { shape: army === "Red" ? "sword" : "shield", color: army === "Red" ? "red" : "blue",
      badge: mode || undefined, stats: [`${name} Attack`, `${name} Defense`] }];
  }))),
  rogues: { shape: "mask", stats: ["rogues"] },
  units: { shape: "helmet", stats: ["", "next_age_"].flatMap((age) =>
    ["fast", "heavy", "ranged", "artillery", "light"].map((u) => `${age}${u}_units`)) },
  Population: { shape: "person", stats: ["Population"] },
  boosts: { shape: "coin", badge: "%", stats: ["Coin %", "Supplies %", "Medal Boost"] },
  qi_start: { shape: "flag", badge: "QI", stats: ["Coin", "Supplies", "Goods", "Units"].map((k) => `QI ${k} at start`) },
  qi_actions: { shape: "clock", badge: "QI", stats: ["QA per hour", "QA Capacity"] },
  finish_special_production: { shape: "skip", stats: ["finish_special_production"] },
};

const ICONS: Record<string, Icon> = {
  ...Object.fromEntries(Object.values(FAMILIES).flatMap(({ stats, ...icon }) => stats.map((s) => [s, icon]))),
  ...FAMILIES,
  "Coin %": { shape: "coin", badge: "%" }, "Supplies %": { shape: "hammer", badge: "%" },
  "Medal Boost": { shape: "medal", badge: "%" },
  next_age_goods: { shape: "crate", badge: "+1" }, prev_age_goods: { shape: "crate", badge: "−1" },
  goods_current: { shape: "crate" }, goods_next: { shape: "crate", badge: "+1" },
  goods_lower: { shape: "crate", badge: "−1" }, goods_unverified: { shape: "crate", badge: "?" },
};
// Defence of either army reads as a shield, attack as a sword, once shown one by one.
for (const { stats, color } of Object.values(FAMILIES)) {
  if (color) for (const s of stats) ICONS[s] = { ...ICONS[s], shape: s.endsWith("Attack") ? "sword" : "shield" };
}

export const familyOf = (stat: string) =>
  Object.keys(FAMILIES).find((f) => FAMILIES[f].stats.includes(stat)) ?? stat;

/** Decorative: the caller gives the name, as text or as an accessible label. */
function FallbackIcon({ name }: { name: string }) {
  const { shape, color, badge } = ICONS[name] ?? { shape: "other" };
  return <span className={`stat-icon ${color ?? ""}`} aria-hidden="true">
    <svg viewBox="0 0 24 24">{SHAPES[shape]}</svg>
    {badge && <small>{badge}</small>}
  </span>;
}

// PNGs copied from foe-website. Vite resolves a fixed, local set at build
// time. An unknown effect in an upload cannot trigger a remote request.
const images = import.meta.glob<string>("../icons/*.png", { eager: true, import: "default" });
const aliases: Record<string, string> = {
  goods_current: "goods", goods_next: "next_age_goods", goods_lower: "prev_age_goods",
  units: "heavy_units", qi_start: "qi_goods_at_start", qi_actions: "qa_per_hour", boosts: "coin_percent",
  "boost.fp": "fp_boost", "boost.goods": "goods_boost", "boost.guild_goods": "guild_goods_production_percent",
  "boost.special_goods": "special_goods_production_percent", "boost.coins": "coin_percent",
  "boost.supplies": "supplies_percent", "boost.medals": "medal_boost",
};

const combat: Record<string, string> = {
  advanced_tactics: "att_def_boost_attacker_defender",
  military_boost: "att_def_boost_attacker", fierce_resistance: "att_def_boost_defender",
  attack_boost: "att_boost_attacker", attacker_defense_boost: "def_boost_attacker",
  defender_attack_boost: "att_boost_defender", defense_boost: "def_boost_defender",
};
const scopes: Record<string, string> = { all: "", battleground: "_gbg", guild_expedition: "_gex", guild_raids: "_gr" };
const gbKeys: Record<string, string> = {
  happiness: "happy", money: "coins", clan_goods: "guild_goods", clan_goods_extended: "guild_goods_adjacent_era",
  random_goods: "goods", previous_era_goods: "previous_era_good_production", strategy_points: "forgepoints",
  double_collection: "double_collect", totem_drop: "relic_hunt", quest_boost: "scroll", allies_quest_boost: "scroll",
};

export function effectIcon(type: string, target: string | null, multiplier: boolean) {
  if (Object.hasOwn(combat, type) && target && Object.hasOwn(scopes, target)) {
    return combat[type] + scopes[target] + (multiplier ? "_multiplier" : "");
  }
  if (type === "money_boost") return "coin_percent";
  if (type === "supplies_boost") return "supplies_percent";
  return "gb_" + (Object.hasOwn(gbKeys, type) ? gbKeys[type] : type);
}

function imageFor(name: string) {
  const key = aliases[name] ?? name.toLowerCase().replaceAll(" ", "_").replace("%", "percent");
  return images[`../icons/${key}.png`];
}

const saved = () => {
  try { return localStorage.getItem("foeopt.statNames") === "1"; } catch { return false; }
};
export const useStatNames = create<{ show: boolean; toggle: () => void }>((set) => ({
  show: saved(),
  toggle: () => set(({ show }) => {
    try { localStorage.setItem("foeopt.statNames", show ? "0" : "1"); } catch { /* This visit only. */ }
    return { show: !show };
  }),
}));

export function StatNamesToggle() {
  const t = useT();
  const { show, toggle } = useStatNames();
  return <button type="button" className="stat-names" aria-pressed={show} onClick={toggle}>{t("stat.showNames")}</button>;
}

// Only some combinations ship as one PNG. For the others layer the mode
// emblem from the bottom right of a local icon over the unmodified army.
const badges: Record<string, string> = {
  gbg: "att_def_boost_attacker_defender_gbg",
  gex: "att_def_boost_attacker_gex_multiplier",
  gr: "blue_qi_attack",
};

/** Labels stay available on focus and to screen readers, including in icon-only mode. */
export function StatLabel({ name, label, compact }: { name: string; label: string; compact?: boolean }) {
  const show = useStatNames(s => s.show);
  const [failed, setFailed] = useState<string>();
  const exact = imageFor(name);
  const parts = !exact && /^(att_def_boost_(?:attacker_defender|attacker|defender))_(gbg|gex|gr)$/.exec(name);
  const src = parts ? imageFor(parts[1]) : exact;
  const badge = parts && imageFor(badges[parts[2]]);
  if (!src || failed === name || (parts && !badge)) return <span><FallbackIcon name={name} /> {label}</span>;
  return <span className="stat-label" title={label} role="img" aria-label={label}
    tabIndex={show || compact ? undefined : 0}>
    <img alt="" src={src} onError={() => setFailed(name)} />
    {parts && badge && <img className={"combat-badge " + parts[2]} alt="" src={badge} onError={() => setFailed(name)} />}
    {!compact && show && label}
  </span>;
}

/** A preset button already supplies its label. Show both sides of an army family. */
export function StatIcon({ name }: { name: string }) {
  const [failed, setFailed] = useState(false);
  const family = FAMILIES[name];
  const icons = (family?.color ? family.stats : [name]).map(imageFor);
  if (failed || icons.some(src => !src)) return <FallbackIcon name={name} />;
  return <span className="stat-icon" aria-hidden="true">{icons.map(src =>
    <img key={src} alt="" src={src} onError={() => setFailed(true)} />)}</span>;
}
