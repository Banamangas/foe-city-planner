// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it } from "vitest";
import { useWizardStore } from "../wizard/wizardStore";
import type { GreatEffect, LoadResponse } from "../types";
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
