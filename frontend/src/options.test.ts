import { describe, it, expect } from "vitest";
import { applyPreset, budgetWarning, changedFrom, matchesQuery, sections, coverageNote, byGroup, cliPreview, initialValues, isModified, modifiedCount, fillerFailureNote, screenBanner, secondsToMinutes, specDefault } from "./options";
import type { OptionSpec } from "./types";

const specs: OptionSpec[] = [
  { name: "time_box", cli: "--time-box", label: "Time-box (s)", help: "", group: "budget",
    type: "float", default: 300.0, advanced: false, min: 1 },
  { name: "seed_polish", cli: "(webapp only)", label: "Seed-polish", help: "", group: "budget",
    type: "int", default: 0, advanced: false, min: 0 },
  { name: "patterns", cli: "--patterns", label: "Patterns per k", help: "", group: "search",
    type: "int", default: 200, min: 1 },
  { name: "k_start", cli: "--k-start", label: "k start", help: "", group: "search",
    type: "int_or_auto", default: "auto" },
  { name: "pattern_family", cli: "--pattern-family", label: "Family", help: "", group: "patterns",
    type: "choice", default: "comb", choices: ["comb", "lane"] },
  { name: "lane_cap", cli: "--lane-cap", label: "Lane cap", help: "", group: "patterns",
    type: "int_or_null", default: null, min: 1 },
  { name: "stub_priority", cli: "--stub-priority", label: "Stub priority", help: "", group: "patterns",
    type: "bool", default: false },
];

describe("specDefault / initialValues", () => {
  it("keeps booleans boolean, stringifies numbers, and blanks a null default", () => {
    expect(initialValues(specs)).toEqual({
      time_box: "300", seed_polish: "0", patterns: "200", k_start: "auto",
      pattern_family: "comb", lane_cap: "", stub_priority: false,
    });
    expect(specDefault(specs[6])).toBe(false);
  });
});

describe("isModified / modifiedCount", () => {
  it("compares against the spec default, not against emptiness", () => {
    const values = initialValues(specs);
    expect(modifiedCount(specs, values)).toBe(0);
    expect(isModified(specs[2], "700")).toBe(true);
    expect(isModified(specs[2], "200")).toBe(false);
    expect(isModified(specs[6], true)).toBe(true);
    expect(modifiedCount(specs, { ...values, patterns: "700", stub_priority: true })).toBe(2);
  });
});

describe("applyPreset", () => {
  it("applies the preset's keys", () => {
    const values = { ...initialValues(specs), patterns: "700" };
    const next = applyPreset(specs, values, { patterns: 20, time_box: 600.0 });
    expect(next.patterns).toBe("20");
    expect(next.time_box).toBe("600");
    expect(next.k_start).toBe("auto");
  });

  it("resets algorithmic knobs the preset does not name, keeps the time box", () => {
    const values = { ...initialValues(specs), k_start: "120", stub_priority: true,
                     time_box: "900" };
    const next = applyPreset(specs, values, { patterns: 20 });
    expect(next.k_start).toBe("auto");
    expect(next.stub_priority).toBe(false);
    expect(next.time_box).toBe("900");
  });
});

describe("byGroup", () => {
  it("groups consecutive specs while preserving spec order", () => {
    expect(byGroup(specs).map(([g, s]) => [g, s.map((x) => x.name)])).toEqual([
      ["budget", ["time_box", "seed_polish"]],
      ["search", ["patterns", "k_start"]],
      ["patterns", ["pattern_family", "lane_cap", "stub_priority"]],
    ]);
  });
});

describe("cliPreview", () => {
  it("shows only non-default parameters that have a real CLI flag", () => {
    const values = {
      ...initialValues(specs),
      patterns: "700", pattern_family: "lane", stub_priority: true,
      seed_polish: "8", // webapp-only: no flag, must not appear
    };
    const cli = cliPreview(specs, values);
    expect(cli).toBe(
      "uv run python scripts/exp_roads_first.py city.json " +
      "--patterns 700 --pattern-family lane --stub-priority",
    );
  });

  it("omits a false boolean, a blank nullable, and every untouched knob", () => {
    expect(cliPreview(specs, initialValues(specs)))
      .toBe("uv run python scripts/exp_roads_first.py city.json");
    const values = { ...initialValues(specs), lane_cap: "12", k_start: "105" };
    expect(cliPreview(specs, values))
      .toBe("uv run python scripts/exp_roads_first.py city.json --k-start 105 --lane-cap 12");
  });
});

describe("secondsToMinutes", () => {
  it("converts and floors at one minute", () => {
    expect(secondsToMinutes("300")).toBe(5);
    expect(secondsToMinutes("600")).toBe(10);
    expect(secondsToMinutes("30")).toBe(1);
    expect(secondsToMinutes("")).toBe(1);
  });
});

describe("budgetWarning", () => {
  it("is silent when a probe is a small share of the box", () => {
    expect(budgetWarning({ time_box: "300", probe_limit: "30" })).toBeNull();
  });

  it("warns when one probe exceeds half the box", () => {
    const msg = budgetWarning({ time_box: "60", probe_limit: "40" });
    expect(msg).toContain("over half");
  });

  it("warns hardest when one probe is as long as the whole box", () => {
    // the shipped defect: probe_limit=300 in a 120s box measured 292s (2.43x)
    const msg = budgetWarning({ time_box: "120", probe_limit: "300" });
    expect(msg).toContain("at least 300s");
  });

  it("is silent on missing or nonsensical values rather than shouting", () => {
    expect(budgetWarning({})).toBeNull();
    expect(budgetWarning({ time_box: "", probe_limit: "30" })).toBeNull();
    expect(budgetWarning({ time_box: "0", probe_limit: "30" })).toBeNull();
  });
});

describe("screenBanner", () => {
  const s = (verdict: string) => ({
    verdict, reason: "because", road_pressure: 0.9, consumers: 146,
    slack: 268, region_cells: 2736, building_area: 2468,
  }) as any;

  it("shows nothing for a city we expect to work", () => {
    expect(screenBanner(s("LIKELY"))).toBeNull();
  });

  it("shows nothing when the screen is absent", () => {
    expect(screenBanner(undefined)).toBeNull();
    expect(screenBanner(null)).toBeNull();
  });

  it("warns severely for UNLIKELY but still allows the run", () => {
    const b = screenBanner(s("UNLIKELY"))!;
    expect(b.severity).toBe("bad");
    expect(b.canStillRun).toBe(true);
  });

  it("warns softly outside the measured range", () => {
    const b = screenBanner(s("UNCERTAIN"))!;
    expect(b.severity).toBe("warn");
    expect(b.canStillRun).toBe(true);
  });

  it("only INFEASIBLE says the run cannot help", () => {
    // buildings already exceed the region -- the one case that is provable
    expect(screenBanner(s("INFEASIBLE"))!.canStillRun).toBe(false);
  });
});

describe("fillerFailureNote", () => {
  const ff = {
    failures: 3, mean_placed: 29.3, mean_total: 32, worst_placed: 27,
    top_unplaced: [{ name: "Cathedral", times: 3 }, { name: "Manor", times: 1 }],
  };

  it("says nothing when no layout died at the packing stage", () => {
    expect(fillerFailureNote(null, false)).toBeNull();
    expect(fillerFailureNote(undefined, true)).toBeNull();
    expect(fillerFailureNote({ ...ff, failures: 0 }, false)).toBeNull();
  });

  it("explains a run that found nothing, rather than leaving it blank", () => {
    const note = fillerFailureNote(ff, false)!;
    expect(note.heading).toContain("No layout");
    expect(note.heading).toContain("3");
    expect(note.detail).toContain("29.3 of 32");
    expect(note.detail).toContain("worst case 27");
  });

  it("names the buildings that had nowhere to go", () => {
    expect(fillerFailureNote(ff, false)!.blames).toEqual(["Cathedral", "Manor"]);
  });

  it("points at space, not at running longer", () => {
    // the actionable part: a longer run cannot fix a packing shortfall
    expect(fillerFailureNote(ff, false)!.detail).toMatch(/space problem/);
    expect(fillerFailureNote(ff, false)!.detail).toMatch(/than a longer run/);
  });

  it("reports discards as secondary when a layout WAS found", () => {
    const note = fillerFailureNote(ff, true)!;
    expect(note.heading).toContain("discarded");
    expect(note.heading).not.toContain("No layout");
  });

  it("singularises a lone failure", () => {
    expect(fillerFailureNote({ ...ff, failures: 1 }, true)!.heading)
      .toContain("1 candidate layout discarded");
  });
});

describe("coverageNote", () => {
  const cov = {
    "84": { generated: 200, surviving: 200, probed: 3 },
    "88": { generated: 200, surviving: 200, probed: 150 },
  };

  it("says nothing when every level was decided", () => {
    expect(coverageNote({ "84": ["FEASIBLE", 76] }, cov)).toBeNull();
    expect(coverageNote({ "84": ["INFEASIBLE", null] }, cov)).toBeNull();
    expect(coverageNote(null, cov)).toBeNull();
  });

  it("tells the user to raise the TIME-BOX when levels were unfinished", () => {
    const n = coverageNote({ "84": ["UNDERSAMPLED", null] }, cov)!;
    expect(n.advice).toMatch(/time-box/);
    expect(n.advice).not.toMatch(/probe limit/);
  });

  it("tells the user to raise the PROBE LIMIT when levels were undecided", () => {
    const n = coverageNote({ "84": ["INCONCLUSIVE", null] }, cov)!;
    expect(n.advice).toMatch(/probe limit/);
    expect(n.advice).toMatch(/not the time-box/);
  });

  it("never claims an unfinished level proved anything", () => {
    const n = coverageNote({ "84": ["UNDERSAMPLED", null] }, cov)!;
    expect(n.advice).toMatch(/say nothing/);
  });

  it("points at the least-tested level so the number is concrete", () => {
    const n = coverageNote(
      { "84": ["UNDERSAMPLED", null], "88": ["UNDERSAMPLED", null] }, cov)!;
    expect(n.worst).toBe("k=84: 3 of 200 skeletons tried");
  });

  it("survives missing coverage data", () => {
    const n = coverageNote({ "84": ["UNDERSAMPLED", null] }, undefined)!;
    expect(n.heading).toContain("never fully tested");
    expect(n.worst).toBeNull();
  });

  it("singularises one level", () => {
    expect(coverageNote({ "84": ["UNDERSAMPLED", null] }, cov)!.heading)
      .toContain("1 road count was");
  });
});


describe("advanced page sections", () => {
  const sp = (name: string, group: string, help = ""): OptionSpec =>
    ({ name, group, label: name.toUpperCase(), cli: `--${name}`, help, type: "int", default: 1 }) as OptionSpec;
  const all = [sp("a", "computer"), sp("b", "start", "solver seeds"), sp("c", "start"), sp("d", "zzz")];
  it("follows the server's order, unknown groups last", () => {
    expect(sections(all, ["start", "computer"]).map(([g, s]) => [g, s.map((x) => x.name)]))
      .toEqual([["start", ["b", "c"]], ["computer", ["a"]], ["zzz", ["d"]]]);
  });
  it("searches label, name, flag and help", () => {
    expect(all.filter((s) => matchesQuery(s, "SEEDS")).map((s) => s.name)).toEqual(["b"]);
    expect(all.filter((s) => matchesQuery(s, "--c")).map((s) => s.name)).toEqual(["c"]);
    expect(all.filter((s) => matchesQuery(s, " ")).length).toBe(4);
  });
  it("lists options changed from a base", () => {
    expect([...changedFrom(all, { a: "1", b: "2", c: "1" }, { a: "1", b: "1", c: "1" })]).toEqual(["b"]);
  });
});
