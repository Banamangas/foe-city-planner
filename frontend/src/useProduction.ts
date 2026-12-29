import { useEffect, useState } from "react";
import { apiProduction } from "./api";
import type { LoadResponse, ProductionOverview } from "./types";

// The map and overview share the original city. Castle previews never overwrite it.
const requests = new WeakMap<LoadResponse, Promise<ProductionOverview>>();

function request(city: LoadResponse) {
  let pending = requests.get(city);
  if (!pending) {
    pending = apiProduction(city.city_id);
    requests.set(city, pending);
    pending.catch(() => requests.delete(city));  // try again next time
  }
  return pending;
}

/** undefined while loading, null when the statistics are not available. */
export function useProduction(city: LoadResponse | null, castleLevel?: number): ProductionOverview | null | undefined {
  const [state, setState] = useState<{ city: LoadResponse; castleLevel?: number; data: ProductionOverview | null }>();
  useEffect(() => {
    if (!city) return;
    let active = true;
    const pending = castleLevel === undefined ? request(city) : apiProduction(city.city_id, castleLevel);
    pending
      .then((data) => { if (active) setState({ city, castleLevel, data }); })
      .catch(() => { if (active) setState({ city, castleLevel, data: null }); });
    return () => { active = false; };
  }, [city, castleLevel]);
  return state?.city === city && state.castleLevel === castleLevel ? state?.data : undefined;
}
