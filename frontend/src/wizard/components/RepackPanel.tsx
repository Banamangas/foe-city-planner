import type { MapView } from "../../types";
import { leading, useRepackStore } from "../repackStore";
import { progressPct, timeLeft } from "../run";
import { useT } from "../wizardStore";
import { RoadAccess } from "./RoadAccess";
import { LayoutThumb } from "./LayoutThumb";

/** The repack in progress: time left and a live picture of every attempt; afterwards, what it gained. */
export function RepackPanel({ view }: { view: MapView | null }) {
  const t = useT();
  const { jobId, stopping, source, seconds, elapsed, tried, attempts, watch, outcome, stop, setWatch } = useRepackStore();
  const count = tried != null && <span className="layout-count">{t("trace.packings", { n: tried })}</span>;
  if (!jobId || !source) {
    if (!outcome) return null;
    return (
      <p role="status" className="repack-outcome">
        {count && <>{count}<br /></>}
        <span>{outcome.kind === "better"
          ? t("repack.done", {
            bw: outcome.before[0], bh: outcome.before[1], w: outcome.after[0], h: outcome.after[1],
            b: outcome.wasted[0], n: outcome.wasted[1],
          })
          : t(`repack.${outcome.kind}`)}</span>
      </p>
    );
  }
  const best = leading(attempts);
  return (
    <div className="repack-panel">
      <div className="repack-head">
        <strong>{t("repack.running", { n: source.stats.roads, time: timeLeft(elapsed, seconds) })}</strong>
        <button type="button" className="btn" disabled={stopping} onClick={stop}>
          {t(stopping ? "repack.stopping" : "repack.stop")}
        </button>
        <button type="button" className={`btn${watch === "best" ? " on" : ""}`} aria-pressed={watch === "best"}
          onClick={() => setWatch("best")}>
          {t("repack.follow")}
        </button>
      </div>
      <div className="progress-bar"><div className="progress-fill" style={{ width: `${progressPct(elapsed, seconds, false)}%` }} /></div>
      {count}
      <details>
        <summary>{t("repack.attempts")}</summary>
        <div className="layout-cards" role="group" aria-label={t("repack.attempts")}>
          {attempts.map((a) => {
            const on = watch === a.attempt || (watch === "best" && a === best);
            return (
              <button key={a.attempt} type="button" aria-pressed={on} className={`layout-card${on ? " on" : ""}`}
                onClick={() => setWatch(a.attempt)}>
                {view && <LayoutThumb entry={a} view={view} width={96} area={a.stats} />}
                <span className="card-title">{t("repack.attempt", { n: a.attempt + 1 })}</span>
                <span className="card-fact">{t("repack.facts", { w: a.free_rect[0], h: a.free_rect[1], n: a.wasted_cells })}</span>
                <RoadAccess stats={a.stats} />
                {a === best && <span className="card-badge">{t("repack.leading")}</span>}
              </button>
            );
          })}
        </div>
      </details>
    </div>
  );
}
