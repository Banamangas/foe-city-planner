import { useBonusInputs } from "../stores/cityStore";
import type { LoadResponse } from "../types";
import { useT } from "../wizard/wizardStore";

export function BonusCoverage({ city, scope }: { city: LoadResponse; scope: "production" | "combat" }) {
  const inputs = useBonusInputs(city);
  const t = useT();
  if (!inputs) return null;
  let entered = 0, missing = 0;
  for (const gb of Object.values(city.great_buildings ?? {})) {
    for (const { gap } of gb.effects) {
      if (gap?.direct !== scope || !gap.key) continue;
      if (inputs.values[gap.key] === undefined) missing++;
      else entered++;
    }
  }
  if (!entered && !missing) return null;
  return <p role="status">{[
    entered && t("gb.included", { n: entered }),
    missing && t("gb.excluded", { n: missing }),
  ].filter(Boolean).join(" · ")}</p>;
}
