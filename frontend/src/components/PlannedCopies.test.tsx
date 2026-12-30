// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../api";
import { useCityStore } from "../stores/cityStore";
import type { EditReport, LoadResponse } from "../types";
import { BuildingsStep } from "../wizard/steps/BuildingsStep";
import { useWizardStore } from "../wizard/wizardStore";
import { StoreCopiesButton } from "./StoreCopiesDialog";
import { BuildingsPanel } from "./BuildingsPanel";
import { EditsPanel } from "./EditsPanel";

vi.mock("./CityMap", () => ({ CityMap: () => null }));

const store = useCityStore.getState;
const field = { width: 1, length: 1, needs_road: false, is_townhall: false, name: "Flag", cityentity_id: "FLAG" };
const city = (over: object = {}) => ({
  city_id: "a", max_add_count: 999, edits: { remove: [], add: [{ cityentity_id: "DECO", label: "Deco", size: "1x1", count: 1 }] },
  buildings: [
    { ...field, entity_id: 1, era: "IronAge" }, { ...field, entity_id: 2, era: "IronAge" },
    { ...field, entity_id: 3, era: "IronAge" }, { ...field, entity_id: 4, era: "BronzeAge" },
  ],
  map_view: { cell: 10, buildings: [1, 2, 3, 4].map((id) => ({ id, x: id * 10, y: 0, w: 10, h: 10 })) },
  ...over,
} as unknown as LoadResponse);
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const press = (button: string) =>
  fireEvent.click(within(screen.getByRole("group", { name: "Deco" })).getByText(button));

beforeEach(() => {
  useWizardStore.getState().setLang("en");
  vi.spyOn(api, "apiPreviewEdits").mockReturnValue(new Promise(() => {}));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); store().reset(); });

for (const Editor of [BuildingsStep, EditsPanel]) {
  it(Editor.name + ": add 120, take off 17, set 90, undo to 103, clear", () => {
    store().setCity(city());
    render(<Editor />);
    const count = () => store().edits.add[0]?.count;
    type("Quantity for Deco", "119"); press("Add");
    expect(count()).toBe(120);
    type("Quantity for Deco", "17"); press("Take off");
    expect(count()).toBe(103);
    type("Quantity for Deco", "90"); press("Set total");
    expect(count()).toBe(90);
    fireEvent.click(screen.getByText("Undo last change"));
    expect(count()).toBe(103);
    const before = store().edits;
    for (const [value, button, max] of [["897", "Add", 896], ["104", "Take off", 103], ["0", "Set total", 999], ["1.5", "Set total", 999]] as const) {
      type("Quantity for Deco", value); press(button);
      screen.getByText(`Enter a whole number from 1 to ${max}.`);
    }
    expect(store().edits).toBe(before);
    fireEvent.click(screen.getByLabelText("Remove Deco from the list"));
    expect(store().edits.add).toEqual([]);
    fireEvent.click(screen.getByText("Undo last change"));
    expect(count()).toBe(103);
  });

  it(Editor.name + ": stores and puts back copies of one era only", () => {
    store().setCity(city({ edits: null }));
    render(<Editor />);
    fireEvent.click(screen.getByText("Store several copies"));
    const row = within(screen.getByRole("group", { name: "Flag, Iron Age" }));
    const amount = row.getByLabelText("Quantity for Flag, Iron Age");
    fireEvent.change(amount, { target: { value: "4" } });
    fireEvent.click(row.getByText("Store"));
    row.getByText("Enter a whole number from 1 to 3.");
    fireEvent.change(amount, { target: { value: "2" } });
    fireEvent.click(row.getByText("Store"));
    expect(store().edits.remove).toEqual([1, 2]);
    fireEvent.change(amount, { target: { value: "1" } });
    fireEvent.click(row.getByText("Put back"));
    expect(store().edits.remove).toEqual([1]);
  });
}

it("keeps every quantity field distinct in advanced mode", () => {
  store().setCity(city());
  render(<EditsPanel />);
  const names = screen.getAllByRole("spinbutton", { hidden: true })
    .map((e) => e.getAttribute("aria-label") ?? (e as HTMLInputElement).labels?.[0]?.textContent ?? e.title);
  expect(new Set(names).size).toBe(names.length);
  expect(names).toContain("Copies to add");
});

it("falls back to the old limit on an older server, and forgets undo on a new city", () => {
  store().setCity(city({ max_add_count: undefined }));
  render(<BuildingsStep />);
  type("Quantity for Deco", "50"); press("Add");
  screen.getByText("Enter a whole number from 1 to 49.");
  act(() => store().setEdits({ remove: [1], add: [] }));
  expect(store().editHistory).toHaveLength(1);
  act(() => store().setEdits(store().edits));   // Retry
  expect(store().editHistory).toHaveLength(1);
  act(() => store().setCity(city()));
  expect(screen.queryByText("Undo last change")).toBeNull();
});

it("does not copy a quantity or validation error onto the next building after clearing", () => {
  store().setCity(city({ edits: { remove: [], add: [
    { cityentity_id: "D", label: "Deco", count: 1 }, { cityentity_id: "T", label: "Tower", count: 5 },
  ] } }));
  render(<BuildingsStep />);
  type("Quantity for Deco", "750");
  press("Take off");
  fireEvent.click(screen.getByLabelText("Remove Deco from the list"));
  expect((screen.getByLabelText("Quantity for Tower") as HTMLInputElement).value).toBe("1");
  expect(screen.queryByRole("alert")).toBeNull();
});

it("ignores delayed advanced catalogue matches after a different search", async () => {
  vi.useFakeTimers();
  try {
    let finish!: (value: Awaited<ReturnType<typeof api.apiCatalog>>) => void;
    vi.spyOn(api, "apiCatalog").mockReturnValueOnce(new Promise(r => { finish = r; }))
      .mockResolvedValueOnce({ results: [] });
    store().setCity(city());
    render(<EditsPanel />);
    const q = screen.getByPlaceholderText(/search the catalog/);
    fireEvent.change(q, { target: { value: "old" } });
    await act(() => vi.advanceTimersByTimeAsync(300));
    fireEvent.change(q, { target: { value: "new" } });
    await act(() => vi.advanceTimersByTimeAsync(300));
    await act(async () => finish({ results: [{ ...field, id: "FLAG", type: "decoration", chain_id: null, is_chain_head: false, road_level: 1 }] }));
    expect(screen.queryByText("Flag")).toBeNull();
  } finally { vi.useRealTimers(); }
});

it("counts pieces stored with a main only once and unlocks them after a successful relink", () => {
  store().setCity(city({ edits: { remove: [1, 2], add: [] }, buildings: [
    { ...field, name: "Farm", entity_id: 1, is_chain_head: true },
    ...[2, 3].map(entity_id => ({ ...field, entity_id, chain_main: 1 })),
    { ...field, name: "Farm", entity_id: 4, is_chain_head: true },
  ] }));
  render(<StoreCopiesButton />);
  fireEvent.click(screen.getByText("Store several copies"));
  screen.getByText("0 on the map, 2 to store");
  expect(screen.queryByText("Put back")).toBeNull();
  act(() => {
    store().setEdits({ ...store().edits, relink: { 1: 4 } });
    store().setEditReport({ cascades: [{ main: 1, main_name: "Farm", stored: [2, 3], relink_candidates: [] }] } as unknown as EditReport);
  });
  screen.getByText("0 on the map, 2 to store");
  act(() => store().setEditReport({ cascades: [] } as unknown as EditReport));
  screen.getByText("1 on the map, 1 to store");
  fireEvent.click(screen.getByText("Put back"));
  expect(store().edits.remove).toEqual([1]);
});

it("limits the advanced shortcut to the shown era and keeps other selections", () => {
  store().setCity(city({ edits: { remove: [4], add: [] } }));
  render(<BuildingsPanel />);
  fireEvent.click(screen.getAllByTitle("remove all 3 of this type · IronAge")[0]);
  expect(store().edits.remove).toEqual([1, 2, 3, 4]);
  fireEvent.click(screen.getAllByTitle("keep all 3 of this type · IronAge")[1]);
  expect(store().edits.remove).toEqual([4]);
});

it("adds signed population per custom copy and refuses invalid numbers before preview", () => {
  store().setCity(city({ edits: null }));
  render(<EditsPanel />);
  fireEvent.click(screen.getByText("Add buildings"));
  type("Copies to add", "3");
  type("Population per copy", "2.5");
  fireEvent.click(screen.getByText("Add"));
  expect(store().edits.add).toHaveLength(0);
  screen.getByText(/Use whole numbers/);
  type("Population per copy", "−10");
  fireEvent.click(screen.getByText("Add"));
  expect(store().edits.add[0]).toMatchObject({ count: 3, custom_population: -10 });
  expect(screen.getByText(/Population per copy · -10/)).toBeTruthy();
});

for (const Editor of [BuildingsStep, EditsPanel]) {
  it(Editor.name + ": sets, clears and undoes the population of a restored size-only row", () => {
    store().setCity(city({ edits: { remove: [], add: [{ width: 1, length: 1, count: 3 }] } }));
    render(<Editor />);
    const apply = (value: string) => {
      const row = within(screen.getByText(/Population per copy ·/).parentElement!);
      fireEvent.click(row.getByText(/Population per copy ·/));
      fireEvent.change(row.getByLabelText("Population per copy"), { target: { value } });
      fireEvent.click(row.getByText("Apply to all copies"));
    };
    apply("+18");
    expect(store().edits.add[0]).toMatchObject({ count: 3, custom_population: 18 });
    apply("0");
    expect(store().edits.add[0].custom_population).toBe(0);
    apply("");
    expect(store().edits.add[0]).not.toHaveProperty("custom_population");
    fireEvent.click(screen.getByText("Undo last change"));
    expect(store().edits.add[0].custom_population).toBe(0);
    apply("1e4");
    expect(store().edits.add[0].custom_population).toBe(0);
    expect(screen.getByRole("alert").textContent).toContain("whole numbers");
  });
}
