import type { CityStats } from "../types";
import { useT } from "../wizardStore";

/** A missing measurement (older session, no free area) has no label. */
export function RoadAccess({ stats }: { stats?: CityStats }) {
  const t = useT();
  const access = stats?.free_access;
  if (!access || !stats?.free_rect) return null;
  const n = access.extra_roads;
  const label = n === null ? t("access.blocked")
    : n === 0 ? t("access.direct")
    : n === 1 ? t("access.one") : t("access.many", { n });
  return <span className="card-fact road-access">{label}</span>;
}
