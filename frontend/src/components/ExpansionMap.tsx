import type { LoadResponse } from "../types";
import { useT } from "../wizard/wizardStore";
import "./expansionMap.css";

const KINDS = ["unlocked", "locked", "blocked"] as const;
const path = (plots: [number, number][], inset = 0.06) =>
  plots.map(([x, y]) => `M${x + inset} ${y + inset}h${1 - 2 * inset}v${1 - 2 * inset}h${2 * inset - 1}z`).join("");

/** Which expansions the city has and which are left. For information only. */
export function ExpansionMap({ city }: { city: LoadResponse }) {
  const t = useT();
  const e = city.expansions;
  if (e === undefined) return null;
  return (
    <details className="expansion-map">
      <summary>{t("land.title")} · {e
        ? t("land.count", { n: e.unlocked.length, all: e.unlocked.length + e.locked.length })
        : t("land.unknown")}</summary>
      {!e && <p>{t("land.unknownWhy")}</p>}
      {e && <div className="expansion-body">
        <svg viewBox={`0 0 ${e.width} ${e.height}`} role="img"
          aria-label={t("land.map", { n: e.unlocked.length, left: e.locked.length })}>
          {KINDS.map((k) => <path key={k} className={k} d={path(e[k])} />)}
          <path className="cross" d={e.blocked.map(([x, y]) => `M${x + 0.3} ${y + 0.3}l.4 .4m0 -.4l-.4 .4`).join("")} />
        </svg>
        <div>
          <ul>{KINDS.map((k) => (
            <li key={k}><svg viewBox="0 0 1 1" aria-hidden="true"><path className={k} d={path([[0, 0]])} />
              {k === "blocked" && <path className="cross" d="M.3 .3l.4 .4m0 -.4l-.4 .4" />}</svg>
              {t(`land.${k}`, { n: e[k].length })}</li>
          ))}</ul>
          <p>{t("land.note")}</p>
        </div>
      </div>}
    </details>
  );
}
