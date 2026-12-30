import { useEffect, useState } from "react";
import { apiProduction } from "./api";
import { useBonusInputs } from "./stores/cityStore";
import type { BonusInputs, LoadResponse, ProductionOverview } from "./types";

// The map and overview share the original city. Castle previews never overwrite it.
const requests = new WeakMap<LoadResponse | BonusInputs, Promise<ProductionOverview>>();

function request(city: LoadResponse, inputs?: BonusInputs) {
  const key = inputs ?? city;
  let pending = requests.get(key);
  if (!pending) {
    pending = inputs ? apiProduction(city.city_id, undefined, inputs) : apiProduction(city.city_id);
    requests.set(key, pending);
    pending.catch(() => requests.delete(key));  // try again next time
  }
  return pending;
}

/** undefined while loading, null when the statistics are not available. */
export function useProduction(city: LoadResponse | null, castleLevel?: number): ProductionOverview | null | undefined {
  const inputs = useBonusInputs(city);
  const [state, setState] = useState<{ city: LoadResponse; inputs?: BonusInputs; castleLevel?: number; data: ProductionOverview | null }>();
  useEffect(() => {
    if (!city) return;
    let active = true;
    const pending = castleLevel === undefined ? request(city, inputs)
      : inputs ? apiProduction(city.city_id, castleLevel, inputs) : apiProduction(city.city_id, castleLevel);
    pending
      .then((data) => { if (active) setState({ city, inputs, castleLevel, data }); })
      .catch(() => { if (active) setState({ city, inputs, castleLevel, data: null }); });
    return () => { active = false; };
  }, [city, inputs, castleLevel]);
  return state?.city === city && state.inputs === inputs && state.castleLevel === castleLevel ? state?.data : undefined;
}
