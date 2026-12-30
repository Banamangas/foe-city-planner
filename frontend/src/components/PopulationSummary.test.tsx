// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it } from "vitest";
import { useWizardStore } from "../wizard/wizardStore";
import type { LoadResponse, EditReport, PopulationBalance } from "../types";
import { PopulationSummary } from "./PopulationSummary";

const start: PopulationBalance = { total: 3, provided: 40, required: 10, free: 30, unknown: [] };
const city = {
  buildings: [{ entity_id: 1, name: "House" }, { entity_id: 2, name: "Workshop" }],
  population: start,
} as unknown as LoadResponse;
const preview = (after: PopulationBalance, delta: number | null, shortfall: number | null) => ({
  population: { before: start, after, delta, shortfall }, added: [],
} as unknown as EditReport);

beforeEach(() => useWizardStore.getState().setLang("en"));
afterEach(() => { cleanup(); useWizardStore.getState().setLang("en"); });

it("shows the balance on load and hides it for older responses", () => {
  const ui = render(<PopulationSummary city={city} />);
  expect(screen.getByText("30")).toBeTruthy();
  expect(screen.queryByText(/short by/i)).toBeNull();
  expect(screen.getByText("40")).toBeTruthy();
  expect(screen.getByText("10")).toBeTruthy();
  ui.rerender(<PopulationSummary city={{ ...city, population: undefined }} />);
  expect(ui.container.children.length).toBe(0);
});

it("shows a deficit, clears it during the next check and treats zero as legal", () => {
  const loss = preview({ ...start, total: 2, provided: 0, free: -10 }, -40, 10);
  const ui = render(<PopulationSummary city={city} hasEdits report={loss} />);
  expect(screen.getByText("−40")).toBeTruthy();
  expect(screen.getByText("−10")).toBeTruthy();
  expect(screen.getByText(/short by 10/i)).toBeTruthy();
  ui.rerender(<PopulationSummary city={city} hasEdits report={null} />);
  expect(screen.queryByText("−40")).toBeNull();
  const zero = preview({ ...start, total: 1, provided: 0, required: 0, free: 0 }, -30, 0);
  ui.rerender(<PopulationSummary city={city} hasEdits report={zero} />);
  expect(screen.queryByText(/short by/i)).toBeNull();
  expect(screen.getByText("0")).toBeTruthy();
});

it("names missing inputs without showing a partial balance as free population", () => {
  const partial = { ...start, unknown: ["2"], required: 0, free: null };
  const ui = render(<PopulationSummary city={{ ...city, population: partial }} />);
  expect(screen.getByText(/Unverified/)).toBeTruthy();
  expect(screen.getByText(/Workshop/)).toBeTruthy();
  expect(screen.queryByText("30")).toBeNull();
  const report = preview({ ...partial, unknown: ["9", "10"] }, null, null);
  report.added = [9, 10].map(entity_id => ({ entity_id, name: "My tower" } as EditReport["added"][number]));
  ui.rerender(<PopulationSummary city={city} hasEdits report={report} />);
  expect(screen.getByText(/My tower/).textContent).toContain("2");
  expect(ui.container.querySelector("[aria-live]")?.textContent).toMatch(/unverified/i);
  expect(screen.getAllByText("—")).toHaveLength(2);
});

it("keeps a known delta even if the total is unknown, with French formatting", () => {
  useWizardStore.getState().setLang("fr");
  const partial = { ...start, unknown: ["2"], free: null };
  const report = preview(partial, 12345, null);
  report.population!.before = partial;
  render(<PopulationSummary city={{ ...city, population: partial }} hasEdits report={report} />);
  expect(screen.getByText("+12 345")).toBeTruthy();
  expect(screen.getByText(/Non vérifi/)).toBeTruthy();
  expect(screen.getAllByText("—")).toHaveLength(2);
});

it("announces only the final result once, politely, and leaves pending checks silent", () => {
  const ui = render(<PopulationSummary city={city} hasEdits report={null} />);
  const live = () => ui.container.querySelector('[aria-live="polite"]')!;
  expect(live().textContent).toBe("");
  const loss = preview({ ...start, total: 2, provided: 0, free: -10 }, -40, 10);
  ui.rerender(<PopulationSummary city={city} hasEdits report={loss} />);
  expect(ui.container.querySelectorAll("[aria-live]")).toHaveLength(1);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(live().textContent).toMatch(/short by 10/i);
  ui.rerender(<PopulationSummary city={city} hasEdits report={null} />);
  expect(live().textContent).toBe("");
  ui.rerender(<PopulationSummary city={city} hasEdits report={preview(start, 0, 0)} />);
  expect(live().textContent).toContain("30");
  expect(screen.getByText("0").classList.contains("loss")).toBe(false);
});

it("uses the same minus as space totals, groups digits and styles numerical losses", () => {
  const loss = preview({ ...start, free: -1200 }, -1230, 1200);
  render(<PopulationSummary city={city} hasEdits report={loss} />);
  expect(screen.getByText("−1,230").classList.contains("loss")).toBe(true);
  expect(screen.getByText("−1,200").classList.contains("loss")).toBe(true);
});

it("shows which building to store first when the final balance is zero", () => {
  const report = preview({ ...start, total: 1, provided: 0, required: 0, free: 0 }, -30, 0);
  Object.assign(report.population!, { order: [
    { store: true, id: "2", delta: 10 }, { store: true, id: "1", delta: -40 },
  ] });
  render(<PopulationSummary city={city} hasEdits report={report} />);
  expect([...document.querySelectorAll("ol li")].map(x => x.textContent)).toEqual([
    "Store Workshop (+10)", "Store House (−40)",
  ]);
});

it("identifies manual zero and explains that size-only additions are left out of export", () => {
  const report = preview({ ...start, total: 4 }, 0, 0);
  report.added = [{ cityentity_id: "custom", custom_population: 0 }] as EditReport["added"];
  render(<PopulationSummary city={city} hasEdits report={report} />);
  screen.getByText("Includes your values");
  screen.getByText(/Forge Hammer leaves out custom sizes/);
});
