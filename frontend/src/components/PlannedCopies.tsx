import "./quantity.css";
import { useState } from "react";
import { copiesLeft, dropAddAt, OLD_MAX_COPIES, parseCount, setCopies } from "../edits";
import { useCityStore } from "../stores/cityStore";
import { useT } from "../wizard/wizardStore";
import { BuildingPicture } from "./BuildingPicture";

/** Most copies of one building this server accepts. */
export const useMaxCopies = () => useCityStore((s) => s.city?.max_add_count ?? OLD_MAX_COPIES);

type Action = { label: string; max: number; run: (n: number) => void };

/** One quantity and what to do with it. A bad quantity changes nothing and says why. */
export function QuantityActions({ name, actions }: { name: string; actions: Action[] }) {
  const t = useT();
  const [text, setText] = useState("1");
  const [error, setError] = useState("");
  return (
    <div className="quantity" role="group" aria-label={name}>
      <input type="number" min={1} step={1} value={text} aria-label={t("qty.for", { name })} aria-invalid={!!error}
        onChange={(e) => { setText(e.target.value); setError(""); }} />
      {actions.map(({ label, max, run }) => (
        <button key={label} type="button" className="btn" disabled={max < 1} onClick={() => {
          const n = parseCount(text, max);
          setError(n === null ? t("qty.error", { n: max }) : "");
          if (n !== null) run(n);
        }}>{label}</button>
      ))}
      {error && <p className="field-error" role="alert">{error}</p>}
    </div>
  );
}

/** The additions of the edit set, one row per building. Shared by both editors. */
export function PlannedCopies() {
  const t = useT();
  const edits = useCityStore((s) => s.edits);
  const setEdits = useCityStore((s) => s.setEdits);
  const summaryById = useCityStore((s) => s.summaryById);
  const max = useMaxCopies();
  if (edits.add.length === 0) return null;
  return (
    <ul className="added-list">
      {edits.add.map((a, i) => {
        const main = a.link_to === undefined ? "" : ` → ${summaryById.get(String(a.link_to))?.name ?? a.link_to}`;
        const name = `${a.label ?? a.name ?? a.cityentity_id}${main}`;
        const left = copiesLeft(edits, a, max);
        return (
          <li key={JSON.stringify([i, a.cityentity_id, a.link_to, a.width, a.length, a.name, a.needs_road, a.road_level])}>
            <div className="added-row">
              <BuildingPicture cityentityId={a.cityentity_id} size={32} />
              <span className="added-name">{name} {a.size && `(${a.size})`} <strong>x{a.count}</strong></span>
              <button type="button" className="link" aria-label={t("qty.clear", { name })}
                title={t("qty.clear", { name })} onClick={() => setEdits(dropAddAt(edits, i))}>✕</button>
            </div>
            <QuantityActions name={name} actions={[
              { label: t("qty.add"), max: left, run: (n) => setEdits(setCopies(edits, i, a.count + n)) },
              { label: t("qty.remove"), max: a.count, run: (n) => setEdits(setCopies(edits, i, a.count - n)) },
              { label: t("qty.set"), max: a.count + left, run: (n) => setEdits(setCopies(edits, i, n)) },
            ]} />
          </li>
        );
      })}
    </ul>
  );
}
