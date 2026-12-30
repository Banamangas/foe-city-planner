// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { useCityStore } from "../stores/cityStore";
import { leading, useRepackStore } from "./repackStore";
import { MAX_LAYOUTS, mergeLayouts } from "./run";
import { ChooseStep } from "./steps/ChooseStep";
import type { LayoutEntry, RepackAttempt } from "./types";
import { useWizardStore } from "./wizardStore";

vi.mock("../components/CityMap", () => ({ CityMap: () => null }));

const stats = (roads: number, rect: [number, number] = [2, 2], wasted = 9) => ({
  area: 100, roads, road_efficiency_pct: 100, buildings_pct: 60, roads_pct: 10, free_pct: 5, free_cells: 20,
  free_rect: rect, wasted_cells: wasted, with_roads: 1, without_roads: 1, unconnected: [],
});
const mk = (id: number, roads: number): LayoutEntry => ({
  id, k: 1, achieved: roads, stats: stats(roads), legality: { status: "valid" }, roads: [], buildings: { "1": [id, 0, 1, 1] },
});
const attempt = (n: number, rect: [number, number], wasted: number): RepackAttempt => ({
  attempt: n, step: 1, free_rect: rect, wasted_cells: wasted, roads: [[n, 0, 1]], buildings: {},
});

let handlers: Parameters<typeof api.openStream>[1];
beforeEach(() => {
  vi.restoreAllMocks();
  useWizardStore.getState().reset();
  useWizardStore.getState().setLang("en");
  useRepackStore.setState({ jobId: null, starting: false, source: null, attempts: [], watch: "best", outcome: null });
  useCityStore.setState({ city: { city_id: "c1", stats: stats(92), map_view: { origin: [0, 0], cell: 1, palette: {} } } as any });
  useWizardStore.setState({ step: 4, run: { key: "k", state: "done" } as any });
  useWizardStore.getState().addLayouts([mk(1, 68), mk(2, 66)]);
  useWizardStore.getState().select(2);
  vi.spyOn(api, "apiRepack").mockResolvedValue({ ok: true, job_id: "j" });
  vi.spyOn(api, "apiStop").mockResolvedValue({});
  vi.spyOn(api, "openStream").mockImplementation((_id, h) => { handlers = h; return {} as EventSource; });
});
afterEach(cleanup);

const start = async () => {
  render(<ChooseStep />);
  fireEvent.click(screen.getByText("68 roads"));
  await act(async () => { fireEvent.click(screen.getByLabelText("Repack this layout with 68 roads")); });
};
const done = (layouts: LayoutEntry[], state = "done") => act(() => handlers.onDone?.({
  state, result: { before: { free_rect: [2, 2], wasted_cells: 9 }, layouts },
}));

describe("repacking a layout", () => {
  it("sends the chosen layout for one minute by default, and shows the best attempt live", async () => {
    await start();
    expect(vi.mocked(api.apiRepack).mock.calls[0][0]).toMatchObject({ city_id: "c1", seconds: 60, layout: { k: 1 } });
    expect(useWizardStore.getState().selectedId).toBe(1);
    act(() => { handlers.onAttempt?.(attempt(0, [3, 3], 0)); handlers.onAttempt?.(attempt(1, [5, 5], 2)); });
    expect(useCityStore.getState().optimizedRaw?.roads).toEqual([[1, 0, 1]]);
    act(() => handlers.onHeartbeat?.({ elapsed: 3, trace: { packing_layouts: 31 } }));
    const heading = screen.getByText("Attempts in progress");
    expect(heading.parentElement?.hasAttribute("open")).toBe(false);
    expect(screen.getByText("Distinct packing layouts tried · 31").closest("details")).toBeNull();
    fireEvent.click(heading);
    expect(screen.getByText("Best: 5 × 5 · 2 in thin gaps")).toBeTruthy();
    act(() => { fireEvent.click(screen.getByText("Attempt 1")); });
    expect(useCityStore.getState().optimizedRaw?.roads).toEqual([[0, 0, 1]]);
    act(() => { fireEvent.click(screen.getByText("66 roads (best)")); });
    expect(useCityStore.getState().optimizedRaw?.roads).toEqual([]);
  });

  it("keeps the terminal total even without a better layout", async () => {
    await start();
    act(() => handlers.onDone?.({ state: "done", trace: { packing_layouts: 77 }, result: { layouts: [] } }));
    expect(screen.getByText("Distinct packing layouts tried · 77")).toBeTruthy();
  });

  it("adds the results under new ids and selects the best", async () => {
    await start();
    done([{ ...mk(0, 68), packed: true, stats: stats(68, [6, 5], 1) }]);
    const s = useWizardStore.getState();
    expect(s.layouts.map((l) => l.id).sort()).toEqual([1, 2, 3]);
    expect(s.selectedId).toBe(3);
    expect(screen.getByText("Biggest free area: 2 × 2 → 6 × 5. Squares in thin gaps: 9 → 1.")).toBeTruthy();
  });

  it("does not change the choice of a player who picked another card", async () => {
    await start();
    act(() => { fireEvent.click(screen.getByText("66 roads (best)")); });
    done([{ ...mk(0, 68), packed: true }]);
    expect(useWizardStore.getState().selectedId).toBe(2);
  });

  it("says when nothing better was found, when it failed and when the planner is busy", async () => {
    await start();
    done([]);
    expect(screen.getByText(/No better arrangement/)).toBeTruthy();
    vi.mocked(api.apiRepack).mockResolvedValue({ ok: false, status: 409, body: {} });
    await act(async () => { await useRepackStore.getState().start(mk(1, 68), 60); });
    expect(screen.getByText(/already working/)).toBeTruthy();
    vi.mocked(api.apiRepack).mockResolvedValue({ ok: true, job_id: "j" });
    await act(async () => { await useRepackStore.getState().start(mk(1, 68), 60); });
    done([], "error");
    expect(screen.getByText(/didn't work/)).toBeTruthy();
  });

  it("drops the result when the search it came from is gone", async () => {
    await start();
    act(() => useWizardStore.getState().invalidateRun());
    done([mk(0, 68)]);
    expect(useWizardStore.getState().layouts).toEqual([]);
    expect(useRepackStore.getState().outcome).toBeNull();
  });
});

it("ranks a big area minus the squares nothing fits in", () => {
  expect(leading([attempt(0, [8, 5], 10), attempt(1, [6, 6], 0), attempt(2, [31, 1], 0)])?.attempt).toBe(1);
  expect(leading([])).toBeNull();
});

it("keeps repacked layouts and the player's pick when the list is full", () => {
  const many = Array.from({ length: MAX_LAYOUTS }, (_, i) => mk(i, 60 + i));
  const kept = mergeLayouts(many, [{ ...mk(90, 200), packed: true }, mk(91, 201)], 91);
  expect(kept).toHaveLength(MAX_LAYOUTS);
  expect(kept.map((l) => l.id)).toEqual(expect.arrayContaining([90, 91]));
});

it("protects the fewest roads even if every other layout is packed", () => {
  const others = Array.from({ length: 30 }, (_, i) => ({ ...mk(i + 1, 63), packed: true }));
  expect(mergeLayouts([mk(0, 60)], others, 1)[0].id).toBe(0);
});

it("keeps the incoming winner selectable in a full list of packed layouts", async () => {
  const layouts = Array.from({ length: 30 }, (_, i) => ({ ...mk(i, i === 29 ? 63 : 60), packed: true }));
  useWizardStore.setState({ layouts, selectedId: 29 });
  await useRepackStore.getState().start(layouts[29], 60);
  done([{ ...mk(30, 63), id: 0, packed: true, stats: stats(63, [6, 5], 1) }]);
  const s = useWizardStore.getState();
  expect(s.selectedId).toBe(30);
  expect(s.layouts.some((l) => l.id === s.selectedId)).toBe(true);
});

it("does not accept results from a replaced run with reused ids and key", async () => {
  await start();
  act(() => useWizardStore.setState({ layouts: [mk(1, 68)], run: { key: "k", state: "done" } as any }));
  done([mk(0, 68)]);
  expect(useWizardStore.getState().layouts).toHaveLength(1);
});

it("breaks ties on rectangle size and then connected area", () => {
  const a = attempt(0, [4, 4], 0);
  const b = { ...attempt(1, [4, 5], 4), free_area: 20 };
  const c = { ...b, attempt: 2, free_area: 21 };
  expect(leading([a, b, c])).toBe(c);
});

it("reuses the existing id for an identical arrangement", async () => {
  await start();
  done([{ ...mk(1, 68), id: 0, packed: true }]);
  const s = useWizardStore.getState();
  expect(s.selectedId).toBe(1);
  expect(s.layouts).toHaveLength(2);
});

it("allows retry when the stop request fails", async () => {
  await start();
  vi.mocked(api.apiStop).mockRejectedValueOnce(new Error("offline"));
  await act(async () => { useRepackStore.getState().stop(); });
  expect(useRepackStore.getState().stopping).toBe(false);
  done([]);
});

it("shows road access for the measured rectangle only, including live attempts", async () => {
  localStorage.setItem("foeopt.choose.details", "1");
  const layout = mk(1, 68);
  Object.assign(layout.stats, { free_access: { x: 1, y: 1, extra_roads: 0 } });
  useWizardStore.setState({ layouts: [layout, mk(2, 66)] });
  await start();
  expect(screen.getAllByText("Connected road alongside")).toHaveLength(1);
  const a = attempt(0, [3, 3], 0);
  const live = (extra_roads: number | null) => act(() => handlers.onAttempt?.({
    ...a, stats: { ...stats(68, [3, 3], 0), free_access: { x: 5, y: 6, extra_roads } },
  }));
  live(1);
  expect(screen.getByText("Needs 1 road square")).toBeTruthy();
  live(3);
  expect(screen.getByText("Needs 3 road squares")).toBeTruthy();
  live(null);
  expect(screen.getByText("No clear road route")).toBeTruthy();
  act(() => useWizardStore.getState().setLang("fr"));
  expect(screen.getByText("Route adjacente reliée")).toBeTruthy();
  expect(screen.getByText("Passage bloqué")).toBeTruthy();
  done([]);
  localStorage.removeItem("foeopt.choose.details");
});
