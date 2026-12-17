import { useEffect, useRef, useState, useCallback } from "react";
import { useCityStore } from "../stores/cityStore";
import { fitTransform, screenToGrid, buildingAt, type Transform } from "../geometry";
import type { BuildingView } from "../types";
import { editedView, toggleRemove } from "../edits";
import { BuildingPicture } from "./BuildingPicture";
import { CATEGORIES, CATEGORY_COLORS, categoryOf, movedIds, roadChanges } from "../overview";

/** Extra map words, by key; the wizard passes its translator, the advanced page uses English. */
export const MAP_TEXT_EN: Record<string, string> = {
  "map.colorBy": "Colours", "map.colorRoad": "Road need", "map.colorType": "Building type",
  "map.showChanges": "Road changes", "map.showMoved": "Moved buildings",
  "map.road": "road", "map.roadRemoved": "road removed", "map.roadAdded": "new road", "map.roadKept": "road kept",
  "map.movedMark": "moved", "map.sameSpot": "same place", "map.twoLane": "needs a two-lane road",
  "map.noRoad": "no road", "map.plain": "no road needed", "map.legend": "Legend",
  "cat.townhall": "Town hall", "cat.great": "Great Buildings", "cat.special": "Special and event",
  "cat.residential": "Residential", "cat.production": "Production", "cat.goods": "Goods",
  "cat.culture": "Culture and decorations", "cat.military": "Military", "cat.other": "Other",
};

type ColorMode = "road" | "type";

const ROAD_KEPT = "#d6d0c2";
const ROAD_ADDED = "#2e9b55";
const ROAD_REMOVED = "#d0392b";
const MOVED_OUTLINE = "#1f4e79";

export type CityMapLabels = {
  current: string; optimized: string; fit: string; townhall: string;
  needsRoad: string; removedClickToKeep: string;
};

const DEFAULT_LABELS: CityMapLabels = {
  current: "Current", optimized: "Optimized", fit: "Fit", townhall: "town hall",
  needsRoad: "needs a road", removedClickToKeep: "removed (click to keep)",
};

export function mapLabels(partial?: Partial<CityMapLabels>): CityMapLabels {
  return { ...DEFAULT_LABELS, ...partial };
}

/** A click on a building toggles its removal only in the editable current view. */
export const clickTogglesRemoval = (editable: boolean, showOpt: boolean): boolean =>
  editable && !showOpt;

export function CityMap({ labels, editable = true, tr }: {
  labels?: Partial<CityMapLabels>; editable?: boolean; tr?: (key: string) => string;
} = {}) {
  const L = mapLabels(labels);
  const T = (k: string) => (tr ? tr(k) : MAP_TEXT_EN[k] ?? k);
  const [colorMode, setColorMode] = useState<ColorMode>("road");
  const [showChanges, setShowChanges] = useState(true);
  const [showMoved, setShowMoved] = useState(false);
  const city = useCityStore((s) => s.city);
  const optimized = useCityStore((s) => s.optimized);
  const viewMode = useCityStore((s) => s.viewMode);
  const setViewMode = useCityStore((s) => s.setViewMode);
  const edits = useCityStore((s) => s.edits);
  const setEdits = useCityStore((s) => s.setEdits);
  const editReport = useCityStore((s) => s.editReport);

  const wrapRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState({ w: 900, h: 640 });
  const [t, setT] = useState<Transform>({ offsetX: 0, offsetY: 0, scale: 1 });
  const [tip, setTip] = useState<{ x: number; y: number; b: BuildingView } | null>(null);
  const drag = useRef<{ x: number; y: number } | null>(null);
  const down = useRef<{ x: number; y: number } | null>(null);

  const view = city?.map_view ?? null;
  const showOpt = viewMode === "optimized" && optimized !== null;
  const summaryById = useCityStore((s) => s.summaryById);
  // The current-city entry of a building (type, road level), also for optimized views.
  const viewById = new Map((view?.buildings ?? []).map((b) => [String(b.id), b]));
  const meta = (b: BuildingView) => viewById.get(String(b.id)) ?? summaryById.get(String(b.id));

  useEffect(() => {
    const wrap = wrapRef.current;
    if (!wrap) return;
    const ro = new ResizeObserver(() => {
      setSize({ w: wrap.clientWidth, h: wrap.clientHeight });
    });
    ro.observe(wrap);
    return () => ro.disconnect();
  }, []);

  const fit = useCallback(() => {
    if (!view) return;
    setT(fitTransform(view, size.w, size.h));
  }, [view, size]);

  useEffect(() => { fit(); }, [fit]);

  useEffect(() => {
    const cv = canvasRef.current;
    if (!cv || !view) return;
    const ctx = cv.getContext("2d")!;
    const p = view.palette;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = p.background;
    ctx.fillRect(0, 0, cv.width, cv.height);
    ctx.setTransform(t.scale, 0, 0, t.scale, t.offsetX, t.offsetY);
    const cell = view.cell;

    ctx.fillStyle = p.region;
    for (const [x, y] of view.region) ctx.fillRect(x, y, cell, cell);

    const shownRoads = showOpt && optimized ? optimized.roads : view.current_roads;
    if (showOpt && optimized && showChanges) {
      const c = roadChanges(view.current_roads, optimized.roads);
      ctx.fillStyle = ROAD_KEPT;
      for (const r of c.kept) ctx.fillRect(r.x, r.y, cell, cell);
      ctx.fillStyle = ROAD_ADDED;
      for (const r of c.added) ctx.fillRect(r.x, r.y, cell, cell);
      // Removed roads sit under the buildings that took their place: drawn last, see below.
    } else {
      ctx.fillStyle = showOpt && optimized ? p.optimized_road : p.current_road;
      for (const r of shownRoads) ctx.fillRect(r.x, r.y, cell, cell);
    }
    // two-lane tile cells (level 2) get an inner outline so they read as such
    ctx.strokeStyle = p.border;
    ctx.lineWidth = Math.max(1, cell / 6);
    for (const r of shownRoads) {
      if (r.level >= 2) ctx.strokeRect(r.x + cell / 4, r.y + cell / 4, cell / 2, cell / 2);
    }

    // Plan E: in the current view, removed buildings (and patches a removed
    // main sends to store) stay visible, faded and hatched; a removed patch's
    // tail is drawn where it slides to, and the cells that free up are hatched.
    const shown = showOpt && optimized
      ? { buildings: optimized.buildings as (BuildingView & { off?: boolean; moved?: boolean })[], freed: [] }
      : editedView(view.buildings, edits, editReport, cell);
    const hatch = (x: number, y: number, w: number, h: number) => {
      ctx.save();
      ctx.beginPath();
      ctx.rect(x, y, w, h);
      ctx.clip();
      ctx.strokeStyle = "#e07a5f";
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let d = -h; d < w; d += cell / 2) {
        ctx.moveTo(x + d, y + h);
        ctx.lineTo(x + d + h, y);
      }
      ctx.stroke();
      ctx.restore();
    };
    for (const [x, y] of shown.freed) hatch(x, y, cell, cell);
    ctx.lineWidth = 1;
    ctx.strokeStyle = p.border;
    for (const b of shown.buildings) {
      ctx.globalAlpha = b.off ? 0.25 : 1;
      ctx.fillStyle = colorMode === "type"
        ? CATEGORY_COLORS[categoryOf(b.cityentity_id ?? meta(b)?.cityentity_id, b.type ?? meta(b)?.type, b.townhall)]
        : b.townhall ? p.townhall : b.needs_road ? p.road_building : p.plain_building;
      ctx.fillRect(b.x, b.y, b.w, b.h);
      ctx.globalAlpha = 1;
      if (b.moved) {
        ctx.save();
        ctx.strokeStyle = "#e07a5f";
        ctx.lineWidth = Math.max(1, cell / 5);
        ctx.strokeRect(b.x, b.y, b.w, b.h);
        ctx.restore();
      } else {
        ctx.strokeRect(b.x, b.y, b.w, b.h);
      }
      if (b.off) hatch(b.x, b.y, b.w, b.h);
    }
    if (showOpt && optimized && showMoved) {
      const moved = movedIds(view.buildings, optimized.buildings);
      ctx.save();
      ctx.strokeStyle = MOVED_OUTLINE;
      ctx.lineWidth = Math.max(1, cell / 4);
      for (const b of optimized.buildings) if (moved.has(String(b.id))) ctx.strokeRect(b.x, b.y, b.w, b.h);
      ctx.restore();
    }
    if (showOpt && optimized && showChanges) {
      // Old road squares, as a red cross, so they read even under a building.
      const c = roadChanges(view.current_roads, optimized.roads);
      ctx.save();
      ctx.strokeStyle = ROAD_REMOVED;
      ctx.lineWidth = Math.max(1, cell / 6);
      ctx.beginPath();
      for (const r of c.removed) {
        const m = cell / 4;
        ctx.moveTo(r.x + m, r.y + m); ctx.lineTo(r.x + cell - m, r.y + cell - m);
        ctx.moveTo(r.x + cell - m, r.y + m); ctx.lineTo(r.x + m, r.y + cell - m);
      }
      ctx.stroke();
      ctx.restore();
    }
  }, [view, t, size, optimized, showOpt, edits, editReport, colorMode, showChanges, showMoved]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const cv = canvasRef.current;
    if (!cv) return;
    const handler = (e: WheelEvent) => {
      e.preventDefault();
      const factor = Math.pow(1.1, -e.deltaY / 100);
      setT((prev) => {
        const scale = Math.max(0.1, Math.min(8, prev.scale * factor));
        const rect = cv.getBoundingClientRect();
        const mx = e.clientX - rect.left, my = e.clientY - rect.top;
        const k = scale / prev.scale;
        return { scale, offsetX: mx - (mx - prev.offsetX) * k, offsetY: my - (my - prev.offsetY) * k };
      });
    };
    cv.addEventListener("wheel", handler, { passive: false });
    return () => cv.removeEventListener("wheel", handler);
  }, []);

  const onMouseDown = (e: React.MouseEvent) => {
    drag.current = { x: e.clientX, y: e.clientY };
    down.current = { x: e.clientX, y: e.clientY };
  };
  // A click (no drag) on a building in the current view toggles its removal.
  const onMouseUp = (e: React.MouseEvent) => {
    drag.current = null;
    const d = down.current;
    down.current = null;
    if (!d || !view || !city || !clickTogglesRemoval(editable, showOpt)) return;
    if (Math.abs(e.clientX - d.x) + Math.abs(e.clientY - d.y) > 4) return;
    const rect = canvasRef.current!.getBoundingClientRect();
    const { gx, gy } = screenToGrid(e.clientX - rect.left, e.clientY - rect.top, t, view.cell, view.origin);
    const b = buildingAt(gx, gy, view.buildings, view.origin, view.cell);
    if (b && b.id !== undefined && !b.townhall) {
      setEdits(toggleRemove(edits, Number(b.id), city.buildings));
    }
  };

  const onMouseMove = (e: React.MouseEvent) => {
    if (drag.current) {
      const dx = e.clientX - drag.current.x, dy = e.clientY - drag.current.y;
      drag.current = { x: e.clientX, y: e.clientY };
      setT((prev) => ({ ...prev, offsetX: prev.offsetX + dx, offsetY: prev.offsetY + dy }));
      setTip(null);
      return;
    }
    if (!view) return;
    const rect = canvasRef.current!.getBoundingClientRect();
    const sx = e.clientX - rect.left, sy = e.clientY - rect.top;
    const { gx, gy } = screenToGrid(sx, sy, t, view.cell, view.origin);
    const buildings = showOpt && optimized ? optimized.buildings : view.buildings;
    const b = buildingAt(gx, gy, buildings, view.origin, view.cell);
    setTip(b ? { x: sx, y: sy, b } : null);
  };

  const movedNow = showOpt && optimized && tip ? movedIds(view?.buildings ?? [], optimized.buildings) : new Set<string>();
  const roadNeed = (b: BuildingView) => {
    if (!b.needs_road) return T("map.plain");
    const lvl = b.road_level ?? (meta(b) as BuildingView | undefined)?.road_level ?? 1;
    return lvl >= 2 ? T("map.twoLane") : L.needsRoad;
  };
  const shownBuildings = showOpt && optimized ? optimized.buildings : view?.buildings ?? [];
  const present = new Set(shownBuildings.map((b) =>
    categoryOf(b.cityentity_id ?? meta(b)?.cityentity_id, b.type ?? meta(b)?.type, b.townhall)));

  return (
    <div className="citymap">
      <div className="citymap-toolbar">
        {optimized && (
          <div className="switch">
            <button className={viewMode === "current" ? "on" : ""}
              onClick={() => setViewMode("current")}>{L.current}</button>
            <button className={viewMode === "optimized" ? "on" : ""}
              onClick={() => setViewMode("optimized")}>{L.optimized}</button>
          </div>
        )}
        <button onClick={fit}>{L.fit}</button>
        <label className="map-opt">
          {T("map.colorBy")}{" "}
          <select value={colorMode} onChange={(e) => setColorMode(e.target.value as ColorMode)}>
            <option value="road">{T("map.colorRoad")}</option>
            <option value="type">{T("map.colorType")}</option>
          </select>
        </label>
        {showOpt && (
          <>
            <label className="map-opt">
              <input type="checkbox" checked={showChanges} onChange={(e) => setShowChanges(e.target.checked)} />
              {" "}{T("map.showChanges")}
            </label>
            <label className="map-opt">
              <input type="checkbox" checked={showMoved} onChange={(e) => setShowMoved(e.target.checked)} />
              {" "}{T("map.showMoved")}
            </label>
          </>
        )}
      </div>
      <div className="citymap-canvas-wrap" ref={wrapRef}>
        <canvas
          ref={canvasRef}
          width={size.w}
          height={size.h}
          onMouseDown={onMouseDown}
          onMouseUp={onMouseUp}
          onMouseLeave={() => { drag.current = null; setTip(null); }}
          onMouseMove={onMouseMove}
        />
        {tip && (
          <div className="citymap-tip" style={{ left: tip.x + 12, top: tip.y + 12 }}>
            <BuildingPicture cityentityId={tip.b.cityentity_id ?? meta(tip.b)?.cityentity_id} size={96} />
            <strong>{tip.b.name}</strong> ({tip.b.size})
            <br />
            {T(`cat.${categoryOf(tip.b.cityentity_id ?? meta(tip.b)?.cityentity_id, tip.b.type ?? meta(tip.b)?.type, tip.b.townhall)}`)}
            {tip.b.townhall ? "" : ` · ${roadNeed(tip.b)}`}
            {showOpt && optimized && tip.b.id !== undefined
              ? ` · ${movedNow.has(String(tip.b.id)) ? T("map.movedMark") : T("map.sameSpot")}` : ""}
            {!showOpt && tip.b.id !== undefined && edits.remove.includes(Number(tip.b.id)) ? ` · ${L.removedClickToKeep}` : ""}
          </div>
        )}
      </div>
      {view && (
        <ul className="map-legend" aria-label={T("map.legend")}>
          {colorMode === "type"
            ? CATEGORIES.filter((c) => present.has(c)).map((c) => (
                <li key={c}><span className="swatch" style={{ background: CATEGORY_COLORS[c] }} />{T(`cat.${c}`)}</li>
              ))
            : (
              <>
                <li><span className="swatch" style={{ background: view.palette.townhall }} />{L.townhall}</li>
                <li><span className="swatch" style={{ background: view.palette.road_building }} />{L.needsRoad}</li>
                <li><span className="swatch" style={{ background: view.palette.plain_building }} />{T("map.plain")}</li>
              </>
            )}
          {showOpt && showChanges ? (
            <>
              <li><span className="swatch" style={{ background: ROAD_KEPT }} />{T("map.roadKept")}</li>
              <li><span className="swatch" style={{ background: ROAD_ADDED }} />{T("map.roadAdded")}</li>
              <li><span className="swatch cross" style={{ color: ROAD_REMOVED }}>×</span>{T("map.roadRemoved")}</li>
            </>
          ) : (
            <li><span className="swatch" style={{ background: showOpt ? view.palette.optimized_road : view.palette.current_road }} />{T("map.road")}</li>
          )}
          {showOpt && showMoved && <li><span className="swatch outline" style={{ borderColor: MOVED_OUTLINE }} />{T("map.movedMark")}</li>}
        </ul>
      )}
    </div>
  );
}
