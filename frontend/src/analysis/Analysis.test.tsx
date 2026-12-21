// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { LoadResponse } from "../types";
import { useWizardStore } from "../wizard/wizardStore";
import Analysis from "./Analysis";
import { heat, type Snapshot, type Stats } from "./score";

const city = {
  city_id: "example",
  map_view: {
    width: 120, height: 80, cell: 10, current_roads: [], region: [[0, 0]],
    buildings: ["Farm", "Forge", "Unknown"].map((name, id) => ({
      name, id, x: id * 20, y: 0, w: 20, h: 20, size: "2×2",
    })),
  },
} as unknown as LoadResponse;
const farm: Stats = [2, 2, false, false, [0, 1, 1, 5]];
const forge: Stats = [2, 2, false, false, [0, 4]];
const data: Snapshot = {
  version: "2026-01-01", era: "IronAge", metrics: ["forge_points", "goods"],
  presets: {
    well_rounded_farmer: { mode: "normalised", weights: { forge_points: 1 } },
    player_ranking_points: { mode: "classic", weights: { goods: 1 } },
  },
  buildings: {
    0: { era: "IronAge", stats: farm }, 1: { era: "IronAge", stats: forge },
    2: { era: "IronAge", reason: "missingStats" },
  },
  reference: [farm, forge, [2, 2, true, false, [0, 20]]],
};
const tile = (id: number) => document.querySelector('[data-building="' + id + '"]')!;
const request = vi.fn();

beforeEach(() => {
  useWizardStore.getState().setLang("en");
  // jsdom does not implement native modal focus management.
  Object.assign(HTMLDialogElement.prototype, {
    showModal(this: HTMLDialogElement) { this.open = true; },
    close(this: HTMLDialogElement) { this.open = false; },
  });
  vi.stubGlobal("fetch", request.mockResolvedValue({ ok: true, json: async () => data }));
});
afterEach(() => {
  cleanup();
  localStorage.clear();
  request.mockReset();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("reranks the original city locally and explains unscored tiles", async () => {
  const before = JSON.stringify(city);
  render(<Analysis city={city} close={() => {}} />);
  await screen.findByText("2 of 3 buildings scored");
  expect(tile(2).getAttribute("fill")).toBe(heat(null));
  fireEvent.change(screen.getByLabelText("Compare with"), { target: { value: "city" } });
  expect(tile(1).getAttribute("fill")).toBe(heat(100));
  fireEvent.change(screen.getByLabelText("Playstyle"), { target: { value: "player_ranking_points" } });
  expect(tile(1).getAttribute("fill")).toBe(heat(0));
  fireEvent.change(screen.getByLabelText("Rank by"), { target: { value: "total" } });
  fireEvent.click(screen.getByText("Unknown"));
  screen.getByText(/No matching statistics/);
  const map = screen.getByRole("img");
  const initial = map.getAttribute("viewBox");
  fireEvent.click(screen.getByText("Locate"));
  expect(map.getAttribute("viewBox")).not.toBe(initial);
  expect(request).toHaveBeenCalledTimes(1);
  expect(JSON.stringify(city)).toEqual(before);
});

it("persists changed weights and restores defaults", async () => {
  render(<Analysis city={city} close={() => {}} />);
  fireEvent.click(await screen.findByText("Edit weights"));
  fireEvent.change(screen.getByLabelText("FPs"), { target: { value: "2.5" } });
  fireEvent.click(screen.getByText("Apply"));
  screen.getByText("Balanced farmer *");
  fireEvent.click(screen.getByText("Edit weights"));
  expect((screen.getByLabelText("FPs") as HTMLInputElement).value).toBe("2.5");
  fireEvent.click(screen.getByText("Reset preset"));
  fireEvent.click(screen.getByText("Apply"));
  screen.getByText("Balanced farmer");
  expect(request).toHaveBeenCalledTimes(1);
});

it("can retry in French when the first local snapshot is still downloading", async () => {
  useWizardStore.getState().setLang("fr");
  request.mockResolvedValueOnce({ ok: false, status: 503 });
  render(<Analysis city={city} close={() => {}} />);
  fireEvent.click(await screen.findByText("Réessayer"));
  await screen.findByText("Modifier les poids");
  screen.getByRole("dialog", { name: "Efficacité des bâtiments" });
  expect(request).toHaveBeenCalledTimes(2);
});
