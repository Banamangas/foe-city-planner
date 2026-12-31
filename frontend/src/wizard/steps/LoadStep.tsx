import { useProduction } from "../../useProduction";
import { useSavedFlag } from "../useSavedFlag";
import { AllySummary } from "../../components/AllyRooms";
import { ArmySummary } from "../../components/ArmySummary";
import { ExpansionMap } from "../../components/ExpansionMap";
import { ProductionSummary } from "../../components/ProductionSummary";
import { PopulationSummary } from "../../components/PopulationSummary";
import { useRef, useState } from "react";
import { apiLoadResult, apiSessionDelete } from "../../api";
import { GreatBuildings } from "../../components/GreatBuildings";
import { useCityStore } from "../../stores/cityStore";
import type { LayoutChoice, StartFrom } from "../../types";
import { Guide } from "../Guide";
import { classifyLoadProblem, type CustomBuildings, type LoadProblem } from "../loadCity";
import { restoreSession } from "../session";
import { StepNav } from "../StepNav";
import { useT, useWizardStore } from "../wizardStore";
import { ChecksPanel } from "./ChecksPanel";
import { LayoutChoicePanel } from "./LayoutChoicePanel";
import { UnknownBuildingsForm } from "./UnknownBuildingsForm";

export function ProblemView({
  problem,
  onSubmitCustom,
  onGuide,
}: {
  problem: LoadProblem;
  onSubmitCustom: (c: CustomBuildings) => void;
  onGuide: () => void;
}) {
  const t = useT();
  const [copied, setCopied] = useState(false);
  const copy = async (details: string) => {
    try {
      await navigator.clipboard?.writeText(details);
      setCopied(true);
    } catch {
      /* clipboard blocked: nothing to confirm */
    }
  };
  const guideLink = (
    <button type="button" className="link" onClick={onGuide}>
      {t("load.guideLink")}
    </button>
  );
  switch (problem.kind) {
    case "choose_layout":
      return null; // LoadStep keeps the choice on screen, also after the city is loaded
    case "unknown_buildings":
      return <UnknownBuildingsForm
          key={problem.items.map((i) => i.cityentity_id).join(",")}
          items={problem.items} onSubmit={onSubmitCustom} />;
    case "not_forge_hammer":
      return (
        <div className="problem">
          <p>{t("problem.notForgeHammer")}</p>
          {guideLink}
        </div>
      );
    case "app_not_running":
      return (
        <div className="problem">
          <p>{t("problem.appNotRunning")}</p>
        </div>
      );
    case "unreadable":
      return (
        <div className="problem">
          <p>{t("problem.unreadable")}</p>
          <button type="button" className="btn" onClick={() => copy(problem.details)}>
            {t("error.copyDetails")}
          </button>
          {copied && <span className="copied"> {t("error.copied")}</span>}
          <div>{guideLink}</div>
        </div>
      );
  }
}

export function LoadStep() {
  const t = useT();
  const go = useWizardStore((s) => s.go);
  const keepUnconnected = useWizardStore((s) => s.keepUnconnected);
  const setKeepUnconnected = useWizardStore((s) => s.setKeepUnconnected);
  const resume = useWizardStore((s) => s.resume);
  const city = useCityStore((s) => s.city);
  const setCity = useCityStore((s) => s.setCity);

  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<LoadProblem | null>(null);
  const [twoColumns, setTwoColumns] = useSavedFlag("foeopt.load.columns", true);
  const production = useProduction(city);
  const [guide, setGuide] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const [restoreFailed, setRestoreFailed] = useState(false);
  const [choice, setChoice] = useState<LayoutChoice | null>(null);
  const [startFrom, setStartFrom] = useState<StartFrom | null>(null);
  const slimRef = useRef<{ slim: unknown; name: string } | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const workerRef = useRef<Worker | null>(null);
  // Bumped by every new file: results of an older file are dropped.
  const seqRef = useRef(0);

  const finish = (resp: NonNullable<typeof city>) => {
    useWizardStore.getState().invalidateRun();
    setCity(resp);
    useWizardStore.getState().setFileName(slimRef.current?.name ?? null);
    const unconnected = resp.checks?.unconnected ?? [];
    // Nothing to ask when everything is connected; otherwise wait for the player's choice.
    setKeepUnconnected(unconnected.length === 0 ? [] : null);
  };

  const clearCity = () => {
    useCityStore.getState().reset();
    useWizardStore.getState().invalidateRun();
    useWizardStore.setState({ keepUnconnected: null });
  };

  const load = async (from: StartFrom | null, custom?: CustomBuildings) => {
    const src = slimRef.current;
    if (!src) return;
    const seq = seqRef.current;
    setBusy(true);
    const r = await apiLoadResult(src.slim, {
      fileName: src.name,
      lang: useWizardStore.getState().lang,
      custom,
      startFrom: from ?? undefined,
    });
    if (seq !== seqRef.current) return;
    setBusy(false);
    const p = classifyLoadProblem(r.ok ? { resp: r.resp } : r);
    setProblem(p);
    if (p?.kind === "choose_layout") setChoice(p.choice);
    if (r.ok && !p) finish(r.resp);
  };

  const pickLayout = (from: StartFrom) => {
    if (busy || (from === startFrom && city)) return;
    setStartFrom(from);
    setProblem(null);
    clearCity();
    void load(from);
  };

  const startOver = () => {
    useWizardStore.getState().setResume(null);
    void apiSessionDelete().catch(() => undefined);
  };

  const continueSession = async () => {
    if (!resume || restoring) return;
    setRestoring(true);
    const ok = await restoreSession(resume, useWizardStore.getState().lang);
    setRestoring(false);
    if (!ok) {
      setRestoreFailed(true);
      startOver();
    }
  };

  const onFile = (file: File) => {
    workerRef.current?.terminate();
    const seq = ++seqRef.current;
    setProblem(null);
    setChoice(null);
    setStartFrom(null);
    setBusy(true);
    useWizardStore.getState().setResume(null);
    clearCity();
    const worker = new Worker(new URL("../../workers/stripCity.worker.ts", import.meta.url), {
      type: "module",
    });
    workerRef.current = worker;
    worker.onmessage = (e: MessageEvent<any>) => {
      if (seq !== seqRef.current) {
        worker.terminate();
        return;
      }
      const msg = e.data;
      if (msg.phase === "error") {
        worker.terminate();
        setBusy(false);
        setProblem({ kind: "unreadable", details: String(msg.message) });
      } else if (msg.phase === "done") {
        worker.terminate();
        slimRef.current = { slim: msg.slim, name: file.name };
        void load(null);
      }
    };
    worker.onerror = () => {
      worker.terminate();
      if (seq !== seqRef.current) return;
      setBusy(false);
      setProblem({ kind: "unreadable", details: "reader failed" });
    };
    worker.postMessage(file);
  };

  const checks = city?.checks;
  const hasUnconnected = (checks?.unconnected.length ?? 0) > 0;
  const chosen = keepUnconnected === null ? null : keepUnconnected.length > 0;
  const canNext = !!city && !busy && (!hasUnconnected || keepUnconnected !== null);

  return (
    <section className="step-body">
      <h2>{t("load.title")}</h2>
      {resume && !city && !busy ? (
        <div className="resume-card">
          <h3>{t("resume.title")}</h3>
          <p>{t("resume.file", { name: resume.fileName })}</p>
          <button type="button" className="btn primary" disabled={restoring} onClick={continueSession}>
            {t("resume.continue")}
          </button>{" "}
          <button type="button" className="btn" disabled={restoring} onClick={startOver}>
            {t("resume.another")}
          </button>
          {restoring && <p className="busy">{t("load.busy")}</p>}
        </div>
      ) : (
      <div
        className="drop-zone"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          const f = e.dataTransfer?.files?.[0];
          if (f) onFile(f);
        }}
      >
        <p>{t("load.drop")}</p>
        <button type="button" className="btn" onClick={() => inputRef.current?.click()}>
          {t("load.choose")}
        </button>
        <input ref={inputRef} type="file" hidden
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) onFile(f);
            e.target.value = "";
          }} />
      </div>
      )}
      {restoreFailed && !resume && !city && <p className="field-error">{t("resume.failed")}</p>}
      <p className="private-note">{t("load.private")}</p>
      <button type="button" className="link" onClick={() => setGuide(true)}>
        {t("load.guideLink")}
      </button>
      {busy && <p className="busy">{t("load.busy")}</p>}
      {choice && (
        <LayoutChoicePanel choice={choice} chosen={startFrom} busy={busy} onPick={pickLayout} />
      )}
      {problem && (
        <ProblemView problem={problem} onSubmitCustom={(c) => load(startFrom, c)} onGuide={() => setGuide(true)} />
      )}
      {city && !problem && !busy && (
        <>
          <div className="load-heading">
            <p className="loaded">{t("load.loaded", { n: city.buildings.length })}</p>
            <div className="column-choice" role="group" aria-label={t("load.columns")}>
              {[false, true].map((two) => (
                <button key={String(two)} type="button" aria-pressed={twoColumns === two}
                  onClick={() => setTwoColumns(two)}>{t(two ? "load.two" : "load.one")}</button>
              ))}
            </div>
          </div>
          <div className={`load-sections${twoColumns ? " two-columns" : ""}`}>
            <div className="load-column">
              <details open>
                <summary>{t("prod.title")}</summary>
                <ProductionSummary city={city} />
              </details>
              {city.population && <details open className="load-population">
                <summary>{t("population.title")}</summary>
                <PopulationSummary city={city} />
              </details>}
              <AllySummary city={city} />
            </div>
            <div className="load-column">
              {production?.army && <details open>
                <summary>{t("army.title")}</summary>
                <ArmySummary city={city} />
              </details>}
              <GreatBuildings city={city} />
              <ExpansionMap city={city} />
            </div>
            {checks && (hasUnconnected || checks.loose_chain_pieces.length > 0) && (
              <details className="load-checks">
                <summary>{t(hasUnconnected && chosen === null ? "checks.required" : "checks.title")}</summary>
                <ChecksPanel
                  checks={checks}
                  chosen={chosen}
                  onKeep={(keep) => setKeepUnconnected(keep ? checks.unconnected : [])}
                />
              </details>
            )}
          </div>
        </>
      )}
      {guide && <Guide kind="export" onClose={() => setGuide(false)} />}
      <StepNav canBack={false} canNext={canNext} onBack={() => {}} onNext={() => go(2)} />
    </section>
  );
}
