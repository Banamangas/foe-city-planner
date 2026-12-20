// The "For bug reports" text in Settings: what the server knows (/api/about) plus what only the
// page knows (window or browser, screen). Always in English, whatever the app's language, so
// whoever reads the report can read it. Holds no city and no name.

export type About = {
  app: { version: string; commit: string; built_at: string; packaged: boolean; desktop: boolean };
  system: { os: string; arch: string; cpus: number | null; memory_gb: number | null; python: string };
  search: { workers: number; threads: number; low_spec_warning: boolean };
  libraries: Record<string, string | null>;
  building_list: { built_at: string; source: string; updates_off: boolean };
  settings: Record<string, unknown>;
  data_folder: string | null;
  log: string[];
};

export type PageInfo = {
  appWindow: boolean;
  userAgent: string;
  screen: string;
  viewport: string;
  language: string;
  appLanguage: string;
};

export function pageInfo(appLanguage: string): PageInfo {
  const dpr = window.devicePixelRatio || 1;
  return {
    appWindow: Boolean(window.pywebview),
    userAgent: navigator.userAgent,
    screen: `${window.screen?.width ?? "?"}x${window.screen?.height ?? "?"} at ${dpr}x`,
    viewport: `${window.innerWidth}x${window.innerHeight}`,
    language: navigator.language,
    appLanguage,
  };
}

const orUnknown = (v: unknown) => (v === null || v === undefined || v === "" ? "unknown" : String(v));

export function formatReport(a: About, p: PageInfo): string {
  const version = [a.app.version, a.app.commit && `commit ${a.app.commit}`, a.app.built_at && `built ${a.app.built_at}`]
    .filter(Boolean).join(", ");
  const kind = !a.app.desktop ? "web server" : a.app.packaged ? "desktop app" : "desktop app from source";
  const libs = Object.entries(a.libraries).map(([k, v]) => `${k} ${orUnknown(v)}`).join(", ");
  const settings = Object.entries(a.settings).map(([k, v]) => `${k}=${String(v)}`).join(", ");
  const lines = [
    "FoE City Planner bug report info",
    `App: ${version} (${kind})`,
    `Shown in: ${p.appWindow ? "app window" : "browser"}`,
    `System: ${a.system.os}, ${a.system.arch}`,
    `CPU threads: ${orUnknown(a.system.cpus)}, memory: ${a.system.memory_gb === null ? "unknown" : `${a.system.memory_gb} GB`}`,
    `Search: ${a.search.workers} worker(s), ${a.search.threads} thread(s)${a.search.low_spec_warning ? ", low-spec warning shown" : ""}`,
    `Building list: ${orUnknown(a.building_list.built_at)} (${a.building_list.source}${a.building_list.updates_off ? ", updates off" : ""})`,
    `Settings: ${settings || "none"}`,
    `Screen: ${p.screen}, window ${p.viewport}`,
    `Language: app ${p.appLanguage}, system ${p.language}`,
    `Engine: ${p.userAgent}`,
    `Python ${a.system.python}, ${libs}`,
  ];
  if (a.data_folder) lines.push(`Data folder: ${a.data_folder}`);
  if (a.log.length) lines.push("", `Last ${a.log.length} lines of app.log:`, ...a.log);
  return lines.join("\n");
}

/** Copies `text`; the old execCommand route covers windows where the clipboard API is refused. */
export async function copyText(text: string, area?: HTMLTextAreaElement | null): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    /* fall through */
  }
  if (!area) return false;
  area.focus();
  area.select();
  try {
    return document.execCommand("copy");
  } catch {
    return false;
  }
}
