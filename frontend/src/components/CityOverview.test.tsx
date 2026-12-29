// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../api";
import type { Expansions, LoadResponse } from "../types";
import { useWizardStore } from "../wizard/wizardStore";
import { ArmySummary } from "./ArmySummary";
import { ExpansionMap } from "./ExpansionMap";

beforeEach(() => useWizardStore.getState().setLang("en"));
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const zero = () => ({ "Red Attack": [0, 0], "Red Defense": [0, 0], "Blue Attack": [0, 0], "Blue Defense": [0, 0] });

it("shows effective percentages and the original multiplier with its own icon", async () => {
  vi.spyOn(api, "apiProduction").mockResolvedValue({ army: {
    bonuses: { all: { ...zero(), "Red Attack": [1000, 250] }, battleground: { ...zero(), "Red Attack": [40, 0] },
      guild_expedition: zero(), guild_raids: zero() },
    totals: { all: { "Red Attack": 1250 }, battleground: { "Red Attack": 1431 },
              guild_expedition: { "Red Attack": 1250 }, guild_raids: {} },
    multipliers: [{ entity: "7", type: "attack_boost", mode: "battleground", value: 11 }],
  } } as never);
  const ui = render(<ArmySummary city={{ city_id: "a", buildings: [{ entity_id: 7, name: "Tower" }] } as unknown as LoadResponse} />);
  await screen.findByRole("table");
  expect([...ui.container.querySelectorAll("tbody tr:first-child td")].map((e) => e.textContent))
    .toEqual(["1,250%", "1,431%", "1,250%", "—"]);
  expect(ui.container.querySelector("li")!.textContent).toMatch(/Tower.*Guild Battlegrounds · 11%/);
  expect(ui.container.querySelector("li img")?.getAttribute("src")).toContain("att_boost_attacker_gbg_multiplier");
  fireEvent.click(screen.getByText("Show separate bonuses"));
  expect([...ui.container.querySelectorAll("tbody tr:first-child td")].map(e => e.textContent))
    .toEqual(["1,250%", "40%", "—", "—"]);
});

const land = (expansions?: Expansions | null) => render(<ExpansionMap city={{ expansions } as LoadResponse} />);

it("counts the plots left, and says so when the map boundary is unknown", () => {
  land({ width: 2, height: 2, unlocked: [[0, 0], [1, 0]], locked: [[0, 1]], blocked: [[1, 1]] });
  screen.getByText(/2 of 3 unlocked/);
  screen.getByText("Not unlocked yet (1)");
  cleanup();
  land(null);
  screen.getByText(/unknown/);
  cleanup();
  expect(land(undefined).container.innerHTML).toBe("");
});

it("keeps the castle separate from buildings and clears it on a fresh upload", async () => {
  const overview = (bonus: number | null) => ({ army: {
    bonuses: { all: { ...zero(), "Red Attack": [69, 0] }, battleground: zero(),
      guild_expedition: zero(), guild_raids: zero() },
    totals: { all: { "Red Attack": 69 + (bonus ?? 0) }, battleground: {},
              guild_expedition: {}, guild_raids: {} },
    multipliers: [], castle_bonus: bonus,
  } } as never);
  const apiCall = vi.spyOn(api, "apiProduction").mockResolvedValue(overview(null));
  const city = { city_id: "a", buildings: [] } as unknown as LoadResponse;
  const ui = render(<ArmySummary city={city} />);
  await screen.findByText("69%");
  apiCall.mockResolvedValueOnce(overview(30));
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "11" } });
  await screen.findByText("99%");
  expect(apiCall).toHaveBeenLastCalledWith("a", 11);
  fireEvent.click(screen.getByText("Show separate bonuses"));
  expect(screen.getByText("99%").title).toContain("30%");
  ui.rerender(<ArmySummary city={{ ...city }} />);
  await screen.findByText("69%");
  expect((screen.getByRole("combobox") as HTMLSelectElement).value).toBe("");
});
