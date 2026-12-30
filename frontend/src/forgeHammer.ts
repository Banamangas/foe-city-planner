import type { BuildingView } from "./types";

// Forge Hammer planner, MapBuilding.setFillColor / setStrokeColor
// https://github.com/outoftheline/forge-hammer/blob/main/planner/mapbuilding.js
export const hammerColors = {
  townhall: { fill: "#ffb300", stroke: "#ffb300" },
  great: { fill: "#e6542f", stroke: "#af3d2b" },
  residential: { fill: "#7abaff", stroke: "#219eff" },
  production: { fill: "#416dff", stroke: "#2732ff" },
  goods: { fill: "#7d2a4d", stroke: "#6a2a3a" },
  military: { fill: "#fff", stroke: "#888" },
  plain: { fill: "#793bc9", stroke: "#3d2783" },
  other: { fill: "#888", stroke: "#888" },
};
export const hammerRoad = "#888";
export const hammerLand = "#fffead"; // planner/draw.js, unlocked expansion

export function hammerCategory(b: Pick<BuildingView, "type" | "townhall" | "needs_road">, type = b.type): keyof typeof hammerColors {
  if (b.townhall || type === "main_building") return "townhall";
  if (!b.needs_road) return "plain";
  switch (type) {
    case "greatbuilding": return "great";
    case "military": case "residential": case "production": case "goods": return type;
    default: return "other";
  }
}
