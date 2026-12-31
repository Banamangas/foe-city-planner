import { buildingCount } from "./buildingCount";
import { useWizardStore } from "../wizard/wizardStore";

/** Group the same contributors in the city overview and individual building details. */
export function BoostSources({ sources, names }: {
  sources: [string, number][]; names: ReadonlyMap<string, string>;
}) {
  const lang = useWizardStore(s => s.lang);
  const percent = new Intl.NumberFormat(lang, { style: "percent", maximumFractionDigits: 2 });
  const byName = new Map<string, [number, number]>();
  for (const [id, value] of sources) {
    const name = names.get(id) ?? id, [n, sum] = byName.get(name) ?? [0, 0];
    byName.set(name, [n + 1, sum + value]);
  }
  return <ul>{[...byName].sort((a, b) => b[1][1] - a[1][1]).map(([name, [n, sum]]) => (
    <li key={name}>{buildingCount(name, n)}: {percent.format(sum / 100)}</li>
  ))}</ul>;
}
