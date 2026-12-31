import { useEffect, useRef } from "react";
import type { MapView } from "../../types";
import { hammerCategory, hammerColors, hammerLand, hammerRoad } from "../../forgeHammer";
import { outlineFreeArea } from "../../components/freeArea";
import type { CityStats, LayoutEntry } from "../types";

/** A small picture of a layout: the city area, roads and buildings, no labels. */
export function LayoutThumb({ entry, view, width = 132, area }: {
  entry: Pick<LayoutEntry, "roads" | "buildings"> | null;
  view: MapView;
  width?: number;
  area?: CityStats;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current;
    const ctx = cv?.getContext?.("2d");
    if (!cv || !ctx || !view.width || !view.height) return;
    const s = width / view.width;
    const h = Math.max(1, Math.round(view.height * s));
    const dpr = window.devicePixelRatio || 1;
    cv.width = width * dpr; cv.height = h * dpr;
    cv.style.width = `${width}px`; cv.style.height = `${h}px`;
    ctx.setTransform(s * dpr, 0, 0, s * dpr, 0, 0);
    const p = view.palette, cell = view.cell, [ox, oy] = view.origin;
    ctx.fillStyle = p.background;
    ctx.fillRect(0, 0, view.width, view.height);
    ctx.fillStyle = hammerLand;
    for (const [x, y] of view.region) ctx.fillRect(x, y, cell, cell);
    ctx.fillStyle = hammerRoad;
    if (entry) for (const [x, y] of entry.roads) ctx.fillRect((x - ox) * cell, (y - oy) * cell, cell, cell);
    else for (const r of view.current_roads) ctx.fillRect(r.x, r.y, cell, cell);
    if (entry) {
      const byId = new Map(view.buildings.map(b => [String(b.id), b]));
      for (const [id, [x, y, w, l]] of Object.entries(entry.buildings)) {
        const b = byId.get(id);
        ctx.fillStyle = hammerColors[b ? hammerCategory(b) : "other"].fill;
        ctx.fillRect((x - ox) * cell, (y - oy) * cell, w * cell, l * cell);
      }
    } else {
      for (const b of view.buildings) {
        ctx.fillStyle = hammerColors[hammerCategory(b)].fill;
        ctx.fillRect(b.x, b.y, b.w, b.h);
      }
    }
    outlineFreeArea(ctx, view, area, s);
  }, [entry, view, width, area]);
  return <canvas ref={ref} className="layout-thumb" aria-hidden="true" />;
}
