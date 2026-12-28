import type { LayoutChoice, StartFrom } from "../../types";
import { useT } from "../wizardStore";

/** The file holds two different layouts: the player picks the one to start from. */
export function LayoutChoicePanel({
  choice,
  chosen,
  busy,
  onPick,
}: {
  choice: LayoutChoice;
  chosen: StartFrom | null;
  busy: boolean;
  onPick: (from: StartFrom) => void;
}) {
  const t = useT();
  return (
    <div className="layout-choice" role="group" aria-label={t("source.title")}>
      <h3>{t("source.title")}</h3>
      <p>{t("source.intro")}</p>
      <div className="check-actions">
        {(["city", "plan"] as const).map((from) => {
          const { roads, usable } = choice[from];
          return (
            <button key={from} type="button" className={`btn${chosen === from ? " primary" : ""}`}
              aria-pressed={chosen === from} disabled={busy || !usable} onClick={() => onPick(from)}>
              {t(roads === null ? `source.${from}` : `source.${from}Roads`, { n: roads ?? 0 })}
            </button>
          );
        })}
      </div>
      {!choice.plan.usable && <p>{t("source.unusable")}</p>}
    </div>
  );
}
