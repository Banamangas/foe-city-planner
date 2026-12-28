import { useEffect, useRef, useState } from "react";
import { useCityStore } from "../stores/cityStore";
import type { Job } from "../stores/cityStore";
import { canSubmitEdits } from "./EditPreview";
import { apiOptimize, apiOptions, apiStop, openStream } from "../api";
import { forServer, isEmptyEdits } from "../edits";
import {
  applyPreset, budgetWarning, changedFrom, cliPreview, initialValues, isModified,
  matchesQuery, screenBanner, secondsToMinutes, sections,
} from "../options";
import type { CityScreen, OptionSpec, OptionValues, OptionsResponse } from "../types";

/** One parameter's control, chosen by its declared type. */
function Field({ spec, value, disabled, onChange, changed, showHelp }: {
  spec: OptionSpec;
  value: string | boolean;
  disabled: boolean;
  onChange: (v: string | boolean) => void;
  /** Differs from the preset in use (or the defaults). */
  changed?: boolean;
  showHelp?: boolean;
}) {
  const title = `${spec.help}${spec.cli.startsWith("--") ? `\n\nCLI: ${spec.cli}` : ""}`;
  const modified = changed ?? isModified(spec, value);
  const label = (
    <span className={modified ? "opt-label modified" : "opt-label"}>
      {spec.label}
      {showHelp && <span className="opt-help">{spec.help}</span>}
    </span>
  );

  if (spec.type === "bool") {
    return (
      <label className="row opt" title={title}>
        <input type="checkbox" checked={value === true} disabled={disabled}
          onChange={(e) => onChange(e.target.checked)} />
        {label}
      </label>
    );
  }
  if (spec.type === "choice") {
    return (
      <label className="row opt" title={title}>
        {label}
        <select value={String(value)} disabled={disabled}
          onChange={(e) => onChange(e.target.value)}>
          {spec.choices!.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      </label>
    );
  }
  // int_or_auto ("auto" or a number) needs a text box; the rest are numeric.
  const isText = spec.type === "int_or_auto";
  return (
    <label className="row opt" title={title}>
      {label}
      <input
        type={isText ? "text" : "number"}
        value={String(value)}
        placeholder={spec.type === "int_or_null" ? "none" : isText ? "auto" : ""}
        min={isText ? undefined : spec.min}
        max={isText ? undefined : spec.max}
        step={spec.type === "float" ? "any" : 1}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}

/** Advisory instance screen. Never disables the run — a user may always try a
 *  city we predict poorly for. Calibrated on three cities and confounded with
 *  building count, so it explains its reasoning rather than asserting a limit. */
function ScreenBanner({ screen }: { screen: CityScreen }) {
  const banner = screenBanner(screen);
  if (!banner) return null;
  return (
    <div className={banner.severity === "bad" ? "screen-bad" : "screen-warn"}>
      <strong>{banner.heading}</strong>
      <div className="screen-reason">{screen.reason}</div>
      <div className="screen-detail">
        road pressure {screen.road_pressure} · {screen.consumers} buildings need
        road access · {screen.slack} free cells
      </div>
      {banner.canStillRun && (
        <div className="screen-detail">You can still run it — this is a prediction, not a limit.</div>
      )}
    </div>
  );
}

/** Final report of a finished run: what came out and whether it is game-legal. */
function RunReport({ job }: { job: Job }) {
  const r = job.result;
  const legality = r?.legality;
  const best = r?.best_achieved;
  // The upload (or the edited city) was published first; nothing beat it.
  const start = r?.seed_input?.used ? r.seed_input.roads : null;
  const noGain = best != null && start != null && best >= start;
  return (
    <div className="status">
      {job.stopped ? "Stopped" : "Finished"} after {Math.round(job.elapsed)}s
      {best != null ? ` · best ${best} roads` : " · no layout found"}
      {r?.verdict && r.verdict !== "DONE" && !noGain ? ` · ${r.verdict}` : ""}
      {legality && (
        <span className={legality.status === "valid" ? "" : "error"}>
          {" · "}{legality.status === "valid" ? "game-legal" : `legality: ${legality.status}`}
          {legality.military === "unconnected" ? " (two-lane buildings left unconnected)" : ""}
        </span>
      )}
      {noGain && (
        <div className="sub">
          No layout with fewer roads than the starting city ({start}) was found, so the
          result is the starting city itself{job.stopped ? "" : "; a longer run may still find one"}.
        </div>
      )}
    </div>
  );
}

export function OptimizePanel() {
  const city = useCityStore((s) => s.city);
  const job = useCityStore((s) => s.job);
  const applyImprovement = useCityStore((s) => s.applyImprovement);
  const setJob = useCityStore((s) => s.setJob);
  const [spec, setSpec] = useState<OptionsResponse | null>(null);
  const [values, setValues] = useState<OptionValues>({});
  const [error, setError] = useState("");
  const [seedNote, setSeedNote] = useState("");
  // What "changed" is measured against: the defaults, or the last preset applied.
  const [base, setBase] = useState<OptionValues>({});
  const [baseName, setBaseName] = useState("defaults");
  const [query, setQuery] = useState("");
  const [onlyChanged, setOnlyChanged] = useState(false);
  const [showHelp, setShowHelp] = useState(false);
  const edits = useCityStore((s) => s.edits);
  const ready = useCityStore(canSubmitEdits);
  const report = useCityStore((s) => s.editReport);
  const esRef = useRef<EventSource | null>(null);
  // The server-side run this panel owns. A ref, not store state: loading a new
  // city clears the store's job BEFORE the cleanup below runs.
  const activeJobRef = useRef<string | null>(null);

  // The parameter list is served, not hardcoded: adding a knob to
  // webapp/params.py makes it appear here with no frontend change.
  useEffect(() => {
    apiOptions()
      .then((res) => {
        setSpec(res);
        const init = initialValues(res.options);
        setValues(init);
        setBase(init);
      })
      .catch((err) => setError(String(err)));
  }, []);

  const running = job?.state === "running" || job?.state === "submitting";

  // Leaving a city (or unmounting) closes its stream and stops its run, so no
  // late event can write into the next city and the server slot is freed.
  useEffect(() => {
    return () => {
      esRef.current?.close();
      esRef.current = null;
      if (activeJobRef.current) apiStop(activeJobRef.current).catch(() => {});
      activeJobRef.current = null;
    };
  }, [city?.city_id]);
  const specs = spec?.options ?? [];
  const changed = changedFrom(specs, values, base);
  const usePreset = (name: string, preset: Record<string, number | string | boolean | null>) => {
    const next = applyPreset(specs, values, preset);
    setValues(next);
    setBase(next);
    setBaseName(name);
  };
  const set = (name: string, v: string | boolean) =>
    setValues((prev) => ({ ...prev, [name]: v }));

  const start = async () => {
    const state = useCityStore.getState();
    if (!city || running || edits !== state.edits || !canSubmitEdits(state)) return;
    const cityId = city.city_id;
    setError("");
    const pending: Job = { id: "", cityId, state: "submitting", elapsed: 0 };
    setJob(pending);
    try {
      // Plan E: an edited city sends its edit set; an unedited one sends
      // exactly the historical body.
      const edited = !isEmptyEdits(edits);
      const res = await apiOptimize(edited
        ? { city_id: cityId, ...values, edits: forServer(edits), preview_id: state.editReport!.preview_id }
        : { city_id: cityId, ...values });
      const job_id = res.job_id;
      const seed = (res as { report?: { seed?: { possible: boolean; reason: string | null } } }).report?.seed;
      setSeedNote(edited && seed && !seed.possible
        ? `Edited city: no instant first result (${seed.reason}); the search starts from scratch.`
        : "");
      const current = () => {
        const j = useCityStore.getState().job;
        return j !== null && j.id === job_id && j.cityId === cityId;
      };
      if (useCityStore.getState().edits !== edits) {
        if (useCityStore.getState().job === pending) setJob(null);
        apiStop(job_id).catch(() => {});   // the user moved on while submitting
        return;
      }
      esRef.current?.close();
      activeJobRef.current = job_id;
      const timeBoxS = (Number(values.time_box) || 0) + (Number(values.packing_extra) || 0);
      setJob({ id: job_id, cityId, state: "running", elapsed: 0, timeBoxS });
      esRef.current = openStream(job_id, {
        onImprovement: (imp) => applyImprovement(imp, job_id),
        onHeartbeat: (st) => {
          if (current()) {
            setJob({
              id: job_id, cityId, state: "running", elapsed: st.elapsed ?? 0, timeBoxS, trace: st.trace ?? null,
            });
          }
        },
        onDone: (env) => {
          if (activeJobRef.current === job_id) activeJobRef.current = null;
          if (!current()) return;
          setJob({
            id: job_id, cityId, state: env?.state === "error" ? "error" : "done", timeBoxS,
            elapsed: env?.elapsed ?? 0, error: env?.error ?? null,
            result: env?.result ?? null, stopped: env?.stopped ?? false,
            trace: env?.trace ?? useCityStore.getState().job?.trace ?? null,
          });
        },
      });
    } catch (err) {
      if (useCityStore.getState().job !== pending) return;
      if (edits === useCityStore.getState().edits && !isEmptyEdits(edits)) state.setEditReport(null, "retry");
      setJob(null);
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const stop = async () => {
    if (job) await apiStop(job.id).catch(() => {});
  };

  if (!city) return null;
  const timeSpec = specs.find((x) => x.name === "time_box");
  const optionSpecs = specs.filter((x) => x.name !== "time_box");
  const shown = (x: OptionSpec) => matchesQuery(x, query) && (!onlyChanged || changed.has(x.name));
  const filtering = query.trim() !== "" || onlyChanged;
  return (
    <div className="panel">
      <h3>Run</h3>

      {city.screen && <ScreenBanner screen={city.screen} />}

      <div className="row presets">
        {spec?.presets?.best && (
          <button disabled={running} className={`preset-best${baseName === "best" ? " on" : ""}`}
            title="Best measured configuration: at a 10-minute box it reached darkzig 88 (game-legal: two-lane tile and chains kept), FR16 67, FR17 103, FR24 220 roads (2 minutes: 88-91, 67, 106). A legal uploaded city is the starting point, so dense cities still get polished. This is what the simple mode runs."
            onClick={() => usePreset("best", spec.presets.best)}>
            Best-known settings
          </button>
        )}
        {spec?.presets?.smoke && (
          <button disabled={running} className={baseName === "smoke" ? "on" : ""}
            title="Tiny, fast run for checking the pipeline end to end"
            onClick={() => usePreset("smoke", spec.presets.smoke)}>Smoke test</button>
        )}
        <button disabled={running} className={baseName === "defaults" ? "on" : ""}
          onClick={() => { const v = initialValues(specs); setValues(v); setBase(v); setBaseName("defaults"); }}>
          Defaults
        </button>
      </div>
      <div className="sub" data-testid="changed-count">
        Based on {baseName === "best" ? "the best-known settings" : baseName === "smoke" ? "the smoke test" : "the defaults"}
        {changed.size > 0 ? `, ${changed.size} option${changed.size > 1 ? "s" : ""} changed` : ", nothing changed"}
      </div>

      {timeSpec && (
        // Edited in minutes here; the API and the CLI flag are in seconds.
        <label className="row opt" title={timeSpec.help}>
          <span className={changed.has("time_box") ? "opt-label modified" : "opt-label"}>Run time (minutes)</span>
          <input type="number" min={1} max={1440} disabled={running}
            value={secondsToMinutes(values.time_box ?? "")}
            onChange={(e) => set("time_box", String(Math.max(1, Number(e.target.value) || 1) * 60))} />
        </label>
      )}

      {report && !isEmptyEdits(edits) && (
        <div className="sub">
          Runs on the edited city: {report.to_store.length} removed, {report.added.length} added.
        </div>
      )}
      <div className="row">
        <button className="primary" onClick={start} disabled={running || !spec || !ready}>Start</button>
        <button onClick={stop} disabled={!running}>Stop</button>
        {running && (
          <span className="status">
            {job!.state === "submitting" ? "Starting…" : `Running… ${Math.round(job!.elapsed)}s`}
          </span>
        )}
      </div>
      {job?.state === "error" && (
        <div className="error">Run failed after {Math.round(job.elapsed)}s: {job.error}</div>
      )}
      {job?.state === "done" && <RunReport job={job} />}
      {seedNote && <div className="sub">{seedNote}</div>}
      {error && <div className="error">{error}</div>}

      {budgetWarning(values) && (
        <div className="screen-warn">
          <strong>Budget mismatch</strong>
          <div className="screen-reason">{budgetWarning(values)}</div>
        </div>
      )}

      <h3 className="options-title">Options, in run order</h3>
      <input type="search" className="opt-search" placeholder="Find an option (name, flag or help text)"
        aria-label="Find an option" value={query} onChange={(e) => setQuery(e.target.value)} />
      <div className="row opt-filters">
        <label><input type="checkbox" checked={onlyChanged} onChange={(e) => setOnlyChanged(e.target.checked)} /> Only changed</label>
        <label><input type="checkbox" checked={showHelp} onChange={(e) => setShowHelp(e.target.checked)} /> Show descriptions</label>
      </div>
      {sections(optionSpecs, spec?.group_order).map(([group, groupSpecs]) => {
        const visible = groupSpecs.filter(shown);
        if (filtering && visible.length === 0) return null;
        const n = groupSpecs.filter((x) => changed.has(x.name)).length;
        return (
          <details key={group} className="opt-section" open={filtering || n > 0 || undefined}>
            <summary>
              <span className="opt-section-name">{spec!.groups[group] ?? group}</span>
              <span className="opt-section-count">{n > 0 ? `${n} changed` : `${groupSpecs.length}`}</span>
            </summary>
            {spec?.group_help?.[group] && <div className="sub opt-section-help">{spec.group_help[group]}</div>}
            {visible.map((x) => (
              <Field key={x.name} spec={x} value={values[x.name] ?? ""} disabled={running}
                changed={changed.has(x.name)} showHelp={showHelp} onChange={(v) => set(x.name, v)} />
            ))}
          </details>
        );
      })}
      <details className="opt-section">
        <summary><span className="opt-section-name">Command line</span></summary>
        <div className="sub">The same run from the command line (options that differ from the defaults).</div>
        <code className="cli-preview">{cliPreview(specs, values)}</code>
      </details>
    </div>
  );
}
