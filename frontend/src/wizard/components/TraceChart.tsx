import { useEffect, useRef } from "react";
import type { RunTrace } from "../types";
import { stepOf } from "../trace";

/** Best road count over time, as a step line, with a tick where each checklist step starts.
 *  Plain canvas: no chart library, cheap on small laptops. */
export function TraceChart({ trace, elapsed, timeBoxS, startRoads, label }: {
  trace: RunTrace; elapsed: number; timeBoxS: number; startRoads: number | null; label: string;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current;
    if (!cv) return;
    const ctx = cv.getContext?.("2d");
    if (!ctx) return;
    const dpr = window.devicePixelRatio || 1;
    const w = cv.clientWidth || 480, h = cv.clientHeight || 120;
    cv.width = w * dpr; cv.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const pad = { l: 36, r: 8, t: 8, b: 16 };
    const tMax = Math.max(timeBoxS, elapsed, 1);
    const vals = trace.history.map((p) => p[1]);
    if (startRoads !== null) vals.push(startRoads);
    if (!vals.length) return;
    const hi = Math.max(...vals), lo = Math.min(...vals);
    const span = Math.max(1, hi - lo);
    const x = (t: number) => pad.l + ((w - pad.l - pad.r) * t) / tMax;
    const y = (v: number) => pad.t + ((h - pad.t - pad.b) * (hi - v)) / span;
    ctx.font = "11px system-ui, sans-serif";
    ctx.fillStyle = "#666";
    ctx.textAlign = "right";
    ctx.fillText(String(hi), pad.l - 4, pad.t + 9);
    ctx.fillText(String(lo), pad.l - 4, h - pad.b);
    // Ticks where each checklist step starts.
    const seen = new Set<number>();
    ctx.strokeStyle = "#d8d8d0";
    for (const [t, name] of trace.phases) {
      const s = stepOf(name);
      if (s < 0 || seen.has(s)) continue;
      seen.add(s);
      ctx.beginPath(); ctx.moveTo(x(t), pad.t); ctx.lineTo(x(t), h - pad.b); ctx.stroke();
    }
    if (startRoads !== null) {
      ctx.setLineDash([4, 3]); ctx.strokeStyle = "#999";
      ctx.beginPath(); ctx.moveTo(pad.l, y(startRoads)); ctx.lineTo(w - pad.r, y(startRoads)); ctx.stroke();
      ctx.setLineDash([]);
    }
    if (trace.history.length) {
      ctx.strokeStyle = "#2f7d4f"; ctx.lineWidth = 2;
      ctx.beginPath();
      trace.history.forEach(([t, v], i) => {
        if (i === 0) {
          ctx.moveTo(x(t), y(v));
        } else {
          ctx.lineTo(x(t), y(trace.history[i - 1][1]));
          ctx.lineTo(x(t), y(v));
        }
      });
      const last = trace.history[trace.history.length - 1];
      ctx.lineTo(x(Math.max(elapsed, last[0])), y(last[1]));
      ctx.stroke();
      ctx.lineWidth = 1;
    }
  }, [trace, elapsed, timeBoxS, startRoads]);
  return <canvas ref={ref} className="trace-chart" role="img" aria-label={label} />;
}
