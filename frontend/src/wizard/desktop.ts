import { apiPing } from "../api";

declare global {
  interface Window {
    /** Injected by the desktop shell (pywebview); absent in a plain browser. */
    pywebview?: {
      api?: {
        set_running?: (running: boolean, title: string, message: string, quit: string, cancel: string) => unknown;
        save_file?: (filename: string, text: string) => Promise<SaveOutcome>;
      };
    };
  }
}

export const PING_INTERVAL_MS = 30_000;

/** How a save ended: written, closed by the player, or not written. */
export type SaveOutcome = "saved" | "cancelled" | "failed" | "unavailable";

function browserDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Saves a file for the player. The desktop app window blocks the page's downloads, so there the
 *  shell opens the system's "Save as" window and writes the file; a browser downloads it. Throws
 *  when the desktop app could not write the file. */
export async function saveFile(blob: Blob, filename: string): Promise<"saved" | "cancelled"> {
  const shellSave = window.pywebview?.api?.save_file;
  if (shellSave) {
    const outcome = await shellSave(filename, await blob.text());
    if (outcome === "saved" || outcome === "cancelled") return outcome;
    if (outcome === "failed") throw new Error("the file could not be written");
  }
  browserDownload(blob, filename);
  return "saved";
}

function askBeforeClosing(e: BeforeUnloadEvent): void {
  e.preventDefault();
  e.returnValue = "";
}

const runningJobs = new Set<"search" | "repack">();

/** Tells the desktop shell whether a search is running (it then asks before closing the window,
 *  with `quit`/`cancel` as the button labels where the system allows it);
 *  the browser's own "leave this page?" prompt covers the browser build. */
export function setRunningFlag(running: boolean, title: string, message: string,
                               quit = "", cancel = "", owner: "search" | "repack" = "search"): void {
  if (running) runningJobs.add(owner);
  else {
    runningJobs.delete(owner);
    if (runningJobs.size) return;
  }
  try {
    void Promise.resolve(window.pywebview?.api?.set_running?.(running, title, message, quit, cancel)).catch(() => undefined);
  } catch {
    /* the shell is closing or not ready: the browser prompt still applies */
  }
  if (running) window.addEventListener("beforeunload", askBeforeClosing);
  else window.removeEventListener("beforeunload", askBeforeClosing);
}

/** Tells the server the page is still open, now and every 30 s; returns a stop function. */
export function startPinging(): () => void {
  const ping = () => void apiPing().catch(() => undefined);
  ping();
  const id = setInterval(ping, PING_INTERVAL_MS);
  return () => clearInterval(id);
}
