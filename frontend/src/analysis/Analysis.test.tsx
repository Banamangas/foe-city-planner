// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { EditReport, LoadResponse } from "../types";
import { useWizardStore } from "../wizard/wizardStore";
import { useEffect } from "react";
import { useCityStore } from "../stores/cityStore";
import { CityMap } from "../components/CityMap";
import { BuildingsStep } from "../wizard/steps/BuildingsStep";
import Analysis from "./Analysis";
import { useAnalysis } from "./useAnalysis";
import * as api from "../api";
import { heat, type Snapshot, type Stats } from "./score";

const city = {
  city_id: "example",
  buildings: [0, 1, 2].map(entity_id => ({ entity_id, is_townhall: entity_id === 2 })),
  map_view: {
    width: 120, height: 80, cell: 10, current_roads: [], region: [[0, 0], [50, 10]], origin: [0, 0],
    palette: { background: "white", region: "tan", border: "black", plain_building: "blue" },
    buildings: ["Farm", "Forge", "Unknown"].map((name, id) => ({
      name, id, townhall: id === 2, x: id * 20, y: 0, w: 20, h: 20, size: "2×2",
    })),
  },
} as unknown as LoadResponse;
function OpenAnalysis() {
  const analysis = useAnalysis(city);
  useEffect(() => { analysis.load(); }, []);
  return <Analysis analysis={analysis} close={() => {}} />;
}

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
  vi.spyOn(api, "apiProduction").mockRejectedValue(new Error("no_statistics"));
  vi.stubGlobal("fetch", request.mockResolvedValue({ ok: true, json: async () => data }));
});
afterEach(() => {
  cleanup();
  useCityStore.getState().reset();
  localStorage.clear();
  request.mockReset();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("reranks the original city locally and explains unscored tiles", async () => {
  const before = JSON.stringify(city);
  render(<OpenAnalysis />);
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
  render(<OpenAnalysis />);
  fireEvent.click(await screen.findByText("Edit weights"));
  fireEvent.change(screen.getByRole("spinbutton", { name: "FPs" }), { target: { value: "2.5" } });
  fireEvent.click(screen.getByText("Apply"));
  screen.getByText("Balanced farmer *");
  fireEvent.click(screen.getByText("Edit weights"));
  expect((screen.getByRole("spinbutton", { name: "FPs" }) as HTMLInputElement).value).toBe("2.5");
  fireEvent.click(screen.getByText("Reset preset"));
  fireEvent.click(screen.getByText("Apply"));
  screen.getByText("Balanced farmer");
  expect(request).toHaveBeenCalledTimes(1);
});

it("can retry in French when the first local snapshot is still downloading", async () => {
  useWizardStore.getState().setLang("fr");
  request.mockResolvedValueOnce({ ok: false, status: 503 });
  render(<OpenAnalysis />);
  fireEvent.click(await screen.findByText("Réessayer"));
  await screen.findByText("Modifier les poids");
  screen.getByRole("dialog", { name: "Efficacité des bâtiments" });
  expect(request).toHaveBeenCalledTimes(2);
});

// Exercise the actual editor, including the canvas paint commands and hit
// testing. Only the drawing surface and network are simulated in jsdom.
function editor(input = city, content = <BuildingsStep />) {
  const tiles = new Map<number, { color: string; alpha: number }>();
  const context = {
    fillStyle: "", globalAlpha: 1,
    fillRect(x: number, _y: number, w: number) {
      if (w === 20) tiles.set(x, { color: this.fillStyle, alpha: this.globalAlpha });
    },
    setTransform() {}, strokeRect() {}, save() {}, restore() {}, stroke() {},
    beginPath() {}, rect() {}, clip() {}, moveTo() {}, lineTo() {}, closePath() {}, fill() {},
  };
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(context as unknown as CanvasRenderingContext2D);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  useCityStore.getState().setCity(input);
  const { container } = render(content);
  const canvas = container.querySelector("canvas")!;
  // The initial 900×640 canvas fits a 6×2 region with a 20px margin.
  function click(x: number) {
    fireEvent.mouseDown(canvas, { clientX: x, clientY: 320 });
    fireEvent.mouseUp(canvas, { clientX: x, clientY: 320 });
  }
  return { canvas, tiles, click };
}

const gbCity = {
  ...city,
  buildings: city.buildings.map(b => b.entity_id === 1 ? { ...b, name: "Tower", cityentity_id: "X_Test" } : b),
};

it("inspects a Great Building without imported effects and leaves the draft unchanged", () => {
  const { click } = editor(gbCity);
  const draft = useCityStore.getState().edits;
  click(450);
  const dialog = within(screen.getByRole("dialog", { name: "Tower" }));
  dialog.getByText("Unknown level");
  dialog.getByText(/Some bonuses are missing/);
  expect(useCityStore.getState().edits).toBe(draft);
});

it.each([true, false])("shows the inspection hint only on an editable map without scoring (editable=%s)", editable => {
  const input = { ...gbCity, great_buildings: {
    "1": { level: null, max_level: null, source: "cityData", partial: true, effects: [] },
  } };
  const { canvas, click } = editor(input, <CityMap editable={editable} />);
  fireEvent.mouseMove(canvas, { clientX: 450, clientY: 320 });
  screen.getByText(/Unknown level/);
  expect(!!screen.queryByText(/View bonuses/)).toBe(editable);
  click(450);
  expect(!!screen.queryByRole("dialog")).toBe(editable);
});

it("shows details with the mouse or the keyboard without storing anything", async () => {
  vi.mocked(api.apiProduction).mockResolvedValue({
    metrics: ["forge_points", "Population"], resources: [], sources: {}, unknown: [], era: "IronAge",
    buildings: { "0": { era: "IronAge", stats: [0, 10, 1, 25], production: [["forge_points", 10, 12]], gives: [["fp", 5]] } },
  } as never);
  const { canvas, click } = editor({ ...city });
  const draft = useCityStore.getState().edits;
  await act(async () => {});
  fireEvent.keyDown(canvas, { key: "ArrowRight" });
  screen.getByText(/10 → 12/);
  fireEvent.keyDown(canvas, { key: "Enter" });
  let dialog = within(screen.getByRole("dialog", { name: "Farm" }));
  dialog.getByTitle("Population");
  dialog.getByText("5%");
  fireEvent.click(dialog.getByText("Close"));
  fireEvent.click(screen.getByText("See details"));
  click(450);
  dialog = within(screen.getByRole("dialog", { name: "Forge" }));
  dialog.getByText("No matching statistics for this building and era.");
  expect(useCityStore.getState().edits).toBe(draft);
  fireEvent.click(dialog.getByText("Close"));
  fireEvent.click(screen.getByText("Store", { selector: ".switch button" }));
  click(450);
  expect(useCityStore.getState().edits.remove).toEqual([1]);
});

it("sorts the icons of a playstyle by weight and follows edited weights", async () => {
  render(<OpenAnalysis />);
  const summary = within(await screen.findByRole("region", { name: "What this playstyle rewards" }));
  const group = (name: string) => within(summary.getByText(name).parentElement!);
  group("High").getByRole("button", { name: "Forge Points" });
  fireEvent.click(group("Ignored").getByRole("button", { name: "Goods" }));
  expect(summary.getByRole("status").textContent).toContain("Goods 0");
  fireEvent.click(screen.getByText("Edit weights"));
  fireEvent.change(screen.getByRole("spinbutton", { name: "Goods" }), { target: { value: "0.2" } });
  group("Medium").getByRole("button", { name: "Goods" });
  fireEvent.click(summary.getByText("Show names"));
  summary.getByText("Forge Points");
  expect(localStorage.getItem("foeopt.statNames")).toBe("1");
});

it("paints the same ranks as the dialog and lets players remove and restore the exact instance", async () => {
  const { canvas, tiles, click } = editor();
  expect(request).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("Colours"), { target: { value: "score" } });
  fireEvent.change(await screen.findByLabelText("Compare with"), { target: { value: "city" } });
  expect(tiles.get(0)?.color).toBe(heat(0));
  expect(tiles.get(20)?.color).toBe(heat(100));
  expect(tiles.get(40)?.color).toBe(heat(null));
  fireEvent.change(screen.getByLabelText("Playstyle"), { target: { value: "player_ranking_points" } });
  expect(tiles.get(0)?.color).toBe(heat(100));
  fireEvent.mouseMove(canvas, { clientX: 450, clientY: 320 });
  screen.getByText(/Percentile 0/);
  click(450);
  expect(useCityStore.getState().edits.remove).toEqual([1]);
  expect(tiles.get(20)).toEqual({ color: heat(0), alpha: 0.25 });
  click(740); // Town Hall
  expect(useCityStore.getState().edits.remove).toEqual([1]);
  click(450);
  expect(useCityStore.getState().edits.remove).toEqual([]);
  expect(tiles.get(20)?.alpha).toBe(1);

  fireEvent.click(screen.getByText("Analyze city"));
  const dialog = within(await screen.findByRole("dialog"));
  expect((dialog.getByLabelText("Playstyle") as HTMLSelectElement).value).toBe("player_ranking_points");
  expect(tile(0).getAttribute("fill")).toBe(tiles.get(0)?.color);
  dialog.getByText("Compared with 2 buildings and chains");
  fireEvent.click(dialog.getByText("Edit weights"));
  fireEvent.change(dialog.getByRole("spinbutton", { name: "FPs" }), { target: { value: "10" } });
  fireEvent.click(dialog.getByText("Apply"));
  fireEvent.click(dialog.getByText(/Close/));
  expect(tiles.get(0)?.color).toBe(heat(0));
  screen.getByText("Player ranking points *");
  expect(request).toHaveBeenCalledTimes(1);
});

it("rescores a chain in place when a piece is removed and restores it with a second click", async () => {
  request.mockResolvedValue({ ok: true, json: async () => ({ ...data,
    reference: [...data.reference, [2, 2, false, false, [0, 2.7]]], buildings: {
    0: { ...data.buildings[0], group: "0" }, 1: { ...data.buildings[1], group: "0" },
    2: { ...data.buildings[1], group: "0" },
  } }) });
  const { canvas, tiles, click } = editor();
  fireEvent.change(screen.getByLabelText("Colours"), { target: { value: "score" } });
  await screen.findByLabelText("Playstyle");
  const before = tiles.get(0)?.color;
  fireEvent.mouseMove(canvas, { clientX: 450, clientY: 320 });
  screen.getByText(/3.75 → 3.125 per tile/);
  click(450);
  // The tooltip stays open and the rest of the chain takes its new colour.
  screen.getByText("3.125");
  screen.getByText(/With this piece back · 3.125 → 3.75 per tile/);
  screen.getByText(/removed \(click to keep\)/);
  expect(tiles.get(20)?.alpha).toBe(0.25);
  expect(tiles.get(0)?.color).not.toBe(before);
  expect(tiles.get(0)?.color).toBe(tiles.get(40)?.color);
  act(() => useCityStore.getState().setEditReport({
    removed: [1], to_store: [], added: [], cascades: [], not_composable: [], space: { fits_without_roads: true },
    reattached: [{ removed: 1, moved: [2], to: 0, to_name: "Farm", ok: true, offset: [-2, 0] }],
  } as unknown as EditReport));
  screen.getByText("Farm: the remaining pieces of this chain will be reconnected when you optimize.");
  expect([...tiles.keys()].sort((a, b) => a - b)).toEqual([0, 20, 40]);
  fireEvent.mouseMove(canvas, { clientX: 160, clientY: 320 });
  screen.getByText(/Chain of 2/);
  click(450);
  expect(useCityStore.getState().edits.remove).toEqual([]);
  expect(tiles.get(0)?.color).toBe(before);
  expect(screen.queryByText(/will be reconnected/)).toBeNull();
});

it("retries a missing snapshot in French and leaves normal colours available", async () => {
  useWizardStore.getState().setLang("fr");
  request.mockResolvedValueOnce({ ok: false, status: 503 });
  const { tiles } = editor();
  fireEvent.change(screen.getByLabelText("Couleurs"), { target: { value: "score" } });
  fireEvent.click(await screen.findByText("Réessayer"));
  await screen.findByLabelText("Style de jeu");
  fireEvent.change(screen.getByLabelText("Couleurs"), { target: { value: "road" } });
  expect(tiles.get(0)?.color).toBe("blue");
  expect(request).toHaveBeenCalledTimes(2);
});

it("excludes protected buildings from coverage and filters the ranking", async () => {
  request.mockResolvedValueOnce({ ok: true, json: async () => ({ ...data, buildings: {
    ...data.buildings, 1: { reason: "missingEra" }, 2: { reason: "protected" },
  } }) });
  render(<OpenAnalysis />);
  await screen.findByText("1 of 2 buildings scored");
  screen.getByText("1 protected · 0 missing stats · 1 unknown era");
  fireEvent.click(screen.getByText("Show unscored"));
  expect(document.querySelectorAll(".ea-list button")).toHaveLength(1);
  expect(document.querySelector(".ea-list")?.textContent).toContain("Forge");
  fireEvent.click(screen.getByText("Show all"));
  expect(document.querySelectorAll(".ea-list button")).toHaveLength(3);
});

it("shows a shared chain colour with the individual removal estimate on both maps", async () => {
  request.mockResolvedValueOnce({ ok: true, json: async () => ({ ...data, buildings: {
    0: { ...data.buildings[0], group: "0" }, 1: { ...data.buildings[1], group: "0" },
    2: { era: "IronAge", reason: "chainLoose" },
  } }) });
  const { canvas, tiles } = editor();
  fireEvent.change(screen.getByLabelText("Colours"), { target: { value: "score" } });
  await screen.findByLabelText("Playstyle");
  expect(tiles.get(0)?.color).toBe(tiles.get(20)?.color);
  expect(tiles.get(40)?.color).toBe(heat(null));
  fireEvent.mouseMove(canvas, { clientX: 450, clientY: 320 });
  screen.getByText(/3.125 → 1.25 per tile/);
  expect(tiles.get(0)?.alpha).toBe(1);
  expect(tiles.get(40)?.alpha).toBeLessThan(1);
  fireEvent.mouseLeave(canvas);
  expect(tiles.get(40)?.alpha).toBe(1);
  expect(useCityStore.getState().edits.remove).toEqual([]);
  fireEvent.click(screen.getByText("Analyze city"));
  const dialog = within(await screen.findByRole("dialog"));
  expect(tile(0).getAttribute("fill")).toBe(tile(1).getAttribute("fill"));
  fireEvent.click(dialog.getByText("Forge"));
  dialog.getByText(/This building contributes 20 points over 4 tiles/);
  dialog.getByText(/Main building · Farm/);
  const table = dialog.getByRole("table", { name: /Without this piece/ });
  expect(Array.from(table.querySelectorAll("tbody tr"), tr =>
    Array.from(tr.children, c => c.textContent))).toEqual([
    ["Total score", "25", "5", "−20"],
    ["Effective area", "8", "4", "−4"],
    ["Score per tile", "3.125", "1.25", "−60%"],
  ]);
  expect(document.querySelectorAll('[data-chain-role="head"]')).toHaveLength(1);
  expect(document.querySelectorAll('[data-chain-role="link"]')).toHaveLength(1);
  expect(Number(tile(2).getAttribute("opacity"))).toBeLessThan(1);
  fireEvent.click(dialog.getByText("Farm"));
  expect(dialog.queryByText(/Without this piece/)).toBeNull();
  dialog.getByText(/Removing the main building/);
  fireEvent.click(dialog.getByText("Show unscored"));
  dialog.getByText(/Disconnected chain piece/);
  expect(document.querySelector("[data-chain-role]")).toBeNull();
  expect(tile(0).getAttribute("opacity")).toBe("1");
});

it("continues keyboard inspection from the last building after closing details", () => {
  const { canvas } = editor({ ...city });
  const draft = useCityStore.getState().edits;
  for (const name of ["Farm", "Forge"]) {
    fireEvent.keyDown(canvas, { key: "ArrowRight" });
    fireEvent.keyDown(canvas, { key: "Enter" });
    const dialog = within(screen.getByRole("dialog", { name }));
    fireEvent.click(dialog.getByText("Close"));
  }
  expect(useCityStore.getState().edits).toBe(draft);
});

it("shows indirect impact and exact resource weights on focus and after edits", async () => {
  request.mockResolvedValueOnce({ ok: true, json: async () => ({ ...data, boostPeaks: { forge_points: 5 } }) });
  render(<OpenAnalysis />);
  const region = within(await screen.findByRole("region", { name: "What this playstyle rewards" }));
  const bonus = within(region.getByText("Medium").parentElement!).getByRole("button", { name: /Boost given.*Forge Points/i });
  fireEvent.focus(bonus);
  expect(region.getByRole("status").textContent).toContain("FPs 1");
  fireEvent.click(screen.getByText("Edit weights"));
  fireEvent.change(screen.getByRole("spinbutton", { name: "FPs" }), { target: { value: "0" } });
  within(region.getByText("Ignored").parentElement!).getByRole("button", { name: /Boost given.*Forge Points/i });
});

it("refreshes the score snapshot with current bonus entries and keeps local choices", async () => {
  useCityStore.getState().setCity(city);
  render(<OpenAnalysis />);
  await screen.findByText("2 of 3 buildings scored");
  fireEvent.change(screen.getByLabelText("Compare with"), { target: { value: "city" } });
  fireEvent.change(screen.getByLabelText("Rank by"), { target: { value: "total" } });
  const bonusInputs = { revision: "rev", values: { "7:0": 123 } };
  act(() => useCityStore.setState({ bonusInputs }));
  expect(screen.queryByText("2 of 3 buildings scored")).toBeNull();
  await screen.findByText("2 of 3 buildings scored");
  expect(request).toHaveBeenLastCalledWith("/api/cities/example/efficiency",
    expect.objectContaining({ method: "POST", body: JSON.stringify(bonusInputs) }));
  expect((screen.getByLabelText("Rank by") as HTMLSelectElement).value).toBe("total");
  expect((screen.getByLabelText("Compare with") as HTMLSelectElement).value).toBe("city");
});

it("shows Ally rooms without statistics and records occupancy without editing the city", async () => {
  const input = { ...city, buildings: city.buildings.map(b => b.entity_id === 0 ?
    { ...b, name: "Farm", ally_rooms: [{ role: "military", rarity: "rare" }] } : b) };
  const { canvas } = editor(input);
  const draft = useCityStore.getState().edits;
  await act(async () => {});
  fireEvent.keyDown(canvas, { key: "ArrowRight" });
  screen.getByText(/Ally room 1 · Military · Rare · Occupancy unknown/);
  fireEvent.keyDown(canvas, { key: "Enter" });
  const dialog = within(screen.getByRole("dialog"));
  fireEvent.change(dialog.getByRole("combobox", { name: /Farm #0 · Ally room 1/ }), { target: { value: "occupied" } });
  fireEvent.click(dialog.getByText("Close"));
  expect(useCityStore.getState().edits).toBe(draft);
  expect(useCityStore.getState().roomStatus).toEqual({ "0:0": "occupied" });
  expect(api.apiProduction).toHaveBeenCalledTimes(1);
});

it("explains the boosts received by the selected copy on the analysis map", async () => {
  vi.mocked(api.apiProduction).mockResolvedValue({
    metrics: [], era: "IronAge", unknown: [],
    resources: [{ key: "forge_points", boost: "fp", percent: 5 }, { key: "coins", boost: "coins", percent: 50 }],
    sources: { fp: [["1", 2], ["2", 3]], coins: [["3", 50]] },
    buildings: { "0": { era: "IronAge", production: [["forge_points", 1, 1]], receives: ["fp"] } },
  } as never);
  const input = { ...city, buildings: city.buildings.map(b => ({ ...b, name: b.entity_id ? "Spire" : "Farm" })) };
  const { canvas } = editor(input);
  const draft = useCityStore.getState().edits;
  await act(async () => {});
  fireEvent.keyDown(canvas, { key: "ArrowRight" });
  screen.getByText(/1 → 1 \(5%\)/);
  fireEvent.click(screen.getByText("Analyze city"));
  await screen.findByText("2 of 3 buildings scored");
  fireEvent.click(screen.getByText("Farm", { selector: ".ea-list span" }));
  fireEvent.click(screen.getByText("See details", { selector: ".ea-panel button" }));
  const detail = within(screen.getByRole("dialog", { name: "Farm" }));
  fireEvent.click(await detail.findByText("Forge Points", { selector: "summary" }));
  detail.getByText("2x Spire: 5%");
  expect(detail.queryByText(/50%/)).toBeNull();
  fireEvent(screen.getByRole("dialog", { name: "Farm" }), new Event("cancel"));
  expect(screen.queryByRole("dialog", { name: "Farm" })).toBeNull();
  screen.getByText("2 of 3 buildings scored");
  expect(useCityStore.getState().edits).toBe(draft);
});

it("shows the chain's own collection schedule without loading playstyle scores", async () => {
  const input = { ...city, buildings: city.buildings.map(b => ({ ...b, name: b.entity_id ? "Head" : "Farm", chain_main: 1 })) };
  vi.mocked(api.apiProduction).mockResolvedValue({
    metrics: [], resources: [], sources: {}, unknown: [], era: "IronAge",
    buildings: { "0": { era: "IronAge", production: [["medals", 7, 7]], boost_exempt: true },
      "1": { era: "IronAge", cycle_seconds: 604800 } },
  } as never);
  const { canvas } = editor(input);
  fireEvent.keyDown(canvas, { key: "ArrowRight" });
  fireEvent.keyDown(canvas, { key: "Enter" });
  const detail = within(screen.getByRole("dialog", { name: "Farm" }));
  await detail.findByText("One collection every 7 days");
  detail.getByText(/Main building · Head/);
  detail.getByText(/Production boosts do not apply/);
  expect(detail.queryByText("Boosts received")).toBeNull();
});

it("shows only the explicit combined boost on both maps and their building inspectors", async () => {
  vi.mocked(api.apiProduction).mockResolvedValue({
    metrics: ["Blue GBG Attack", "Blue GBG Defense", "Red Attack", "Red Defense"], resources: [],
    buildings: { "0": { era: "IronAge", stats: [0, 50, 1, 50, 2, 20, 3, 20],
      combat_groups: [["fierce_resistance", "battleground", 50, [0, 1]]] } },
  } as never);
  const { canvas } = editor({ ...city });
  const check = (selector: string) => {
    const node = document.querySelector(selector)!;
    const label = within(node as HTMLElement).getByRole("img", { name: "Attack and defense · Defending army · Guild Battlegrounds" });
    expect(label.querySelector(".combat-badge")).toBeTruthy();
    expect(node.textContent?.match(/50%/g)).toHaveLength(1);
    expect(node.textContent?.match(/20%/g)).toHaveLength(2);
  };
  await act(async () => {});
  fireEvent.keyDown(canvas, { key: "ArrowRight" });
  check(".citymap-tip");
  fireEvent.keyDown(canvas, { key: "Enter" });
  check(".gb-dialog");
  fireEvent.click(screen.getByText("Close", { selector: ".gb-dialog button" }));
  fireEvent.click(screen.getByText("Analyze city"));
  await screen.findByText("2 of 3 buildings scored");
  fireEvent.pointerMove(tile(0));
  check(".ea-tip");
  fireEvent.click(screen.getByText("Farm", { selector: ".ea-list span" }));
  fireEvent.click(screen.getByText("See details", { selector: ".ea-panel button" }));
  check(".gb-dialog");
});
