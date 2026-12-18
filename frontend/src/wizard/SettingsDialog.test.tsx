// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BuildingPicture } from "../components/BuildingPicture";
import { useSettingsStore } from "../stores/settingsStore";
import { SettingsDialog } from "./SettingsDialog";
import { useWizardStore } from "./wizardStore";

let state = { pictures: true, pictures_cached: { count: 3, bytes: 1_500_000 } };
const fetchMock = vi.fn(async (_path: string, init?: RequestInit) => {
  if (init?.method === "PUT") state = { ...state, ...JSON.parse(String(init.body)) };
  if (init?.method === "DELETE") state = { ...state, pictures_cached: { count: 0, bytes: 0 } };
  return { ok: true, json: async () => state } as Response;
});

beforeEach(() => {
  useWizardStore.getState().setLang("en");
  vi.stubGlobal("fetch", fetchMock);
  useSettingsStore.setState({ loaded: false, pictures: false, usage: null });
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
