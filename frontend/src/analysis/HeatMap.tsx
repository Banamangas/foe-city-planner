import { Fragment, memo, useMemo, useRef, useState } from "react";
import { dimmed, headColor, linkColor, markerPath, outline } from "./chainMarker";
import { CombatTip } from "../components/BuildingDetails";
import type { MapView, LoadResponse, ProductionOverview } from "../types";
import { useT } from "../wizard/wizardStore";
import { heat, type Metric, type Row } from "./score";

type Props = {
  facts?: ProductionOverview | null; greatBuildings?: LoadResponse["great_buildings"];
  view: MapView; rows: Row[]; selected: Row | undefined; metric: Metric;
  onSelect: (row: Row) => void; fmt: (n: number) => string;
};

const Tiles = memo(function Tiles({ rows, head }: { rows: Row[]; head?: string }) {
  return <>{rows.map(({ building: b, percentile, id, reason, chain }) => <Fragment key={id}>
    <rect data-building={id} x={b.x + 0.9} y={b.y + 0.9}
      width={b.w - 1.8} height={b.h - 1.8} rx={2} fill={heat(percentile)}
      opacity={head !== undefined && chain?.head !== head ? dimmed : 1} />
    {head !== undefined && chain?.head === head && <g pointerEvents="none" fill="none"
      data-chain-role={id === head ? "head" : "link"}>
      <rect x={b.x + 1} y={b.y + 1} width={b.w - 2} height={b.h - 2} rx="2"
        stroke={outline} strokeWidth="3" />
      <rect x={b.x + 1} y={b.y + 1} width={b.w - 2} height={b.h - 2} rx="2"
        stroke={id === head ? headColor : linkColor} strokeWidth="1.5" />
      {id === head && <path d="M0 -1L1 0L0 1L-1 0Z" fill={headColor} stroke={outline} strokeWidth=".25"
        transform={`translate(${b.x + b.w/2} ${b.y + b.h/2}) scale(${Math.min(b.w, b.h) / 4})`} />}
    </g>}
    {reason === "chainLoose" && <path pointerEvents="none" stroke="#fff" fill="none" strokeWidth="2"
      transform={`translate(${b.x + b.w/2} ${b.y + b.h/2}) scale(${Math.min(b.w, b.h)/32}) translate(-12 -12)`}
      d={markerPath} />}
  </Fragment>)}</>;
});

export function HeatMap({ facts, greatBuildings, view, rows, selected, metric, onSelect, fmt }: Props) {
  const t = useT();
  const cell = view.cell;
  const svg = useRef<SVGSVGElement>(null);
  const drag = useRef<{ x: number; y: number; cx: number; cy: number } | null>(null);
  const [hover, setHover] = useState<string>();
  const [camera, setCamera] = useState({ x: view.width / 2, y: view.height / 2, zoom: 1 });
  const w = (view.width + cell * 3) / camera.zoom;
  const h = (view.height + cell * 3) / camera.zoom;
  const ground = useMemo(() => {
    const square = (x: number, y: number) => "M" + x + " " + y + "h" + cell + "v" + cell + "h-" + cell + "Z";
    return <>
      <path d={view.region.map(([x, y]) => square(x, y)).join("")} fill="#30463f" stroke="#253b36" strokeWidth="0.5" />
      <path d={view.current_roads.map(r => square(r.x, r.y)).join("")} fill="#e1e4d7" />
    </>;
  }, [view, cell]);
  const b = selected?.building;
  const center = () => b ? { x: b.x + b.w / 2, y: b.y + b.h / 2 } : { x: view.width / 2, y: view.height / 2 };
  const zoomBy = (factor: number) => {
    const zoom = Math.max(1, Math.min(7, camera.zoom * factor));
    setCamera(zoom === 1 ? { x: view.width / 2, y: view.height / 2, zoom }
      : { ...(camera.zoom === 1 ? center() : camera), zoom });
  };
  const target = (e: React.PointerEvent) => (e.target as SVGElement).dataset.building;
  const tip = hover && rows.find(r => r.id === hover);
  return (
    <div className="ea-map">
      <svg ref={svg} role="img" aria-label={t("ea.map")}
        viewBox={[camera.x - w / 2, camera.y - h / 2, w, h].join(" ")}
        onPointerDown={e => {
          drag.current = { x: e.clientX, y: e.clientY, cx: camera.x, cy: camera.y };
          (e.target as Element).setPointerCapture(e.pointerId);
          setHover(undefined);
        }}
        onPointerMove={e => {
          const start = drag.current;
          if (!start) { setHover(target(e)); return; }
          const scale = svg.current?.getScreenCTM()?.a;
          if (!scale || camera.zoom === 1) return;
          const clamp = (n: number, limit: number) => Math.max(0, Math.min(limit, n));
          setCamera({ zoom: camera.zoom, x: clamp(start.cx + (start.x - e.clientX) / scale, view.width),
            y: clamp(start.cy + (start.y - e.clientY) / scale, view.height) });
        }}
        onPointerUp={e => {
          const start = drag.current;
          drag.current = null;
          if (!start || Math.hypot(e.clientX - start.x, e.clientY - start.y) > 5) return;
          const row = rows.find(r => r.id === target(e));
          if (row) onSelect(row);
        }}
        onPointerCancel={() => { drag.current = null; }} onPointerLeave={() => setHover(undefined)}>
        {ground}
        <Tiles rows={rows} head={selected?.chain?.head} />
        {b && <g pointerEvents="none" fill="none">
          <rect x={b.x} y={b.y} width={b.w} height={b.h} rx="2" stroke="#091f23" strokeWidth="6" />
          <rect x={b.x} y={b.y} width={b.w} height={b.h} rx="2" stroke="white" strokeWidth="3" />
        </g>}
      </svg>
      <div className="ea-zoom">
        <button aria-label={t("ea.zoomIn")} disabled={camera.zoom >= 7} onClick={() => zoomBy(1.5)}>+</button>
        <button aria-label={t("ea.zoomOut")} disabled={camera.zoom <= 1} onClick={() => zoomBy(1 / 1.5)}>−</button>
        <button onClick={() => zoomBy(0)}>{t("map.fit")}</button>
        {b && <button onClick={() => setCamera({ ...center(), zoom: Math.max(camera.zoom, 2.5) })}>{t("ea.locate")}</button>}
      </div>
      {tip && <div className="ea-tip">{tip.building.name} · {tip.chain && <>{t("ea.chain", { n: tip.chain.size })} · </>}
        {tip.stats ? fmt(tip[metric]) : t("ea." + tip.reason)}
        <CombatTip data={facts} id={tip.id} gb={greatBuildings?.[tip.id]} />
        {tip.chain && <div>{t("ea.ownPoints", { points: fmt(tip.chain.ownTotal), area: fmt(tip.chain.ownArea) })}</div>}
      </div>}
    </div>
  );
}
