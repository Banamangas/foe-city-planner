import type { RunReport, RunTrace } from "../types";
import { clock, sinceImprovement, summaryLines } from "../trace";
import { useT } from "../wizardStore";
import { TraceChart } from "./TraceChart";

/** Live: the chart, distinct layouts tried and the time since the last gain. */
export function LiveTrace({ trace, elapsed, timeBoxS, startRoads }: {
  trace: RunTrace | null | undefined; elapsed: number; timeBoxS: number; startRoads: number | null;
}) {
  const t = useT();
  if (!trace) return null;
  const since = sinceImprovement(trace, elapsed);
  return (
    <div className="trace-live">
      <TraceChart trace={trace} elapsed={elapsed} timeBoxS={timeBoxS} startRoads={startRoads} label={t("trace.chart")} />
      <ul className="trace-facts">
        {trace.road_layouts != null && <li className="layout-count" data-testid="trace-roads">
          {t("trace.roads", { n: trace.road_layouts })}
        </li>}
        {trace.packing_layouts != null && <li className="layout-count">
          {t("trace.packings", { n: trace.packing_layouts })}
        </li>}
        {since !== null && <li data-testid="trace-since">{t("trace.since", { time: clock(since) })}</li>}
      </ul>
    </div>
  );
}

/** After the run: what each step did, and why the run ended. */
export function RunSummary({ report, open = false }: { report: RunReport; open?: boolean }) {
  const t = useT();
  const lines = summaryLines(report);
  return (
    <details className="trace-summary" open={open}>
      <summary>{t("trace.title")}</summary>
      <TraceChart trace={report.trace} elapsed={report.elapsed} timeBoxS={report.elapsed}
        startRoads={report.startRoads} label={t("trace.chart")} />
      <ul data-testid="trace-summary">
        {lines.map((l, i) => (
          <li key={i}>{t(l.key, { ...l.vars, phase: typeof l.vars.phase === "string" ? t(l.vars.phase) : "" })}</li>
        ))}
      </ul>
    </details>
  );
}
