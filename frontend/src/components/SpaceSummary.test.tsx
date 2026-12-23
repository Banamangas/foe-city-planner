// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useCityStore } from "../stores/cityStore";
import { useWizardStore } from "../wizard/wizardStore";
import { BuildingsStep } from "../wizard/steps/BuildingsStep";
import { EditsPanel } from "./EditsPanel";
import type { EditReport, LoadResponse } from "../types";

vi.mock("./CityMap", () => ({ CityMap: () => null }));

const store = useCityStore.getState;
const box = (entity_id: number, width: number, length: number) => ({ entity_id, width, length });
const report = (over: object = {}, space: object = {}) => ({
  preview_id: "p", removed: [1, 2, 3], to_store: [box(1, 2, 3), box(2, 2, 3), box(3, 2, 3)],
  added: [box(7, 2, 2), box(8, 2, 2), box(9, 2, 2), box(10, 2, 2)],
  cascades: [], reattached: [], relinked: [], warnings: [], not_composable: [],
  seed: { possible: true, reason: null },
  space: { region_cells: 200, building_cells: 100, free_cells: 60, removed_cells: 18, added_cells: 16,
    upload_roads: 20, fits_without_roads: true, fits_with_upload_roads: true, overflow: 0, ...space },
  ...over,
} as unknown as EditReport);

const show = (Editor: () => React.ReactNode, r: EditReport | null) => {
  store().setCity({ city_id: "a", buildings: [], edits: {
    remove: [1, 2, 3], add: [{ width: 2, length: 2, count: 4 }] } } as unknown as LoadResponse);
  store().setEditReport(r);
  return render(<Editor />).container.querySelector(".space-summary")!.textContent;
};

beforeEach(() => useWizardStore.getState().setLang("en"));
afterEach(() => { cleanup(); store().reset(); });

it.each([["en", "18 squares freed", "16 squares used"], ["fr", "18 cases libérées", "16 cases occupées"]] as const)(
  "shows the same +2 balance in both editors (%s)", (lang, freed, used) => {
    useWizardStore.getState().setLang(lang);
    const step = show(BuildingsStep, report());
    cleanup();
    expect(show(EditsPanel, report())).toBe(step);
    for (const part of [freed, used, "+2", "60", "20"]) expect(step).toContain(part);
  });

it("counts linked pieces once and says why they leave", () => {
  const text = show(BuildingsStep, report({ removed: [1], added: [],
    to_store: [box(1, 2, 2), box(2, 1, 2), box(3, 1, 2)] }, { removed_cells: 8, added_cells: 0 }));
  expect(text).toContain("Removed: 3 buildings");
  expect(text).toContain("8 squares freed");
  expect(text).toContain("Includes 2 linked pieces");
});

it("shows a loss, and never promises a layout when the plan overflows", () => {
  const text = show(BuildingsStep, report({}, {
    removed_cells: 0, added_cells: 16, free_cells: -5, fits_without_roads: false, overflow: 5 }));
  expect(text).toContain("\u221216");
  expect(text).toContain("\u22125");
  expect(text).not.toContain("guarantee");
});

it("shows only the number of clicks until the check answers", () => {
  const text = show(BuildingsStep, null);
  expect(text).toBe("Removed: 3 buildingsAdded: 4 buildings");
});
