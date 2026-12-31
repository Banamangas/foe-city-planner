// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../api";
import type { LoadResponse, ProductionOverview } from "../types";
import { useWizardStore } from "../wizard/wizardStore";
import { ProductionSummary } from "./ProductionSummary";
import { useCityStore } from "../stores/cityStore";

const city = (id = "a") => ({ city_id: id, buildings: [
  { entity_id: 1, name: "Spire" }, { entity_id: 2, name: "Spire" }, { entity_id: 3, name: "Hut" },
] } as unknown as LoadResponse);
const row = (over: object) => ({ key: "forge_points", base: 100, boost: "fp", percent: 12, great: 30,
  bonus: 12, total: 142, ...over });
const overview = (over: object = {}) => ({ era: "ModernEra", resources: [row({})],
  sources: { fp: [["1", 6], ["2", 6]] }, unknown: ["3"], ...over } as unknown as ProductionOverview);

beforeEach(() => useWizardStore.getState().setLang("en"));
afterEach(() => { cleanup(); useCityStore.getState().reset(); vi.restoreAllMocks(); });

it("shows base, boost, Great Buildings and total, with the sources and what is missing", async () => {
  vi.spyOn(api, "apiProduction").mockResolvedValue(overview());
  const ui = render(<ProductionSummary city={city()} />);
  await screen.findByRole("table");
  expect([...ui.container.querySelectorAll("tbody td")].map((e) => e.textContent)).toEqual(["100", "12%", "30", "142"]);
  expect(ui.container.textContent).toContain("2x Spire: 12%");
  screen.getByText("Not fully counted (1)");
});

it("never shows an unknown boost as zero", async () => {
  vi.spyOn(api, "apiProduction").mockResolvedValue(
    overview({ resources: [row({ percent: null, bonus: null, total: null })], sources: {} }));
  const ui = render(<ProductionSummary city={city()} />);
  await screen.findByRole("table");
  expect([...ui.container.querySelectorAll("tbody td")].map((e) => e.textContent)).toEqual(["100", "?", "30", "?"]);
  screen.getByText(/don't include production boosts yet/);
});

it("ignores the answer for a previous city and explains missing statistics", async () => {
  let first!: (v: ProductionOverview) => void;
  vi.spyOn(api, "apiProduction").mockReturnValueOnce(new Promise((r) => (first = r)))
    .mockRejectedValueOnce(new Error("no_statistics"));
  const ui = render(<ProductionSummary city={city("a")} />);
  ui.rerender(<ProductionSummary city={city("b")} />);
  await screen.findByText(/statistics aren't available/);
  first(overview());
  await waitFor(() => expect(screen.queryByRole("table")).toBeNull());
});

it("uses local icons by default, keeps an accessible label and restores the name preference", async () => {
  vi.spyOn(api, "apiProduction").mockResolvedValue(overview());
  const ui = render(<ProductionSummary city={city()} />);
  const label = await screen.findByRole("rowheader", { name: "Forge Points" });
  expect(label.querySelector("img")?.getAttribute("src")).toContain("forge_points");
  expect(label.textContent).toBe("");
  const toggle = screen.getByRole("button", { name: "Show names" });
  fireEvent.click(toggle);
  expect(label.textContent?.trim()).toBe("Forge Points");
  expect(localStorage.getItem("foeopt.statNames")).toBe("1");
  fireEvent.click(toggle);
  fireEvent.error(label.querySelector("img")!);
  expect(label.textContent?.trim()).toBe("Forge Points");
  expect(ui.container.querySelector("th svg")).toBeTruthy();
});

it("shows exact reward ages, fractional averages and missing collection times on demand", async () => {
  vi.spyOn(api, "apiProduction").mockResolvedValue(overview({
    goods_by_era: [
      { key: "goods_current", era: "ModernEra", base: 2.5, great: 7, total: 10.75 },
      { key: "goods_lower", era: null, base: 1, great: 0, total: null },
    ],
    buildings: { "1": { cycle_seconds: 604800 }, "2": { cycle_seconds: 604800 } },
    cycles_unknown: ["3"],
  }));
  render(<ProductionSummary city={city()} />);
  const button = await screen.findByText("Goods by age");
  expect(button.closest("details")!.open).toBe(false);
  fireEvent.click(button);
  const table = screen.getByRole("table", { name: "Goods by age" });
  expect(table.textContent).toContain("Modern Era");
  expect(table.textContent).toContain("Unknown era");
  expect([...table.querySelectorAll(".prod-total")].map(e => e.textContent)).toEqual(["10.75", "?"]);
  screen.getByText("Unverified collection times (1)");
  screen.getByText("One collection every 7 days");
  expect(screen.getAllByText(/2x Spire/)).toHaveLength(2);
});

it("uses the French era and decimal separator", async () => {
  useWizardStore.getState().setLang("fr");
  vi.spyOn(api, "apiProduction").mockResolvedValue(overview({
    goods_by_era: [{ key: "goods_current", era: "ModernEra", base: 1.5, great: 0, total: 1.5 }],
  }));
  render(<ProductionSummary city={city()} />);
  fireEvent.click(await screen.findByText("Ressources par ère"));
  const table = screen.getByRole("table", { name: "Ressources par ère" });
  expect(table.textContent).toContain("Ère Moderne");
  expect(table.textContent).toContain("1,5");
});

it("replaces a pending total on correction and ignores a late uncorrected response", async () => {
  let first!: (v: ProductionOverview) => void;
  const apiCall = vi.spyOn(api, "apiProduction").mockReturnValueOnce(new Promise(r => { first = r; }))
    .mockResolvedValueOnce(overview({ resources: [row({ total: 181 })] }));
  const bonus = { value: null, amount: null, amount_unit: null, multiplier: false, category: "passiveBonus" as const,
    unit: "percent" as const };
  const upload: LoadResponse = { ...city(), bonus_revision: "rev", great_buildings: { "1": {
    source: "cityData", level: 10, max_level: null, partial: true,
    effects: [
      { ...bonus, type: "goods_production_boost", target: null,
        gap: { field: "value", reference: null, key: "1:0", direct: "production" } },
      { ...bonus, type: "attack_boost", target: "all",
        gap: { field: "value", reference: null, key: "1:1", direct: "combat" } },
    ],
  } } };
  useCityStore.getState().setCity(upload);
  render(<ProductionSummary city={upload} />);
  const bonusInputs = { revision: "rev", values: { "1:0": 0 } };
  act(() => useCityStore.setState({ bonusInputs }));
  await screen.findByText("181");
  expect(apiCall).toHaveBeenLastCalledWith("a", undefined, bonusInputs);
  await act(async () => first(overview()));
  screen.getByText("181");
  screen.getByText("Great Building values you entered (1)");
  expect(screen.queryByText(/Missing Great Building/)).toBeNull();
});

it("explains the Buildings column once and separates random rewards requiring motivation", async () => {
  vi.spyOn(api, "apiProduction").mockResolvedValue(overview({
    base_breakdown: { forge_points: { fixed: 10, random: 2.5, motivated: 60, motivated_random: 7.5, linked: 20 } },
  }));
  render(<ProductionSummary city={city()} />);
  const button = await screen.findByText("Daily base breakdown");
  expect(button.closest("details")!.open).toBe(false);
  fireEvent.click(button);
  const table = screen.getByRole("table", { name: "Daily base breakdown" });
  expect([...table.querySelectorAll("tbody td")].map(e => e.textContent)).toEqual(["10", "2.5", "60", "7.5", "20"]);
  expect(table.textContent).toContain("Requires motivation");
  expect(table.textContent).not.toContain("142");
  expect(api.apiProduction).toHaveBeenCalledTimes(1);
});

it("flags unclassified values in French without inferring their source", async () => {
  useWizardStore.getState().setLang("fr");
  vi.spyOn(api, "apiProduction").mockResolvedValue(overview({
    base_breakdown: { forge_points: { unknown: 100 } },
  }));
  render(<ProductionSummary city={city()} />);
  fireEvent.click(await screen.findByText("Détail de la production de base"));
  screen.getByText(/Non classé/);
  expect(screen.queryByText("Motivation requise")).toBeNull();
});
