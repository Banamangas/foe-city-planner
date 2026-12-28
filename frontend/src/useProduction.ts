import { useEffect, useState } from "react";
import { apiProduction } from "./api";
import type { LoadResponse, ProductionOverview } from "./types";

// One request per loaded city, shared by the overview and the map.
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
export function useProduction(city: LoadResponse | null): ProductionOverview | null | undefined {
  const [state, setState] = useState<{ city: LoadResponse; data: ProductionOverview | null }>();
  useEffect(() => {
    if (!city) return;
    let active = true;
    request(city)
      .then((data) => { if (active) setState({ city, data }); })
      .catch(() => { if (active) setState({ city, data: null }); });
    return () => { active = false; };
  }, [city]);
  return state?.city === city ? state?.data : undefined;
}
