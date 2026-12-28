// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../../api";
import { useWizardStore } from "../wizardStore";
import { AddBuildingDialog } from "./AddBuildingDialog";

const deferred = () => {
  let resolve!: (v: any) => void;
  const promise = new Promise<any>((r) => (resolve = r));
  return { promise, resolve };
};

beforeEach(() => useWizardStore.getState().setLang("en"));
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("AddBuildingDialog", () => {
  it("shows Searching while pending, then a hint for an empty query with nothing listed", async () => {
    const d = deferred();
    vi.spyOn(api, "apiCatalog").mockReturnValue(d.promise);
    render(<AddBuildingDialog cityId="c1" max={999} onPick={() => ""} onClose={() => {}} />);
    expect(screen.getByText("Searching…")).toBeTruthy();
    d.resolve({ results: [] });
    expect(await screen.findByText("Type a building name to search.")).toBeTruthy();
    expect(screen.queryByText("Searching…")).toBeNull();
  });

  it("says no building was found for a query with no result", async () => {
    vi.spyOn(api, "apiCatalog").mockResolvedValue({ results: [] });
    render(<AddBuildingDialog cityId="c1" max={999} onPick={() => ""} onClose={() => {}} />);
    fireEvent.change(screen.getByLabelText("Search for a building"), { target: { value: "zzz" } });
    expect(await screen.findByText("No building found.", {}, { timeout: 2000 })).toBeTruthy();
  });

  it("closes on Escape", () => {
    vi.spyOn(api, "apiCatalog").mockResolvedValue({ results: [] });
    const onClose = vi.fn();
    render(<AddBuildingDialog cityId="c1" max={999} onPick={() => ""} onClose={onClose} />);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });

  it("adds the chosen quantity once, then goes back to one", async () => {
    vi.spyOn(api, "apiCatalog").mockResolvedValue({ results: [{ id: "A", name: "House", width: 2, length: 3 } as any] });
    const onPick = vi.fn().mockReturnValue("");
    render(<AddBuildingDialog cityId="c1" max={999} onPick={onPick} onClose={() => {}} />);
    const row = await screen.findByText("House");
    const field = screen.getByLabelText("Copies to add") as HTMLInputElement;
    for (const bad of ["1000", "0", "1.5", ""]) {
      fireEvent.change(field, { target: { value: bad } });
      fireEvent.click(row);
      screen.getByText("Enter a whole number from 1 to 999.");
    }
    expect(onPick).not.toHaveBeenCalled();
    fireEvent.change(field, { target: { value: "120" } });
    fireEvent.click(row);
    screen.getByText("Added: 120 x House");
    expect(field.value).toBe("1");
    onPick.mockReturnValue("House: 999 copies is the most you can add.");
    fireEvent.click(row);
    screen.getByText(/999 copies is the most/);
    expect(onPick.mock.calls.map((c) => c[1])).toEqual([120, 1]);
  });
});

it("removes the previous choices immediately when the search changes", async () => {
  vi.spyOn(api, "apiCatalog").mockResolvedValue({ results: [
    { id: "FLAG", name: "Flag", width: 1, length: 1, type: "decoration", chain_id: null,
      is_chain_head: false, needs_road: false, road_level: 1 },
  ] });
  render(<AddBuildingDialog cityId="c1" max={999} onPick={() => ""} onClose={() => {}} />);
  await screen.findByText("Flag");
  fireEvent.change(screen.getByLabelText("Search for a building"), { target: { value: "tower" } });
  expect(screen.queryByText("Flag")).toBeNull();
});
