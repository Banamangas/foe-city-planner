import { lazy, Suspense, useState } from "react";
import { useCityStore } from "../stores/cityStore";
import { useT } from "../wizard/wizardStore";
import type { AnalysisState } from "./useAnalysis";

const Analysis = lazy(() => import("./Analysis"));

export function AnalysisButton({ analysis }: { analysis: AnalysisState }) {
  const t = useT();
  const city = useCityStore(s => s.city);
  const [open, setOpen] = useState(false);
  if (!city) return null;
  return <>
    <button className="btn primary" type="button" onClick={() => { analysis.load(); setOpen(true); }} aria-haspopup="dialog">
      {t("ea.open")}
    </button>
    {open && <Suspense fallback={<span role="status">{t("ea.loading")}</span>}>
      <Analysis key={city.city_id} analysis={analysis} close={() => setOpen(false)} />
    </Suspense>}
  </>;
}
