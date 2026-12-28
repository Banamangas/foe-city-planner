import { useEffect, useMemo, useState } from "react";
import { copyGroups, storeCopies, type CopyGroup } from "../bulkRemove";
import { storedWithMain, toggleRemove } from "../edits";
import { useCityStore } from "../stores/cityStore";
import type { LoadResponse } from "../types";
import { useT } from "../wizard/wizardStore";
import { BuildingPicture } from "./BuildingPicture";
import { QuantityActions } from "./PlannedCopies";

/** Opens the dialog. Shared by both editors. */
export function StoreCopiesButton() {
  const t = useT();
  const city = useCityStore((s) => s.city);
  const [open, setOpen] = useState(false);
  return <>
    <button type="button" className="btn" aria-haspopup="dialog" onClick={() => setOpen(true)}>{t("store.open")}</button>
    {open && city && <StoreCopiesDialog city={city} onClose={() => setOpen(false)} />}
  </>;
}

function StoreCopiesDialog({ city, onClose }: { city: LoadResponse; onClose: () => void }) {
  const t = useT();
  const [q, setQ] = useState("");
  const edits = useCityStore((s) => s.edits);
  const report = useCityStore((s) => s.editReport);
  const removed = useMemo(() => new Set(edits.remove), [edits.remove]);
  const automatic = useMemo(() => storedWithMain(city.buildings, edits, report), [city, edits, report]);
  const groups = useMemo(() => copyGroups(city), [city]);
  const shown = groups.filter((g) => g.building.name.toLowerCase().includes(q.trim().toLowerCase()));

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="guide-backdrop" role="dialog" aria-modal="true" aria-label={t("store.title")}>
      <div className="guide-modal add-dialog">
        <h3>{t("store.title")}</h3>
        <p className="private-note">{t("store.intro")}</p>
        <input type="search" autoFocus value={q} placeholder={t("buildings.search")}
          aria-label={t("buildings.search")} onChange={(e) => setQ(e.target.value)} />
        {shown.length === 0 && <p className="private-note">{t("buildings.noneFound")}</p>}
        <ul className="store-list">
          {shown.map((g) => <Group key={g.key} group={g} city={city} automatic={automatic} removed={removed} />)}
        </ul>
        <button type="button" className="btn" onClick={onClose}>{t("buildings.done")}</button>
      </div>
    </div>
  );
}

function Group({ group, city, automatic, removed }: {
  group: CopyGroup; city: LoadResponse; automatic: Set<number>; removed: Set<number>;
}) {
  const t = useT();
  const edits = useCityStore((s) => s.edits);
  const setEdits = useCityStore((s) => s.setEdits);
  const [open, setOpen] = useState(false);
  const { building: b, main, copies } = group;
  const available = { ...group, copies: copies.filter(c => !automatic.has(c.id)) };
  const manual = available.copies.filter(c => removed.has(c.id)).length;
  const locked = copies.length - available.copies.length;
  const stored = manual + locked;
  const eraKey = `ea.era.${b.era}`;
  const era = !b.era ? t("store.eraUnknown") : t(eraKey) === eraKey ? b.era : t(eraKey);
  return (
    <li>
      <div className="added-row">
        <BuildingPicture cityentityId={b.cityentity_id} size={32} />
        <span className="added-name">
          {b.name} ({b.length}x{b.width})
          <small>{era}{main && ` · ${t("store.linked", { main: main.name })}`}</small>
          <small>{t("store.counts", { left: copies.length - stored, stored })}</small>
          {locked > 0 && <small>{t("store.withMain", { n: locked })}</small>}
        </span>
      </div>
      {available.copies.length > 0 && <QuantityActions name={`${b.name}, ${era}`} actions={[
        { label: t("store.store"), max: copies.length - stored, run: (n) => setEdits(storeCopies(edits, available, n, true, city)) },
        { label: t("store.restore"), max: manual, run: (n) => setEdits(storeCopies(edits, available, n, false, city)) },
      ]} />}
      <details open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
        <summary>{t("store.which")}</summary>
        {open && <ul className="store-copies">
          {copies.map((c) => (
            <li key={c.id}><label>
              <input type="checkbox" disabled={automatic.has(c.id)} checked={automatic.has(c.id) || removed.has(c.id)}
                onChange={() => setEdits(toggleRemove(edits, c.id, city.buildings))} />
              {" "}{t("store.position", { column: c.column, row: c.row })}
            </label></li>
          ))}
        </ul>}
      </details>
    </li>
  );
}
