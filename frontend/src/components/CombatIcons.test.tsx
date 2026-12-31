// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { useWizardStore } from "../wizard/wizardStore";
import { CombatTip } from "./BuildingDetails";
import { effectIcon, StatLabel, useStatNames } from "./StatIcon";

afterEach(() => {
  cleanup();
  useWizardStore.getState().setLang("en");
  useStatNames.setState({ show: false });
});

it("has a local icon for each combined army and mode without displaying a multiplier arrow", () => {
  const effects = ["military_boost", "fierce_resistance", "advanced_tactics"];
  const modes = ["all", "battleground", "guild_expedition", "guild_raids"];
  const icons = effects.flatMap(effect => modes.map(mode => effectIcon(effect, mode, false)));
  render(<>{icons.map(icon => <StatLabel key={icon} name={icon} label={icon} />)}</>);
  for (const name of icons) {
    const label = screen.getByRole("img", { name });
    const main = label.querySelector("img")!;
    expect(main.getAttribute("src")).not.toMatch(/multiplier/);
    expect(main.getAttribute("src")).not.toMatch(/^https?:/);
    const badge = label.querySelector(".combat-badge");
    if (badge) expect(badge.classList.contains(name.split("_").at(-1)!)).toBe(true);
  }
});

it("keeps the French mode and army available if a badge cannot load", () => {
  useWizardStore.getState().setLang("fr");
  render(<CombatTip id="1" data={{
    buildings: { "1": { combat_groups: [["fierce_resistance", "battleground", 50, [0, 1]]] } },
  } as never} />);
  const label = "Défenseurs - Attaque et défense · Champs de bataille de guilde";
  const icon = screen.getByRole("img", { name: label });
  expect(icon.hasAttribute("tabindex")).toBe(false);
  fireEvent.error(icon.querySelector(".combat-badge")!);
  screen.getByText(label);
  screen.getByText(/50\s*%/);
});

it("keeps each independent bonus when loading an older catalogue", () => {
  useWizardStore.getState().setLang("en");
  render(<CombatTip id="1" data={{
    metrics: ["Blue GBG Attack", "Blue GBG Defense"], buildings: { "1": { stats: [0, 50, 1, 50] } },
  } as never} />);
  screen.getByTitle("Blue GBG Attack");
  screen.getByTitle("Blue GBG Defense");
  expect(screen.getAllByText("50%")).toHaveLength(2);
});
