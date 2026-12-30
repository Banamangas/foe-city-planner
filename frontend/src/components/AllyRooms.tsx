import { useState } from "react";
import type { AllyRoom, BuildingSummary, LoadResponse } from "../types";
import { useCityStore, type RoomStatus } from "../stores/cityStore";
import { useT } from "../wizard/wizardStore";
import "./productionSummary.css";

type T = ReturnType<typeof useT>;
const statuses = ["unknown", "empty", "occupied"] as const;

function describe(room: AllyRoom, t: T) {
  const name = (key: string, value: string | null) => {
    if (!value) return t("ally." + key + ".unknown");
    const id = "ally." + key + "." + value;
    const label = t(id);
    return label === id ? value : label;
  };
  return name("role", room.role) + " · " + name("rarity", room.rarity);
}

/** The export identifies the host, never its occupant. Notes live only in this upload. */
export function AllyRooms({ building, compact = false }: { building?: BuildingSummary; compact?: boolean }) {
  const t = useT();
  const notes = useCityStore(s => s.roomStatus);
  const rooms = building?.ally_rooms;
  if (!building || !rooms?.length) return null;
  const setStatus = (key: string, value: RoomStatus) => useCityStore.setState(s => ({
    roomStatus: { ...s.roomStatus, [key]: value },
  }));
  return <div className={compact ? "building-facts" : "ally-rooms"}>
    {rooms.map((room, i) => {
      const key = building.entity_id + ":" + i;
      const status = notes[key] ?? "unknown";
      const label = t("ally.slot", { n: i + 1 }) + " · " + describe(room, t);
      if (compact) return <div key={key}>{label} · {t("ally." + status)}</div>;
      return <label key={key}>
        <span>{label}</span>
        <select value={status} aria-label={building.name + " #" + building.entity_id + " · " + label}
          onChange={event => setStatus(key, event.target.value as RoomStatus)}>
          {statuses.map(s => <option key={s} value={s}>{t("ally." + s)}</option>)}
        </select>
      </label>;
    })}
  </div>;
}

export function AllySummary({ city }: { city: LoadResponse }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const notes = useCityStore(s => s.roomStatus);
  const hosts = city.buildings.filter(b => b.ally_rooms?.length);
  if (!hosts.length) return null;
  const counts = { unknown: 0, empty: 0, occupied: 0 };
  const roles = new Map<string, number>();
  for (const host of hosts) {
    host.ally_rooms!.forEach((room, i) => {
      const label = describe(room, t);
      roles.set(label, (roles.get(label) ?? 0) + 1);
      counts[notes[host.entity_id + ":" + i] ?? "unknown"]++;
    });
  }
  return <details className="production-summary ally-summary" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>{t("ally.title", { n: counts.unknown + counts.empty + counts.occupied })}</summary>
    {open && <>
      <p role="status">{statuses.map(s => t("ally." + s) + " (" + counts[s] + ")").join(" · ")}</p>
      <p>{t("ally.note")}</p>
      <div className="ally-totals">{[...roles].map(([label, count]) =>
        <span key={label}>{label} × {count}</span>)}</div>
      <div className="ally-hosts">
        {hosts.map(b => <div key={b.entity_id}>
          <strong>{b.name}</strong> <small>#{b.entity_id}</small>
          <AllyRooms building={b} />
        </div>)}
      </div>
    </>}
  </details>;
}
