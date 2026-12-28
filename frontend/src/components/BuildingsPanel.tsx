import { useMemo, useState } from "react";
import { useCityStore } from "../stores/cityStore";
import { copyIndex, isGreatBuilding, setRemoved, storedWithMain, toggleRemove } from "../edits";

type Filter = "all" | "road" | "plain" | "townhall" | "removed";

export function BuildingsPanel() {
  const city = useCityStore((s) => s.city);
  const edits = useCityStore((s) => s.edits);
  const setEdits = useCityStore((s) => s.setEdits);
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const removed = useMemo(() => new Set(edits.remove), [edits]);

  const report = useCityStore((s) => s.editReport);
  const automatic = useMemo(() => storedWithMain(city?.buildings ?? [], edits, report), [city, edits, report]);
  const groups = useMemo(() => copyIndex((city?.buildings ?? [])
    .filter(b => !automatic.has(Number(b.entity_id)))), [city, automatic]);
  const allRemoved = useMemo(() => {
    const all = new Set<number[]>();
    for (const ids of new Set(groups.values())) {
      if (ids.length > 1 && ids.every(id => removed.has(id))) all.add(ids);
    }
    return all;
  }, [groups, removed]);

  const rows = useMemo(() => {
    const all = city?.buildings ?? [];
    const ql = q.toLowerCase();
    return all.filter((b) => {
      if (ql && !b.name.toLowerCase().includes(ql)) return false;
      if (filter === "road") return b.needs_road && !b.is_townhall;
      if (filter === "plain") return !b.needs_road && !b.is_townhall;
      if (filter === "townhall") return b.is_townhall;
      if (filter === "removed") return removed.has(Number(b.entity_id)) || automatic.has(Number(b.entity_id));
      return true;
    });
  }, [city, q, filter, removed, automatic]);

  if (!city) return null;
  const roadCount = city.buildings.filter((b) => b.needs_road && !b.is_townhall).length;

  return (
    <div className="panel">
      <h3>Buildings ({city.buildings.length} · {roadCount} road-needing)</h3>
      <div className="row">
        <input placeholder="search…" value={q} onChange={(e) => setQ(e.target.value)} />
        <select value={filter} onChange={(e) => setFilter(e.target.value as Filter)}>
          <option value="all">all</option>
          <option value="road">road-needing</option>
          <option value="plain">plain</option>
          <option value="townhall">townhall</option>
          <option value="removed">removed</option>
        </select>
      </div>
      <div className="btable">
        {rows.map((b, i) => {
          const id = Number(b.entity_id);
          const off = removed.has(id) || automatic.has(id);
          const same = groups.get(id) ?? [];
          const allOff = allRemoved.has(same);
          return (
            <div className={off ? "brow removed" : "brow"} key={`${b.entity_id}-${i}`}>
              <span className="bname" title={b.cityentity_id}>
                {b.name}{b.chain_id ? (b.is_chain_head ? " ⛓" : " ·⛓") : ""}
              </span>
              <span className="bsize">{b.length}×{b.width}</span>
              <span className="btype">{b.is_townhall ? "townhall" : b.needs_road ? "road" : "plain"}</span>
              {automatic.has(id) && <span className="btype">with main</span>}
              {!automatic.has(id) && !b.is_townhall && (off || !isGreatBuilding(b)) && (
                <>
                  <button className="mini" title={off ? "keep this building" : "remove this building"}
                    onClick={() => setEdits(toggleRemove(edits, id, city.buildings))}>
                    {off ? "keep" : "remove"}
                  </button>
                  {same.length > 1 && (
                    <button className="mini" title={`${allOff ? "keep" : "remove"} all ${same.length} of this type${b.era ? " · " + b.era : ""}${b.chain_main != null ? " · #" + b.chain_main : ""}`}
                      onClick={() => setEdits(setRemoved(edits, same, !allOff, city.buildings))}>
                      {allOff ? "keep" : "remove"} all {same.length}
                    </button>
                  )}
                </>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
