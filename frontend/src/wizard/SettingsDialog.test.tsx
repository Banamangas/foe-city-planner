// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppVersion } from "../components/AppVersion";
import { BuildingPicture } from "../components/BuildingPicture";
import { useSettingsStore } from "../stores/settingsStore";
import { SettingsDialog } from "./SettingsDialog";
import { useWizardStore } from "./wizardStore";

let state = { pictures: true, pictures_cached: { count: 3, bytes: 1_500_000 } };
const about = {
  app: { version: "1.2.3", commit: "abc1234", built_at: "2026-12-20", packaged: true, desktop: true },
  system: { os: "Windows 11 (10.0.22631)", arch: "AMD64", cpus: 8, memory_gb: 15.8, python: "3.12.8" },
  search: { workers: 3, threads: 6, low_spec_warning: false },
  libraries: { ortools: "9.15", pywebview: "6.2.1" },
  building_list: { built_at: "2026-12-19T03:00:00Z", source: "downloaded", updates_off: false },
  settings: { pictures: true },
  data_folder: "~/AppData/Local/foe-city-planner",
  log: ["2026-12-20 INFO desktop: serving on http://127.0.0.1:5123/"],
};
const fetchMock = vi.fn(async (path: string, init?: RequestInit) => {
  if (path === "/api/about") return { ok: true, json: async () => about } as Response;
  if (init?.method === "PUT") state = { ...state, ...JSON.parse(String(init.body)) };
  if (init?.method === "DELETE") state = { ...state, pictures_cached: { count: 0, bytes: 0 } };
  return { ok: true, json: async () => state } as Response;
});

beforeEach(() => {
  useWizardStore.getState().setLang("en");
  vi.stubGlobal("fetch", fetchMock);
  useSettingsStore.setState({ loaded: false, pictures: false, usage: null, version: "" });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); fetchMock.mockClear(); });

describe("SettingsDialog", () => {
  it("shows the stored choice and usage, turns pictures off and deletes them", async () => {
    render(<SettingsDialog onClose={() => undefined} />);
    const box = screen.getByLabelText("Show building pictures") as HTMLInputElement;
    await waitFor(() => expect(box.checked).toBe(true));
    expect(screen.getByTestId("pictures-usage").textContent).toBe("Pictures kept on this computer: 3 (1.5 MB)");
    fireEvent.click(box);
    await waitFor(() => expect(useSettingsStore.getState().pictures).toBe(false));
    fireEvent.click(screen.getByText("Delete downloaded pictures"));
    await waitFor(() => expect(useSettingsStore.getState().usage?.count).toBe(0));
  });
});

describe("bug report info", () => {
  it("shows the version, system and log, and copies them", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    render(<SettingsDialog onClose={() => undefined} />);
    const area = await screen.findByTestId("bug-report-text") as HTMLTextAreaElement;
    expect(area.value).toContain("App: 1.2.3, commit abc1234, built 2026-12-20 (desktop app)");
    expect(area.value).toContain("System: Windows 11 (10.0.22631), AMD64");
    expect(area.value).toContain("CPU threads: 8, memory: 15.8 GB");
    expect(area.value).toContain("Shown in: browser");
    expect(area.value).toContain("serving on http://127.0.0.1:5123/");
    fireEvent.click(screen.getByText("Copy"));
    await waitFor(() => expect(screen.getByText("Copied.")).toBeTruthy());
    expect(writeText).toHaveBeenCalledWith(area.value);
  });
});

describe("AppVersion", () => {
  it("shows the release version once the server answers, or dev", async () => {
    state = { ...state, version: "1.0.4" } as typeof state;
    render(<AppVersion />);
    expect(screen.queryByTestId("app-version")).toBeNull();
    await useSettingsStore.getState().load();
    expect((await screen.findByTestId("app-version")).textContent).toBe("v1.0.4");
    useSettingsStore.setState({ version: "dev" });
    await waitFor(() => expect(screen.getByTestId("app-version").textContent).toBe("dev"));
  });
});

describe("BuildingPicture", () => {
  it("renders nothing while pictures are off", () => {
    const { container } = render(<BuildingPicture cityentityId="W_A" />);
    expect(container.querySelector("img")).toBeNull();
  });
  it("points at the local picture route when on", () => {
    useSettingsStore.setState({ pictures: true });
    const { container } = render(<BuildingPicture cityentityId="W_A b" />);
    expect(container.querySelector("img")!.getAttribute("src")).toBe("/api/picture/W_A%20b");
  });
});
