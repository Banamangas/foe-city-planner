import type { ReactNode } from "react";
import "./statIcon.css";

/** Icons drawn for this app and bundled with it. A name is always shown or read
 *  out next to them; the mode badge and the shape carry the meaning, not the colour. */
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
export function StatIcon({ name }: { name: string }) {
  const { shape, color, badge } = ICONS[name] ?? { shape: "other" };
  return <span className={`stat-icon ${color ?? ""}`} aria-hidden="true">
    <svg viewBox="0 0 24 24">{SHAPES[shape]}</svg>
    {badge && <small>{badge}</small>}
  </span>;
}
