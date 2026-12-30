import { useState } from "react";
import { apiConfirmPopulation, RefusedError } from "../api";
import { useCityStore } from "../stores/cityStore";
import type { LoadResponse, PopulationInputs } from "../types";
import { useT, useWizardStore } from "../wizard/wizardStore";

function integer(value: string) {
  const text = value.trim().replace(/^−/, "-");
  if (!text) return null;
  if (!/^[+-]?[0-9]+$/.test(text) || Math.abs(Number(text)) > 2147483647) return NaN;
  return Number(text);
}

export function PopulationEditor({ city, inputs }: { city: LoadResponse; inputs: PopulationInputs }) {
  const t = useT();
  const [free, setFree] = useState(String(inputs.free ?? ""));
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(inputs.effects).map(([id, n]) => [id, String(n)])));
  const [error, setError] = useState("");
  const pending = useCityStore(s => s.populationPending);
  const busy = useCityStore(s => s.job?.state === "running" || s.job?.state === "submitting");
  const running = useWizardStore(s => s.run?.state === "running");
  const byId = new Map(city.buildings.map(b => [String(b.entity_id), b]));

  async function save(clear: boolean) {
    const current = useCityStore.getState();
    if (current.city !== city || current.populationPending) return;
    const start = clear ? null : integer(free);
    const effects: Record<string, number> = {};
    if (!clear) for (const [id, text] of Object.entries(values)) {
      const n = integer(text);
      if (n !== null) effects[id] = n;
    }
    if (Number.isNaN(start) || Object.values(effects).some(Number.isNaN)) {
      setError("population.invalid");
      return;
    }
    setError("");
    useCityStore.setState({ populationPending: true });
    try {
      const update = await apiConfirmPopulation(city.city_id, inputs.revision, start, effects);
      if (useCityStore.getState().city !== city) return;
      // Supersede any pending preview without adding an undo step or losing a draft.
      useCityStore.setState(s => ({
        populationUpdate: update, edits: { ...s.edits }, editReport: null, editError: "",
      }));
    } catch (e) {
      setError(e instanceof RefusedError ? "population.conflict" : "population.failed");
    } finally {
      if (useCityStore.getState().city === city) useCityStore.setState({ populationPending: false });
    }
  }

  return <details className="population-editor">
    <summary>{t("population.edit")}</summary>
    <p>{t("population.hint")}</p>
    <fieldset disabled={busy || running || pending}>
      <label>{t("population.input")}
        <input type="text" value={free} placeholder="—" onChange={e => setFree(e.target.value)} />
      </label>
      {inputs.editable.length > 0 && <div className="population-fields">
        {inputs.editable.map(id => {
          const b = byId.get(id);
          return <label key={id}>
            <span>{b?.name || b?.cityentity_id} · #{id}
              {b?.era && <small>{t("ea.era." + b.era)}</small>}
            </span>
            <input type="text" placeholder="—" value={values[id] ?? ""}
              onChange={e => setValues({ ...values, [id]: e.target.value })} />
          </label>;
        })}
      </div>}
      <p>{t("population.keep")}</p>
      {error && <p className="population-warning" role="alert">{t(error)}</p>}
      <div className="edit-actions">
        <button type="button" className="btn" onClick={() => save(false)}>
          {t(pending ? "population.saving" : "population.save")}
        </button>
        {inputs.confirmed_at && <button type="button" className="btn" onClick={() => save(true)}>
          {t("population.clear")}
        </button>}
      </div>
    </fieldset>
  </details>;
}
