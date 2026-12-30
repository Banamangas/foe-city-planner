// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it } from "vitest";
import { useWizardStore } from "../wizard/wizardStore";
import type { GreatEffect, LoadResponse } from "../types";
import { useCityStore } from "../stores/cityStore";
import { GreatBuildings } from "./GreatBuildings";

const crit: GreatEffect = {
  type: "critical_hit_chance", category: "passiveBonus", value: 41, unit: "percent", target: "all",
  multiplier: false, amount: null, amount_unit: null,
};
const city = {
  buildings: [{ entity_id: 7, name: "Arctic Orangery" }, { entity_id: 9, name: "Other" }],
  great_buildings: {
    "7": { level: 100, max_level: 200, source: "cityData", partial: false, effects: [
      crit, { ...crit, type: "military_boost", multiplier: true, target: "battleground", value: 4 },
    ] },
    "9": { level: null, max_level: 100, source: "cityData", partial: true, effects: [
      { ...crit, type: "future_power", unit: null, amount: 0, target: null },
    ] },
  },
} as unknown as LoadResponse;

const { showModal, close } = HTMLDialogElement.prototype;
beforeEach(() => {
  useWizardStore.getState().setLang("en");
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
afterEach(() => {
  cleanup();
  useCityStore.getState().reset();
  Object.assign(HTMLDialogElement.prototype, { showModal, close });
  useWizardStore.getState().setLang("en");
});

it("reports current level, conditional chance and multiplier scope separately", () => {
  render(<GreatBuildings city={city} />);
  fireEvent.click(screen.getByText("Arctic Orangery"));
  const dialog = screen.getByRole("dialog");
  expect(dialog.textContent).toContain("Level 100");
  expect(dialog.textContent).toContain("Reported maximum 200");
  expect(dialog.textContent).toContain("41%");
  expect(dialog.textContent).toContain("150% of base damage");
  expect(dialog.textContent).toContain("Multiplier · Guild Battlegrounds");
  fireEvent.click(screen.getByText("Close"));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("keeps unknown levels and effects visible in French without inventing a percentage", () => {
  useWizardStore.getState().setLang("fr");
  render(<GreatBuildings city={city} />);
  fireEvent.click(screen.getByText("Other"));
  const text = screen.getByRole("dialog").textContent;
  expect(text).toContain("Niveau inconnu");
  expect(text).toContain("future_power");
  expect(text).toContain("Effet non vérifié");
  expect(text).toContain("Quantité 0");
  expect(text).not.toContain("41%");
});

it("leaves cities without Great Buildings unchanged", () => {
  const { container } = render(<GreatBuildings city={{ ...city, great_buildings: {} }} />);
  expect(container.children.length).toBe(0);
});

it("formats French effect values and chances as localized percentages", () => {
  useWizardStore.getState().setLang("fr");
  const gb = city.great_buildings!["7"];
  const effects = [{ ...crit, value: 1102.5, amount: 12.5, amount_unit: "percent" as const }];
  render(<GreatBuildings city={{ ...city, great_buildings: { "7": { ...gb, effects } } }} />);
  fireEvent.click(screen.getByText("Arctic Orangery"));
  const text = screen.getByRole("dialog").textContent;
  expect(text).toMatch(/1\s102,5\s%/);
  expect(text).toMatch(/12,5\s%/);
});

it("uses the matching mode-specific multiplier image and keeps the effect name accessible", () => {
  render(<GreatBuildings city={city} />);
  fireEvent.click(screen.getByText("Arctic Orangery"));
  const label = screen.getByRole("dialog").querySelector('img[src*="att_def_boost_attacker_gbg_multiplier"]')?.parentElement;
  expect(label?.getAttribute("aria-label")).toBeTruthy();
  expect(label?.textContent).toBe("");
});

it("separates limited collections from regular output and distinguishes the two collection pools", () => {
  const effects = [
    { ...crit, type: "medals", unit: "number" as const, category: "productionBonus" as const, target: null },
    ...["double_collection", "guild_raids_double_collection"].map((type, i) => ({
      ...crit, type, target: null, amount: i ? 2 : 13, amount_unit: "number" as const, value: i ? 5 : 65,
    })),
  ];
  render(<GreatBuildings city={{ ...city, great_buildings: { "7": { ...city.great_buildings!["7"], effects } } }} />);
  fireEvent.click(screen.getByText("Arctic Orangery"));
  const section = screen.getByText("Conditional powers").parentElement!;
  expect(section.querySelectorAll("li")).toHaveLength(2);
  expect(section.textContent).toContain("first 13 collections");
  expect(section.textContent).toContain("first 2 collections in your Quantum Incursions settlement");
  expect(section.textContent).not.toContain("Production");
  expect(screen.queryByText("Enter a value from the game")).toBeNull();
});

it("marks a level-table count, accepts a local zero and restores the reference on clear", () => {
  const effect: GreatEffect = { ...crit, type: "double_collection", value: 65, target: null,
    amount_unit: "number", gap: { field: "amount", reference: 13 } };
  const upload = { ...city, great_buildings: { "7": { ...city.great_buildings!["7"], partial: true, effects: [effect] } } };
  render(<GreatBuildings city={upload} />);
  const open = () => fireEvent.click(screen.getByText("Arctic Orangery"));
  open();
  screen.getByText("Count · 13 · Offline level table");
  fireEvent.click(screen.getByText("Enter a value from the game"));
  const set = (value: string) => {
    fireEvent.change(screen.getByLabelText("Whole number"), { target: { value } });
    fireEvent.click(screen.getByText("Apply value"));
  };
  set("2.5");
  screen.getByRole("alert");
  set("0");
  fireEvent.click(screen.getByText("Close"));
  open();
  screen.getByText("Count · 0 · Your entry");
  expect(effect.amount).toBeNull();
  fireEvent.click(screen.getByText("Enter a value from the game"));
  fireEvent.click(screen.getByText("Clear my entry"));
  screen.getByText("Count · 13 · Offline level table");
});

it("supports a missing relic chance with French decimals without changing the amount", () => {
  useWizardStore.getState().setLang("fr");
  const effect: GreatEffect = { ...crit, type: "totem_drop", target: null, value: 24, unit: "number",
    amount_unit: "percent", gap: { field: "amount", reference: null } };
  render(<GreatBuildings city={{ ...city, great_buildings: { "7": {
    ...city.great_buildings!["7"], partial: true, effects: [effect],
  } } }} />);
  fireEvent.click(screen.getByText("Arctic Orangery"));
  fireEvent.click(screen.getByText("Saisir une valeur du jeu"));
  const set = (value: string) => {
    fireEvent.change(screen.getByLabelText("Pourcentage (%)"), { target: { value } });
    fireEvent.click(screen.getByText("Appliquer la valeur"));
  };
  set("101");
  screen.getByRole("alert");
  set("31,5");
  expect(screen.getByRole("dialog").textContent).toMatch(/31,5\s% · Votre saisie/);
  screen.getByText("24");
  // A fresh load can reuse the same city and instance IDs.
  act(() => useCityStore.getState().setCity(city));
  expect(screen.queryByText(/Votre saisie/)).toBeNull();
  screen.getByText(/Donnée absente/);
});

it("accepts direct boosts above 100%, keeps zero and clears them on a new upload", () => {
  const effect: GreatEffect = { ...crit, type: "military_boost", value: null,
    gap: { field: "value", reference: null, key: "7:0", direct: "combat" } };
  const upload = { ...city, bonus_revision: "file", great_buildings: {
    "7": { ...city.great_buildings!["7"], partial: true, effects: [effect] },
  } };
  useCityStore.getState().setCity(upload);
  render(<GreatBuildings city={upload} />);
  fireEvent.click(screen.getByText("Arctic Orangery"));
  function enter(value: string) {
    fireEvent.click(screen.getByText("Enter a value from the game"));
    fireEvent.change(screen.getByLabelText("Percentage (%)"), { target: { value } });
    fireEvent.click(screen.getByText("Apply value"));
  }
  enter("175.5");
  screen.getByText("Value · 175.5% · Your entry");
  expect(useCityStore.getState().bonusInputs).toEqual({ revision: "file", values: { "7:0": 175.5 } });
  enter("0");
  screen.getByText("Value · 0% · Your entry");
  fireEvent.click(screen.getByText("Enter a value from the game"));
  fireEvent.click(screen.getByText("Clear my entry"));
  expect(useCityStore.getState().bonusInputs?.values).toEqual({});
  enter("200");
  act(() => useCityStore.getState().setCity({ ...upload }));
  screen.getByText("Value missing from the export");
  expect(effect.value).toBeNull();
});
