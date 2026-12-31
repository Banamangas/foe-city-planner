import { AllyRooms } from "./AllyRooms";
import { outlineFreeArea } from "./freeArea";
import type { CityStats } from "../wizard/types";
import { useEffect, useRef, useState, useCallback, useMemo } from "react";
import { ScoreControls, ScoreStatus } from "../analysis/ScoreControls";
import type { AnalysisState } from "../analysis/useAnalysis";
import { brokenLink, dimmed, headColor, linkColor, outline } from "../analysis/chainMarker";
import { changeLabel, heat, heatGradient, removalPreview, restorePreview, withRemovals } from "../analysis/score";
import "./scoreMap.css";
import { useCityStore } from "../stores/cityStore";
import { fitTransform, screenToGrid, buildingAt, type Transform } from "../geometry";
import type { BuildingView, GreatBuilding } from "../types";
import { chainRepairs, editedView, isGreatBuilding, toggleRemove } from "../edits";
import { PresetSummary } from "../analysis/PresetSummary";
import { useProduction } from "../useProduction";
import { BuildingDetailsDialog, BuildingFacts } from "./BuildingDetails";
import { GreatBuildingDialog, levelText } from "./GreatBuildings";
import { BuildingPicture } from "./BuildingPicture";
import { hammerCategory, hammerColors, hammerLand, hammerRoad } from "../forgeHammer";
import { CATEGORIES, CATEGORY_COLORS, categoryOf, movedIds, roadChanges } from "../overview";

/** Extra map words, by key; the wizard passes its translator, the advanced page uses English. */
export const MAP_TEXT_EN: Record<string, string> = {
  "gb.level": "Level {n}", "gb.noLevel": "Unknown level", "gb.inspect": "View bonuses",
  "map.keys": "City map. Use the arrow keys to move between buildings and Enter to see their details.",
  "map.click": "Click", "map.clickStore": "Store", "map.clickDetails": "Details",
  "map.colorBy": "Colours", "map.colorRoad": "Road need", "map.colorType": "Building type",
  "map.chainRepair": "{name}: the remaining pieces of this chain will be reconnected when you optimize.",
  "map.chainBroken": "{name}: some pieces of this chain can't be reconnected after this removal.",
  "map.showChanges": "Road changes", "map.showMoved": "Moved buildings",
  "map.road": "road", "map.roadRemoved": "road removed", "map.roadAdded": "new road", "map.roadKept": "road kept",
  "map.movedMark": "moved", "map.sameSpot": "same place", "map.twoLane": "needs a two-lane road",
  "map.noRoad": "no road", "map.plain": "no road needed", "map.legend": "Legend",
  "cat.townhall": "Town hall", "cat.great": "Great Buildings", "cat.special": "Special and event",
  "cat.residential": "Residential", "cat.production": "Production", "cat.goods": "Goods",
  "cat.culture": "Culture and decorations", "cat.military": "Military", "cat.other": "Other",
};

type ColorMode = "hammer" | "road" | "type" | "score";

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

const missingGB: GreatBuilding = {
  source: "unknown", level: null, max_level: null, effects: [], partial: true,
};

/** A click on a building toggles its removal only in the editable current view. */
export const clickTogglesRemoval = (editable: boolean, showOpt: boolean): boolean =>
  editable && !showOpt;

export function CityMap({ labels, editable = true, tr, analysis, freeArea, defaultColor = "road" }: {
  defaultColor?: "hammer" | "road";
  freeArea?: CityStats;
  analysis?: AnalysisState;
  labels?: Partial<CityMapLabels>; editable?: boolean; tr?: (key: string, vars?: Record<string, string | number>) => string;
} = {}) {
  const L = mapLabels(labels);
  const T = (k: string, vars?: Record<string, string | number>) => tr ? tr(k, vars)
    : (MAP_TEXT_EN[k] ?? k).replace(/\{(\w+)\}/g, (m, name) => String(vars?.[name] ?? m));
  const [choice, setColorMode] = useState<ColorMode>(defaultColor);
  const [showChanges, setShowChanges] = useState(defaultColor !== "hammer");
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

  const [inspection, inspect] = useState<string>();
  const [detailsMode, setDetailsMode] = useState(false);
  const facts = useProduction(city);
  useEffect(() => { inspect(undefined); }, [city]);
  const view = city?.map_view ?? null;
  const showOpt = viewMode === "optimized" && optimized !== null;
  const canScore = editable && !showOpt && !!analysis;
  const colorMode = choice === "score" && !canScore ? defaultColor : choice;
  const hammer = colorMode === "hammer";
  const roadColor = hammer ? hammerRoad : showOpt ? view?.palette.optimized_road : view?.palette.current_road;
  const scores = colorMode === "score" ? analysis?.result : undefined;
  const { repairs, lost } = useMemo(() => chainRepairs(edits, editReport), [edits, editReport]);
  // A shortened chain gets its new score and colour right away.
  const scoreById = useMemo(() => scores && withRemovals(scores, scores.metric, edits.remove, lost),
    [scores, edits.remove, lost]);
  const tipScore = tip && scoreById?.get(String(tip.b.id))?.row;
  const focus = tipScore?.chain ? tipScore : undefined;
  const headId = focus?.chain?.head;
  const isRemoved = (id: string | number | undefined) => id !== undefined && edits.remove.includes(Number(id));
  const restoring = isRemoved(tip?.b.id) && !isRemoved(headId);
  const preview = focus && (restoring ? restorePreview(focus) : removalPreview(focus));
  const left = tip && tip.x > size.w / 2;
  const above = tip && tip.y > size.h / 2;
  const summaryById = useCityStore((s) => s.summaryById);
  const greatBuilding = (b: BuildingView) => {
    const id = String(b.id);
    const summary = summaryById.get(id);
    if (isGreatBuilding(b) || (summary && isGreatBuilding(summary))) {
      return city?.great_buildings?.[id] ?? missingGB;
    }
  };
  const tipGB = tip && greatBuilding(tip.b);
  // The current-city entry of a building (type, road level), also for optimized views.
  const viewById = useMemo(() => new Map((view?.buildings ?? []).map(b => [String(b.id), b])), [view]);
  const meta = (b: BuildingView) => viewById.get(String(b.id)) ?? summaryById.get(String(b.id));

  // Reuse the projection while hovering and zooming.
  const shown = useMemo(() => {
    if (showOpt && optimized) return optimized.buildings as (BuildingView & { off?: boolean })[];
    return view ? editedView(view.buildings, edits, editReport) : [];
  }, [showOpt, optimized, view, edits, editReport]);

  // Buildings stay put during edits, so the tooltip can follow a click.
  useEffect(() => { setTip(null); }, [view, optimized, showOpt, colorMode, t]);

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

    ctx.fillStyle = hammer ? hammerLand : p.region;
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
      ctx.fillStyle = roadColor ?? p.current_road;
      for (const r of shownRoads) ctx.fillRect(r.x, r.y, cell, cell);
    }
    // two-lane tile cells (level 2) get an inner outline so they read as such
    ctx.strokeStyle = p.border;
    ctx.lineWidth = Math.max(1, cell / 6);
    for (const r of shownRoads) {
      if (r.level >= 2) ctx.strokeRect(r.x + cell / 4, r.y + cell / 4, cell / 2, cell / 2);
    }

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
    ctx.lineWidth = 1;
    ctx.strokeStyle = p.border;
    for (const b of shown) {
      const score = scoreById?.get(String(b.id));
      const linked = headId !== undefined && score?.row.chain?.head === headId;
      ctx.globalAlpha = b.off ? 0.25 : focus && !linked ? dimmed : 1;
      const paint = hammer && hammerColors[hammerCategory(b, meta(b)?.type ?? b.type)];
      ctx.strokeStyle = paint ? paint.stroke : p.border;
      ctx.fillStyle = paint ? paint.fill : colorMode === "score"
        ? score?.color ?? heat(null)
        : colorMode === "type"
          ? CATEGORY_COLORS[categoryOf(b.cityentity_id ?? meta(b)?.cityentity_id, b.type ?? meta(b)?.type, b.townhall)]
          : b.townhall ? p.townhall : b.needs_road ? p.road_building : p.plain_building;
      ctx.fillRect(b.x, b.y, b.w, b.h);
      ctx.globalAlpha = 1;
      ctx.strokeRect(b.x, b.y, b.w, b.h);
      if (score?.row.reason === "chainLoose") {
        const unit = Math.min(b.w, b.h) / 32;
        ctx.save();
        ctx.lineWidth = 2 * unit;
        ctx.strokeStyle = "#fff";
        ctx.beginPath();
        for (const line of brokenLink) {
          line.forEach(([x, y], i) => {
            const px = b.x + b.w/2 + (x-12)*unit, py = b.y + b.h/2 + (y-12)*unit;
            if (i) ctx.lineTo(px, py);
            else ctx.moveTo(px, py);
          });
        }
        ctx.stroke();
        ctx.restore();
      }
      if (focus && linked && !b.off) {
        const head = String(b.id) === headId;
        const selected = String(b.id) === focus.id;
        const unit = Math.min(b.w, b.h) / 16;
        ctx.save();
        ctx.strokeStyle = outline;
        ctx.lineWidth = (selected ? 3 : 1.5) * unit;
        ctx.strokeRect(b.x + unit, b.y + unit, b.w - 2*unit, b.h - 2*unit);
        ctx.strokeStyle = selected ? "#fff" : head ? headColor : linkColor;
        ctx.lineWidth /= 2;
        ctx.strokeRect(b.x + unit, b.y + unit, b.w - 2*unit, b.h - 2*unit);
        if (head) {
          const x = b.x + b.w / 2, y = b.y + b.h / 2;
          ctx.beginPath();
          ctx.moveTo(x, y - 4*unit);
          ctx.lineTo(x + 4*unit, y);
          ctx.lineTo(x, y + 4*unit);
          ctx.lineTo(x - 4*unit, y);
          ctx.closePath();
          ctx.fillStyle = headColor;
          ctx.fill();
          ctx.strokeStyle = outline;
          ctx.stroke();
        }
        ctx.restore();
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
    if (freeArea) outlineFreeArea(ctx, view, showOpt ? freeArea : city?.stats, t.scale);
  }, [freeArea, city?.stats, view, t, size, optimized, showOpt, shown, scoreById, focus, headId, colorMode, hammer, roadColor, showChanges, showMoved]); // eslint-disable-line react-hooks/exhaustive-deps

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
    const b = buildingAt(gx, gy, shown, view.origin, view.cell);
    if (detailsMode) {
      if (b && b.id !== undefined && viewById.has(String(b.id))) {
        setTip(null);
        inspect(String(b.id));
      }
      return;
    }
    if (b && b.id !== undefined && !b.townhall) {
      if (greatBuilding(b) && !isRemoved(b.id)) {
        setTip(null);
        inspect(String(b.id));
        return;
      }
      const next = toggleRemove(edits, Number(b.id), city.buildings);
      if (next !== edits) setEdits(next);
    }
  };

  // Opening a modal blurs the canvas. Keep the keyboard position separate
  // from its transient tooltip so the next arrow resumes at the same place.
  const cursor = useRef<string | number>();
  useEffect(() => { cursor.current = undefined; }, [view, showOpt, optimized]);
  const order = useMemo(() => [...shown].sort((a, b) => a.y - b.y || a.x - b.x), [shown]);

  // Arrow keys walk through the buildings, Enter opens the details. Never stores one.
  const onKeyDown = (e: React.KeyboardEvent) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (e.key === "Enter" && !showOpt && tip?.b.id !== undefined && viewById.has(String(tip.b.id))) {
      e.preventDefault();  // or the same key press closes the dialog
      cursor.current = tip.b.id;
      inspect(String(tip.b.id));
      setTip(null);
    } else if (step && shown.length) {
      e.preventDefault();
      const selected = tip?.b.id ?? cursor.current;
      const at = selected === undefined ? -1 : order.findIndex(b => b.id === selected);
      const start = at < 0 && step < 0 ? 0 : at;
      const b = order[(start + step + order.length) % order.length];
      cursor.current = b.id;
      setTip({ b, x: (b.x + b.w / 2) * t.scale + t.offsetX, y: (b.y + b.h / 2) * t.scale + t.offsetY });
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
    const b = buildingAt(gx, gy, shown, view.origin, view.cell);
    setTip(b ? { x: sx, y: sy, b } : null);
  };

  const movedNow = showOpt && optimized && tip ? movedIds(view?.buildings ?? [], optimized.buildings) : new Set<string>();
  const roadNeed = (b: BuildingView) => {
    if (!b.needs_road) return T("map.plain");
    const lvl = b.road_level ?? (meta(b) as BuildingView | undefined)?.road_level ?? 1;
    return lvl >= 2 ? T("map.twoLane") : L.needsRoad;
  };
  const hammerLegend = new Set(hammer ? shown.map(b => hammerCategory(b, meta(b)?.type ?? b.type)) : []);
  const present = new Set(colorMode === "type" ? shown.map((b) =>
    categoryOf(b.cityentity_id ?? meta(b)?.cityentity_id, b.type ?? meta(b)?.type, b.townhall)) : []);

  const inspected = inspection === undefined ? undefined : viewById.get(inspection);
  const inspectedGB = inspected && greatBuilding(inspected);
  const inspectedHead = inspection && analysis?.result?.byId.get(inspection)?.row.chain?.head;

  return (
    <div className="citymap">
      {inspectedGB && <GreatBuildingDialog
        name={summaryById.get(inspection!)?.name ?? T("cat.great")} gb={inspectedGB}
        close={() => inspect(undefined)} />}
      {inspected && !inspectedGB && <BuildingDetailsDialog data={facts} id={inspection!} building={summaryById.get(inspection!)}
        name={inspected.name} size={inspected.size} road={inspected.townhall ? L.townhall : roadNeed(inspected)}
        chain={inspectedHead ? viewById.get(inspectedHead)?.name : undefined} close={() => inspect(undefined)} />}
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
        {clickTogglesRemoval(editable, showOpt) && <div className="switch" role="group" aria-label={T("map.click")}>
          <span>{T("map.click")}</span>
          <button type="button" className={detailsMode ? "" : "on"} aria-pressed={!detailsMode}
            onClick={() => setDetailsMode(false)}>{T("map.clickStore")}</button>
          <button type="button" className={detailsMode ? "on" : ""} aria-pressed={detailsMode}
            onClick={() => setDetailsMode(true)}>{T("map.clickDetails")}</button>
        </div>}
        <label className="map-opt">
          {T("map.colorBy")}{" "}
          <select value={colorMode} onChange={e => {
            if (e.target.value === "score") analysis?.load();
            setColorMode(e.target.value as ColorMode);
          }}>
            <option value="hammer">Forge Hammer</option>
            <option value="road">{T("map.colorRoad")}</option>
            <option value="type">{T("map.colorType")}</option>
            {canScore && <option value="score">{T("ea.playstyle")}</option>}
          </select>
        </label>
        {scores && <div className="map-scoring"><ScoreControls scores={scores} /></div>}
        {scores && <PresetSummary data={scores.data} preset={scores.preset} weights={scores.weights} />}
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
      {colorMode === "score" && analysis && !scores && <ScoreStatus analysis={analysis} />}
      {scores?.count === 0 && <div className="score-status" role="status">{T("ea.noneScored")}</div>}
      <div className="citymap-canvas-wrap" ref={wrapRef}>
        <canvas
          ref={canvasRef}
          width={size.w}
          height={size.h}
          tabIndex={0} role="application" aria-label={T("map.keys")}
          onKeyDown={onKeyDown} onBlur={() => setTip(null)}
          onMouseDown={onMouseDown}
          onMouseUp={onMouseUp}
          onMouseLeave={() => { drag.current = null; setTip(null); }}
          onMouseMove={onMouseMove}
        />
        {tip && (
          <div className="citymap-tip" role="status" style={size.w < 480 ? {
            // A narrow map has no room beside the pointer: use the free half.
            left: 4, right: 4, width: "auto", maxWidth: "none", [above ? "top" : "bottom"]: 4,
          } : {
            left: tip.x + (left ? -12 : 12), top: tip.y + (above ? -12 : 12),
            transform: `translate(${left ? "-100%" : "0"}, ${above ? "-100%" : "0"})`,
          }}>
            <BuildingPicture cityentityId={tip.b.cityentity_id ?? meta(tip.b)?.cityentity_id} size={96} />
            <strong>{tip.b.name}</strong> ({tip.b.size})
            <br />
            {T(`cat.${categoryOf(tip.b.cityentity_id ?? meta(tip.b)?.cityentity_id, tip.b.type ?? meta(tip.b)?.type, tip.b.townhall)}`)}
            {tip.b.townhall ? "" : ` · ${roadNeed(tip.b)}`}
            {tipGB && <div>{levelText(tipGB, T)}
              {clickTogglesRemoval(editable, showOpt) && !isRemoved(tip.b.id) && <> · {T("gb.inspect")}</>}</div>}
            <AllyRooms building={summaryById.get(String(tip.b.id))} compact />
            {facts && !tipGB && tip.b.id !== undefined && <BuildingFacts data={facts} id={String(tip.b.id)} />}
            {scores && analysis && <div className="map-score">
              <span className="swatch" style={{ background: heat(tipScore?.percentile ?? null) }} />
              {tipScore && tipScore.percentile !== null
                ? <>{T("ea." + scores.metric)} <strong>{analysis.fmt(tipScore[scores.metric])}</strong>
                    {" · "}{T("ea.rank", { n: Math.round(tipScore.percentile) })}</>
                : T("ea." + (tipScore?.reason ?? "unrated"))}
              {tipScore?.chain && <div>
                {tipScore.chain.size > 1 && <>{T("ea.chain", { n: tipScore.chain.size })} · </>}{T("ea.ownPoints", {
                  points: analysis.fmt(tipScore.chain.ownTotal), area: analysis.fmt(tipScore.chain.ownArea),
                })}
                <br />
                {T("ea.chainHead", { name: scores.byId.get(tipScore.chain.head)?.row.building.name ?? "—" })}
                <br />
                {preview ? T(restoring ? "ea.restoreImpact" : "ea.linkImpact", {
                  before: analysis.fmt(tipScore.efficiency), after: analysis.fmt(preview.efficiency),
                  change: changeLabel(tipScore.efficiency, preview.efficiency, analysis.fmt, true),
                }) : tipScore.chain.size > 1 && T("ea.headImpact")}
              </div>}
            </div>}
            {showOpt && optimized && tip.b.id !== undefined
              ? ` · ${movedNow.has(String(tip.b.id)) ? T("map.movedMark") : T("map.sameSpot")}` : ""}
            {!showOpt && !detailsMode && isRemoved(tip.b.id) ? ` · ${L.removedClickToKeep}` : ""}
          </div>
        )}
      </div>
      {view && (
        <ul className="map-legend" aria-label={T("map.legend")}>
          {colorMode === "score" ? (
            <>
              <li>{T("ea.low")}<span className="map-gradient" style={{ background: heatGradient }} />{T("ea.high")}</li>
              <li><span className="swatch" style={{ background: heat(null) }} />{T("ea.unrated")}</li>
            </>
          ) : hammer ? [...hammerLegend].map(c => (
            <li key={c}><span className="swatch" style={{ background: hammerColors[c].fill, borderColor: hammerColors[c].stroke }} />
              {T(c === "plain" ? "map.plain" : `cat.${c}`)}</li>
          )) : colorMode === "type"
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
            <li><span className="swatch" style={{ background: roadColor }} />{T("map.road")}</li>
          )}
          {showOpt && showMoved && <li><span className="swatch outline" style={{ borderColor: MOVED_OUTLINE }} />{T("map.movedMark")}</li>}
        </ul>
      )}
      {editable && !showOpt && repairs.map(({ main, name, ok }) => (
        <p className="map-note" role="status" key={main}>
          {T(ok ? "map.chainRepair" : "map.chainBroken", { name })}
        </p>
      ))}
    </div>
  );
}
