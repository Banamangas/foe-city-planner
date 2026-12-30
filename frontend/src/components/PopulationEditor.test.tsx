// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../api";
import type { EditReport, LoadResponse, PopulationUpdate } from "../types";
import { useCityStore } from "../stores/cityStore";
import { useWizardStore } from "../wizard/wizardStore";
import { canSubmitEdits } from "./EditPreview";
import { PopulationSummary } from "./PopulationSummary";

const start = { total: 3, provided: 0, required: 10, free: null, unknown: ["2"] };
const inputs = { editable: ["2"], effects: {}, free: null, revision: "a", confirmed_at: null };
const city = { city_id: "one", buildings: [{ entity_id: 2, name: "House", era: "IronAge" }],
  population: start, population_inputs: inputs } as unknown as LoadResponse;
const result: PopulationUpdate = {
  population: { ...start, free: 0 },
  population_inputs: { ...inputs, revision: "b", free: 0, confirmed_at: "2026-12-30T00:00:00Z" },
};
const state = useCityStore.getState;
function open() {
  render(<PopulationSummary city={city} />);
  fireEvent.click(screen.getByText("Enter missing population values"));
}
beforeEach(() => {
  useWizardStore.getState().setLang("en");
  state().setCity(city);
});
afterEach(() => { cleanup(); state().reset(); vi.restoreAllMocks(); });

it("applies zero, preserves the city and clears stale previews without undoing edits", async () => {
  const confirm = vi.spyOn(api, "apiConfirmPopulation").mockResolvedValue(result);
  state().setEdits({ remove: [2], add: [] });
  state().setEditReport({ preview_id: "old" } as EditReport);
  open();
  fireEvent.change(screen.getByLabelText("Available in game before edits"), { target: { value: "0" } });
  fireEvent.click(screen.getByText("Apply values"));
  await screen.findByText("Includes your values");
  expect(confirm).toHaveBeenCalledWith("one", "a", 0, {});
  expect(state().city).toBe(city);
  expect(state().editReport).toBeNull();
  expect(state().edits.remove).toEqual([2]);
  expect(state().editHistory).toHaveLength(1);
  expect(canSubmitEdits(state())).toBe(false);
  confirm.mockResolvedValue({ population: start, population_inputs: inputs });
  fireEvent.click(screen.getByText("Enter missing population values"));
  fireEvent.click(screen.getByText("Clear my values"));
  await screen.findByText("Estimate");
  expect(confirm).toHaveBeenLastCalledWith("one", "b", null, {});
});

it("rejects decimals and keeps a signed value after a refused save", async () => {
  const confirm = vi.spyOn(api, "apiConfirmPopulation").mockRejectedValue(new api.RefusedError("conflict", {}));
  open();
  const field = screen.getByLabelText(/House/);
  fireEvent.change(field, { target: { value: "1.5" } });
  fireEvent.click(screen.getByText("Apply values"));
  expect(confirm).not.toHaveBeenCalled();
  expect(screen.getByRole("alert").textContent).toContain("whole numbers");
  fireEvent.change(field, { target: { value: "−12" } });
  fireEvent.click(screen.getByText("Apply values"));
  await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Check your entries"));
  expect(confirm).toHaveBeenCalledWith("one", "a", null, { "2": -12 });
  expect(state().populationUpdate).toBeNull();
});

it("ignores a delayed save for another upload even with the same city id", async () => {
  let finish!: (value: PopulationUpdate) => void;
  vi.spyOn(api, "apiConfirmPopulation").mockReturnValue(new Promise(resolve => { finish = resolve; }));
  open();
  fireEvent.click(screen.getByText("Apply values"));
  expect(canSubmitEdits(state())).toBe(false);
  await act(async () => { state().setCity({ ...city }); finish(result); });
  expect(state().populationUpdate).toBeNull();
  expect(state().populationPending).toBe(false);
});

it("blocks the unchanged city when the completed balance is negative", () => {
  useCityStore.setState({ populationUpdate: { ...result, population: { ...start, free: -1 } } });
  expect(canSubmitEdits(state())).toBe(false);
});
