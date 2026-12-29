import type { MapView } from "../types";
import type { CityStats } from "../wizard/types";

/** Use the measured origin too. Two equally large gaps can have different road access. */
export function outlineFreeArea(ctx: CanvasRenderingContext2D, view: MapView,
                                stats: CityStats | undefined, scale: number) {
  if (!stats?.free_access || !stats.free_rect) return;
  const { x, y } = stats.free_access;
  const [w, h] = stats.free_rect;
  const [ox, oy] = view.origin;
  const c = view.cell;
  const left = (x - ox) * c, top = (y - oy) * c;
  ctx.save();
  ctx.fillStyle = "rgba(30, 231, 207, 0.32)";
  ctx.fillRect(left, top, w * c, h * c);
  ctx.strokeStyle = "#67fff4";
  ctx.lineWidth = Math.min(c / 2, 2 / scale);
  const d = ctx.lineWidth / 2;
  ctx.strokeRect(left + d, top + d, w * c - 2 * d, h * c - 2 * d);
  ctx.restore();
}
