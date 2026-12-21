import { useAnalysis } from "./analysis/useAnalysis";
import { AnalysisButton } from "./analysis/AnalysisButton";
import { useEffect, useState } from "react";
import { Sidebar } from "./components/Sidebar";
import { AppVersion } from "./components/AppVersion";
import { CityMap } from "./components/CityMap";
import { useCityStore } from "./stores/cityStore";
import { useSettingsStore } from "./stores/settingsStore";
import { SettingsDialog } from "./wizard/SettingsDialog";
import { LiveTrace, RunSummary } from "./wizard/components/RunTraceView";
import { OverviewTable } from "./wizard/components/OverviewTable";
import { probedCount } from "./wizard/trace";
import { useT } from "./wizard/wizardStore";

/** What the current run tried, live, or the summary of the last one. */
function RunInsight() {
  const job = useCityStore((s) => s.job);
  const city = useCityStore((s) => s.city);
  if (!job?.trace) return null;
  const startRoads = city?.stats?.roads ?? null;
  return (
    <div className="panel">
      {job.state === "running" && <h3>What the search tries</h3>}
      {job.state === "running"
        ? <LiveTrace trace={job.trace} elapsed={job.elapsed} timeBoxS={job.timeBoxS ?? job.elapsed}
            startRoads={startRoads} />
        : <RunSummary open report={{
            trace: job.trace, elapsed: job.elapsed, stopped: !!job.stopped,
            probed: probedCount(job.result), startRoads,
          }} />}
    </div>
  );
}

function Overview() {
  const city = useCityStore((s) => s.city);
  const optimized = useCityStore((s) => s.optimized);
  const view = city?.map_view;
  if (!view) return null;
  return (
    <div className="panel">
      <OverviewTable
        view={view}
        before={{ buildings: view.buildings, roads: view.current_roads }}
        after={optimized ? { buildings: optimized.buildings, roads: optimized.roads }
          : { buildings: view.buildings, roads: view.current_roads }}
      />
    </div>
  );
}

export function App() {
  const t = useT();
  const city = useCityStore((s) => s.city);
  const analysis = useAnalysis(city);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const loadSettings = useSettingsStore((s) => s.load);
  useEffect(() => { void loadSettings(); }, [loadSettings]);
  return (
    <div className="adv">
      <header className="adv-header">
        <h1>FoE City Planner<AppVersion /><small>advanced mode</small></h1>
        <div className="adv-tools">
          <a href="/">Simple mode</a>
          <AnalysisButton analysis={analysis} />
          <button type="button" onClick={() => setSettingsOpen(true)}>{t("settings.open")}</button>
        </div>
      </header>
      <div className="app">
        <Sidebar />
        <main className="main">
          {city ? (
            <>
              <div className="map-card"><CityMap analysis={analysis} tr={t} /></div>
              <div className="insight-row">
                <RunInsight />
                <Overview />
              </div>
            </>
          ) : <div className="empty">Load a city to begin.</div>}
        </main>
      </div>
      {settingsOpen && <SettingsDialog onClose={() => setSettingsOpen(false)} />}
    </div>
  );
}
