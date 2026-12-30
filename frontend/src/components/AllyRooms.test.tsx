// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { useCityStore } from "../stores/cityStore";
import { useWizardStore } from "../wizard/wizardStore";
import type { LoadResponse } from "../types";
import { AllySummary } from "./AllyRooms";

const rooms = [{ role: "military", rarity: "any" }, { role: "science", rarity: "epic" }];
const city = { city_id: "same", buildings: [10, 11].map(entity_id => ({
  entity_id, name: "Hall", ally_rooms: rooms,
})) } as unknown as LoadResponse;

afterEach(() => {
  cleanup();
  useCityStore.getState().reset();
  useWizardStore.getState().setLang("en");
});

it("keeps notes per copy and per room until the next upload", async () => {
  useWizardStore.getState().setLang("en");
  useCityStore.getState().setCity(city);
  render(<AllySummary city={city} />);
  fireEvent.click(screen.getByText("Known Ally rooms (4)"));
  const status = await screen.findByRole("status");
  expect(status.textContent).toContain("Occupancy unknown (4)");
  screen.getByText("Military · Any rarity × 2");
  const select = (name: RegExp, value: string) =>
    fireEvent.change(screen.getByRole("combobox", { name }), { target: { value } });
  select(/Hall #10 · Ally room 2/, "occupied");
  select(/Hall #11 · Ally room 1/, "empty");
  expect(status.textContent).toBe("Occupancy unknown (2) · Empty (1) · Occupied (1)");
  select(/Hall #11 · Ally room 1/, "unknown");
  act(() => useWizardStore.getState().setLang("fr"));
  screen.getByText("Science · Épique × 2");
  expect(status.textContent).toContain("Occupé (1)");
  act(() => useCityStore.getState().setCity({ ...city }));
  expect(status.textContent).toContain("Occupation inconnue (4)");
});

it("leaves older catalogues without a room count", () => {
  const ui = render(<AllySummary city={{ ...city, buildings: [] }} />);
  expect(ui.container.children).toHaveLength(0);
});
