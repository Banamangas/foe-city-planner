import { useEffect, useRef, useState } from "react";
import { apiOptimizeResult, apiOptions, apiStop, openStream } from "../../api";
import { PopulationSummary } from "../../components/PopulationSummary";
import { PreviewStatus, useEditPreview, canSubmitEdits, populationBlocked } from "../../components/EditPreview";
import { forServer, isEmptyEdits } from "../../edits";
import { useCityStore } from "../../stores/cityStore";
import {
  afterRun, buildOptimizeBody, CUSTOM_MAX, CUSTOM_MIN, DEFAULT_MINUTES, DEFAULT_PACK_S,
  PACK_INCLUDED_FROM_MIN, PHASE_STEPS, phaseIndex, progressPct, RUN_PRESETS_MIN, runKey,
  startDecision, timeLeft,
} from "../run";
import { PackTime, RunOption } from "../components/RunOptions";
import { setRunningFlag } from "../desktop";
import { StepNav } from "../StepNav";
import { LiveTrace, RunSummary } from "../components/RunTraceView";
import { probedCount } from "../trace";
import type { LayoutEntry, MachineInfo } from "../types";
import { useResultsAreCurrent, useT, useWizardStore } from "../wizardStore";

type Notice = { kind: "none_found" | "failed" | "overflow" | "busy" | "lost"; n?: number; details?: string } | null;

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Stop an old job and wait (max 10 s) until the server reports it finished. */
const SILENCE_MS = 20_000;

/** Resolves true once the old job reported finished, false after the 10 s wait. */
async function stopAndWait(jobId: string): Promise<boolean> {
  const deadline = Date.now() + 10_000;
  while (Date.now() < deadline) {
    try {
      const r = await apiStop(jobId);
      if (r?.already_done) return true;
    } catch {
      return true;
    }
    await sleep(500);
  }
  return false;
}

export function OptimizeStep() {
  const t = useT();
  const go = useWizardStore((s) => s.go);
  const run = useWizardStore((s) => s.run);
  const discardedGBPlan = useWizardStore((s) => s.discardedGBPlan);
  const setRun = useWizardStore((s) => s.setRun);
  const layouts = useWizardStore((s) => s.layouts);
  const addLayouts = useWizardStore((s) => s.addLayouts);
  const select = useWizardStore((s) => s.select);
  const clearLayouts = useWizardStore((s) => s.clearLayouts);
  const report = useWizardStore((s) => s.report);
  const setReport = useWizardStore((s) => s.setReport);
  const keepUnconnected = useWizardStore((s) => s.keepUnconnected);
  const city = useCityStore((s) => s.city);
  const edits = useCityStore((s) => s.edits);
  const ready = useEditPreview();
  const preview = useCityStore(s => s.editReport);
  const blocked = useCityStore(populationBlocked);

  const [minutes, setMinutes] = useState(DEFAULT_MINUTES);
  const [custom, setCustom] = useState(false);
  const [machine, setMachine] = useState<MachineInfo | null>(null);
  const [allCores, setAllCores] = useState(false);
  const [packMore, setPackMore] = useState(false);
  const [packS, setPackS] = useState(DEFAULT_PACK_S);
  const [best, setBest] = useState<Record<string, unknown> | null>(null);
  const [starting, setStarting] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const [copied, setCopied] = useState(false);
  const [stopping, setStopping] = useState(false);
  const lastSeenRef = useRef(0);
  const esRef = useRef<EventSource | null>(null);
  const aliveRef = useRef(true);

  useEffect(() => {
    aliveRef.current = true;
    apiOptions()
      .then((o) => {
        if (!aliveRef.current) return;
        setBest(o.presets.best);
        setMachine(o.machine ?? null);
      })
      .catch((err) => {
        if (aliveRef.current) setNotice({ kind: "failed", details: String(err) });
      });
    return () => {
      aliveRef.current = false;
      esRef.current?.close();
      esRef.current = null;
    };
  }, []);

  const packExtraS = packMore ? packS : 0;
  const totalS = minutes * 60 + packExtraS;
  const packIncluded = minutes >= PACK_INCLUDED_FROM_MIN;
  const running = run?.state === "running";
  const current = useResultsAreCurrent();
  const invalidateRun = useWizardStore((s) => s.invalidateRun);
  const lang = useWizardStore((s) => s.lang);

  // The desktop shell (and the browser) ask before closing while a search runs.
  useEffect(() => {
    setRunningFlag(running, t("close.title"), t("close.message"), t("close.quit"), t("close.cancel"));
  }, [running, lang]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => setRunningFlag(false, "", ""), []);

  // The city, its edits or the keep choice changed since the last run: its layouts no longer apply.
  useEffect(() => {
    if (run && !running && !current) invalidateRun();
  }, [run, running, current, invalidateRun]);

  useEffect(() => {
    if (!running) return;
    const id = setInterval(() => {
      if (Date.now() - lastSeenRef.current > SILENCE_MS) lose();
    }, 1000);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running]);
  const bestRoads = layouts.length ? Math.min(...layouts.map((l) => l.stats.roads)) : null;

  const finish = (state: "done" | "error", extra: LayoutEntry[], details?: string) => {
    esRef.current?.close();
    esRef.current = null;
    if (extra.length) addLayouts(extra);
    const all = useWizardStore.getState().layouts;
    const next = afterRun(all, state);
    if (next === "choose") {
      select(all[0].id);
      go(4);
    } else {
      setNotice({ kind: next, details });
    }
  };

  const lose = () => {
    esRef.current?.close();
    esRef.current = null;
    if (!aliveRef.current) return;
    setRun({ state: "error" });
    setNotice({ kind: "lost" });
  };

  const attach = (jobId: string, timeBoxS: number) => {
    lastSeenRef.current = Date.now();
    setStopping(false);
    esRef.current = openStream(jobId, {
      onError: (es) => {
        if (es.readyState === 2) lose();
      },
      onLayout: (e) => {
        if (!aliveRef.current) return;
        lastSeenRef.current = Date.now();
        addLayouts([e]);
      },
      onHeartbeat: (d) => {
        if (!aliveRef.current) return;
        lastSeenRef.current = Date.now();
        const prev = useWizardStore.getState().run?.maxPhaseIdx ?? 0;
        setRun({
          elapsed: d.elapsed ?? 0,
          phase: d.phase ?? null,
          maxPhaseIdx: phaseIndex(d.phase ?? null, prev),
          layoutsFound: d.layouts_found ?? 0,
          ...(d.trace ? { trace: d.trace } : {}),
        });
      },
      onDone: (d) => {
        if (!aliveRef.current) return;
        const state = d.state === "error" ? "error" : "done";
        const trace = d.trace ?? useWizardStore.getState().run?.trace ?? null;
        if (trace) {
          setReport({
            trace, elapsed: d.elapsed ?? timeBoxS, stopped: !!d.stopped,
            probed: probedCount(d.result), startRoads: useCityStore.getState().city?.stats?.roads ?? null,
            packing: d.result?.packing ?? null,
          });
        }
        setRun({ state, stopped: !!d.stopped, elapsed: d.elapsed ?? timeBoxS, error: d.error ?? null });
        finish(state, d.result?.layouts ?? [], d.error ?? undefined);
      },
    });
  };

  const start = async () => {
    const state = useCityStore.getState();
    if (!city || !best || starting || state.edits !== edits || !canSubmitEdits(state)) return;
    setNotice(null);
    setStarting(true);
    const body = buildOptimizeBody({
      cityId: city.city_id,
      best,
      minutes,
      edits: forServer(edits),
      keepUnconnected: keepUnconnected ?? [],
      allCores,
      packExtraS,
    });
    if (state.editReport) body.preview_id = state.editReport.preview_id;
    let r = await apiOptimizeResult(body);
    let decision = startDecision(r, false);
    if (typeof decision === "object") {
      const finished = await stopAndWait(decision.stopThenRetry);
      if (!aliveRef.current) return;
      if (!finished || useCityStore.getState().edits !== edits) {
        setStarting(false);
        setNotice({ kind: "busy" });
        return;
      }
      r = await apiOptimizeResult(body);
      decision = startDecision(r, true);
    }
    if (!aliveRef.current || useCityStore.getState().edits !== edits) {
      if (r.ok) apiStop(r.job_id).catch(() => {});
      if (aliveRef.current) setStarting(false);
      return;
    }
    setStarting(false);
    if (!r.ok && (r.body?.stale_preview || r.body?.population_shortfall || r.body?.population_unverified)) {
      state.setEditReport(null, "retry");
      return;
    }
    if (decision !== "started" || !r.ok) {
      const space = !r.ok ? r.body?.space : null;
      if (space && space.fits_without_roads === false) {
        setNotice({ kind: "overflow", n: space.overflow });
      } else {
        setNotice({ kind: "failed", details: !r.ok ? JSON.stringify(r.body) : undefined });
      }
      return;
    }
    clearLayouts();
    setReport(null);
    setRun({
      jobId: r.job_id,
      key: runKey(city.city_id, edits, keepUnconnected ?? []),
      state: "running", stopped: false, elapsed: 0, timeBoxS: totalS,
      phase: null, maxPhaseIdx: 0, layoutsFound: 0, error: null, trace: null,
      packs: packIncluded || packExtraS > 0,
    });
    attach(r.job_id, totalS);
  };

  const copy = async (details: string) => {
    try {
      await navigator.clipboard?.writeText(details);
      setCopied(true);
    } catch {
      /* clipboard blocked: nothing to confirm */
    }
  };

  const setCustomMinutes = (raw: string) => {
    const n = Math.round(Number(raw));
    if (Number.isFinite(n)) setMinutes(Math.min(CUSTOM_MAX, Math.max(CUSTOM_MIN, n)));
  };

  const noticeText = notice
    ? notice.kind === "overflow"
      ? t("buildings.overflow", { n: notice.n ?? 0 })
      : notice.kind === "none_found"
        ? t("run.noneFound")
        : notice.kind === "busy"
          ? t("run.busy")
          : notice.kind === "lost"
            ? t("run.lost")
            : t("run.failed")
    : null;

  return (
    <section className="step-body">
      <h2>{t("step.optimize")}</h2>
      {discardedGBPlan && <p role="status">{t("gb.discardedPlan")}</p>}
      {blocked && city && <PopulationSummary city={city} hasEdits={!isEmptyEdits(edits)} report={preview} />}
      {!ready && <PreviewStatus />}
      {!running && (
        <div className="run-setup">
          <h3>{t("run.title")}</h3>
          <div className="run-presets" role="group" aria-label={t("run.title")}>
            {RUN_PRESETS_MIN.map((m) => (
              <button
                key={m}
                type="button"
                className={`btn${!custom && minutes === m ? " on" : ""}`}
                aria-pressed={!custom && minutes === m}
                onClick={() => { setCustom(false); setMinutes(m); }}
              >
                {t("run.minutes", { n: m })}
              </button>
            ))}
            <button
              type="button"
              className={`btn${custom ? " on" : ""}`}
              aria-pressed={custom}
              onClick={() => setCustom(true)}
            >
              {t("run.custom")}
            </button>
            {custom && (
              <label className="run-custom">
                {t("run.customMinutes")}
                <input
                  type="number"
                  min={CUSTOM_MIN}
                  max={CUSTOM_MAX}
                  value={minutes}
                  onChange={(e) => setCustomMinutes(e.target.value)}
                />
              </label>
            )}
          </div>
          <p className="private-note">{t("run.hint")}</p>
          {machine && (
            <div className="run-machine">
              <p className="private-note">
                {t("run.machine", { cpus: machine.logical_cpus ?? machine.threads, threads: machine.threads })}
              </p>
              {machine.reduced && <p className="cascade-note">{t("run.reduced")}</p>}
              {machine.warn && <p className="cascade-note">{t("run.warn")}</p>}
            </div>
          )}
          <h3>{t("run.options")}</h3>
          <div className="run-options">
            <RunOption
              title={t("run.packMore")}
              hint={`${t("run.packHint")} ${t(packIncluded ? "run.packIncluded" : "run.packSkipped")}`}
              checked={packMore}
              onChange={setPackMore}
            >
              <PackTime seconds={packS} onChange={setPackS} />
            </RunOption>
            {machine && (machine.all_cores_threads ?? 0) > machine.threads && (
              <RunOption
                title={t("run.allCoresTitle")}
                hint={t("run.allCores", { threads: machine.all_cores_threads ?? machine.threads })}
                checked={allCores}
                onChange={setAllCores}
              />
            )}
          </div>
          <p className="run-total" data-testid="run-total">
            {t("run.total")} <strong>{timeLeft(0, totalS)}</strong>
            {packExtraS > 0 && ` (${t("run.totalParts", { search: timeLeft(0, minutes * 60), pack: timeLeft(0, packExtraS) })})`}
          </p>
          <button
            type="button"
            className="btn primary"
            disabled={!city || !best || starting || !ready}
            onClick={start}
          >
            {starting ? t("run.starting") : t("run.start")}
          </button>
        </div>
      )}
      {running && run && (
        <div className="run-progress">
          <div
            className="progress-bar"
            role="progressbar"
            aria-label={t("run.progress")}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progressPct(run.elapsed, run.timeBoxS, false)}
          >
            <div className="progress-fill" style={{ width: `${progressPct(run.elapsed, run.timeBoxS, false)}%` }} />
          </div>
          <ul className="phase-list">
            {PHASE_STEPS.map((p, i) => {
              if (p.key === "phase.packing" && !run.packs) return null;
              const status = i < run.maxPhaseIdx ? "done" : i === run.maxPhaseIdx ? "current" : "upcoming";
              const mark = status === "done" ? "✓" : status === "current" ? "▶" : "○";
              return (
                <li key={p.key} className={`phase ${status}`} aria-current={status === "current" ? "step" : undefined}>
                  <span className="phase-mark" aria-hidden="true">{mark}</span> {t(p.key)}
                </li>
              );
            })}
          </ul>
          <dl className="run-numbers">
            <div><dt>{t("run.roadsBefore")}</dt><dd data-testid="roads-before">{city?.stats?.roads ?? "–"}</dd></div>
            <div><dt>{t("run.roadsBest")}</dt><dd data-testid="roads-best">{bestRoads ?? "–"}</dd></div>
            <div><dt>{t("run.layouts")}</dt><dd data-testid="layouts-found">{run.layoutsFound}</dd></div>
            <div><dt>{t("run.timeLeft")}</dt><dd data-testid="time-left">{timeLeft(run.elapsed, run.timeBoxS)}</dd></div>
          </dl>
          <LiveTrace trace={run.trace} elapsed={run.elapsed} timeBoxS={run.timeBoxS}
            startRoads={city?.stats?.roads ?? null} />
          <button
            type="button"
            className="btn"
            disabled={stopping}
            onClick={() => { setStopping(true); void apiStop(run.jobId).catch(() => undefined); }}
          >
            {stopping ? t("run.stopping") : t("run.stop")}
          </button>
        </div>
      )}
      {!running && report && notice?.kind === "none_found" && <RunSummary report={report} open />}
      {noticeText && (
        <div className="problem">
          <p className={notice?.kind === "none_found" ? undefined : "field-error"}>{noticeText}</p>
          {notice?.kind === "failed" && (
            <>
              <button type="button" className="btn" onClick={() => copy(notice.details ?? "")}>
                {t("error.copyDetails")}
              </button>
              {copied && <span className="copied"> {t("error.copied")}</span>}
            </>
          )}
        </div>
      )}
      <StepNav canBack={!running && !starting} canNext={!running && !starting && current && layouts.length > 0} onBack={() => go(2)} onNext={() => {
          if (useWizardStore.getState().selectedId === null) select(layouts[0].id);
          go(4);
        }} />
    </section>
  );
}
