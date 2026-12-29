// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../api";
import type { LoadResponse, ProductionOverview } from "../types";
import { useWizardStore } from "../wizard/wizardStore";
import { ProductionSummary } from "./ProductionSummary";

const city = (id = "a") => ({ city_id: id, buildings: [
  { entity_id: 1, name: "Spire" }, { entity_id: 2, name: "Spire" }, { entity_id: 3, name: "Hut" },
] } as unknown as LoadResponse);
const row = (over: object) => ({ key: "forge_points", base: 100, boost: "fp", percent: 12, great: 30,
  bonus: 12, total: 142, ...over });
const overview = (over: object = {}) => ({ era: "ModernEra", resources: [row({})],
  sources: { fp: [["1", 6], ["2", 6]] }, unknown: ["3"], ...over } as unknown as ProductionOverview);

beforeEach(() => useWizardStore.getState().setLang("en"));
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("shows base, boost, Great Buildings and total, with the sources and what is missing", async () => {
  vi.spyOn(api, "apiProduction").mockResolvedValue(overview());
  const ui = render(<ProductionSummary city={city()} />);
  await screen.findByRole("table");
  expect([...ui.container.querySelectorAll("tbody td")].map((e) => e.textContent)).toEqual(["100", "12%", "30", "142"]);
  expect(ui.container.textContent).toContain("Spire × 2: 12%");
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
