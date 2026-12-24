// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../api";
import { emptyEdits } from "../edits";
import { useCityStore } from "../stores/cityStore";
import type { EditReport, Improvement, LoadResponse } from "../types";
import { OptimizePanel } from "./OptimizePanel";
import { ResultPanel } from "./ResultPanel";

const store = useCityStore.getState;
const removed = { remove: [10], add: [] };
const stored = [10, 11].map(entity_id => ({ entity_id, name: "Field", cityentity_id: "FIELD", width: 1, length: 2, reason: "removed" }));
beforeEach(() => {
  store().setCity({ city_id: "city", buildings: [], edits: removed, map_view: {
    origin: [0, 0], cell: 10, palette: {},
  } } as unknown as LoadResponse);
  vi.spyOn(api, "apiLayouts").mockResolvedValue([]);
});
afterEach(() => { cleanup(); store().reset(); vi.restoreAllMocks(); });

it("shows the actual stored count including a cascade and clears it on a new edit", async () => {
  vi.spyOn(api, "apiOptions").mockResolvedValue({ options: [], presets: {}, groups: {} } as any);
  store().setEditReport({ preview_id: "p", to_store: stored, added: [], not_composable: [],
    space: { fits_without_roads: true } } as unknown as EditReport);
  render(<OptimizePanel />);
  await waitFor(() => expect((screen.getByText("Start") as HTMLButtonElement).disabled).toBe(false));
  screen.getByText(/2 removed, 0 added/);
  act(() => store().setEdits({ remove: [12], add: [] }));
  expect(screen.queryByText(/Runs on the edited city/)).toBeNull();
  expect((screen.getByText("Start") as HTMLButtonElement).disabled).toBe(true);
});

it.each([true, false])("saves the original result after undo, including legacy history (%s)", async legacy => {
  const save = vi.spyOn(api, "apiSaveLayout").mockResolvedValue({ id: "stored" });
  const result: Improvement = { roads: [], buildings: {}, k: 1, achieved: 0, to_store: stored,
    ...(legacy ? {} : { edits: removed }) };
  store().applyImprovement(result);
  render(<ResultPanel />);
  act(() => store().setEdits(emptyEdits()));
  fireEvent.click(screen.getByText("Save"));
  await screen.findByText("saved");
  expect(save).toHaveBeenCalledWith(expect.objectContaining({ layout_json: result }));
});
