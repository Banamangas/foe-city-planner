import { useEffect, useRef, useState } from "react";
import { useCityStore } from "../stores/cityStore";
import { apiLoad, apiCities, apiCity, RefusedError } from "../api";
import type { CityListItem, LayoutChoice, StartFrom } from "../types";

export function LoadPanel() {
  const setCity = useCityStore((s) => s.setCity);
  const [phase, setPhase] = useState<string>("");
  const [error, setError] = useState<string>("");
  const [cities, setCities] = useState<CityListItem[]>([]);
  // A file whose planned layout differs from the city: kept until the player picks one.
  const [pending, setPending] = useState<{ slim: unknown; fileName?: string; choice: LayoutChoice } | null>(null);
  const workerRef = useRef<Worker | null>(null);

  const refreshCities = () => apiCities().then(setCities).catch(() => {});
  useEffect(() => { refreshCities(); }, []);

  const loadSlim = async (slim: unknown, fileName?: string, startFrom?: StartFrom) => {
    setPhase("uploading");
    setPending(null);
    try {
      const resp = await apiLoad(slim, fileName, startFrom);
      setCity(resp);
      setPhase("");
      refreshCities();
    } catch (err) {
      const choice = err instanceof RefusedError ? err.body?.layout_choice : undefined;
      if (choice) setPending({ slim, fileName, choice });
      else setError(String(err));
      setPhase("");
    }
  };

  const onFile = (file: File) => {
    setError("");
    setPending(null);
    setPhase("parsing");
    const worker = new Worker(new URL("../workers/stripCity.worker.ts", import.meta.url), { type: "module" });
    workerRef.current = worker;
    worker.onmessage = (e: MessageEvent<any>) => {
      const msg = e.data;
      if (msg.phase === "error") { setError(msg.message); setPhase(""); worker.terminate(); return; }
      if (msg.phase === "done") { worker.terminate(); loadSlim(msg.slim, file.name); return; }
      setPhase(msg.phase);
    };
    worker.postMessage(file);
  };

  const onCityFile = async (file: File) => {
    setError("");
    try {
      const slim = JSON.parse(await file.text());
      loadSlim(slim, file.name);
    } catch (err) {
      setError(String(err));
    }
  };

  const loadCached = async (id: string) => {
    if (!id) return;
    setError("");
    try {
      const city = await apiCity(id);
      loadSlim(city.payload, undefined, "city");   // as stored: the layout was chosen on upload
    } catch (err) {
      setError(String(err));
    }
  };

  return (
    <div className="panel">
      <h3>Load city</h3>
      <label className="filebtn">
        Choose FoE export (.json)
        <input type="file" accept=".json,application/json" hidden
          onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])} />
      </label>
      <label className="filebtn">
        Import .city
        <input type="file" accept=".city,.json" hidden
          onChange={(e) => e.target.files?.[0] && onCityFile(e.target.files[0])} />
      </label>
      {cities.length > 0 && (
        <select defaultValue="" onChange={(e) => loadCached(e.target.value)}>
          <option value="">Load cached city…</option>
          {cities.map((c) => (
            <option key={c.id} value={c.id} title={c.id}>{c.label} ({c.region_cells} cells)</option>
          ))}
        </select>
      )}
      {pending && (
        <div className="sub">
          This file holds two different layouts. Start from:
          <div className="row">
            {(["city", "plan"] as const).map((from) => {
              const { roads, usable } = pending.choice[from];
              return (
                <button key={from} disabled={!usable}
                  onClick={() => { setError(""); void loadSlim(pending.slim, pending.fileName, from); }}>
                  {from === "city" ? "City in game" : "Planned layout"}
                  {roads !== null && ` (${roads} roads)`}{!usable && " (unfinished)"}
                </button>
              );
            })}
          </div>
        </div>
      )}
      {phase && <div className="status">Working… {phase}</div>}
      {error && <div className="error">{error}</div>}
    </div>
  );
}
