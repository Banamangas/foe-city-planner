# UNKNOWN probes (backlog S6), 2026-12-17

**Result.** Under the position model, the UNKNOWN probes are almost all infeasible
skeletons that CP-SAT cannot *prove* infeasible when the model has no objective. Asking
the same question as an optimisation ("place as much building area as possible";
SAT iff everything fits) decides every one of them, nearly always in under 2 s:

- 63 of 63 sampled UNKNOWNs decided: 2 SAT, 61 UNSAT (proven by CP-SAT's objective bound).
- No contradiction with the current probe on the 99 probes it had already decided.
- Probe time on the 162-probe sample: 1,660 s down to 160 s.
- End to end on 4 cores (300 s, app settings 1x2): never worse in 6 pairs, better in 4.

The study used a harness-only drop-in (`scripts/unknown_probes/maxplace.py`). It was then
built as an engine option, `probe_objective="area"`, and measured again (sections 7-8). The
owner chose not to ship it: the option was removed again (it lives in commit dc722d1 of
branch claude/project-thread-75ev7a, PR 22's history) and only this write-up and the study
scripts were kept.

## Earlier work, and why it did not settle this

- 2026-07-15 "UNKNOWN autopsy" (8 darkzig UNKNOWNs at 900 s x 12 threads: 0 SAT, 4 UNSAT,
  4 UNKNOWN) and #8 parameter portfolio (1/20 = noise) both ran on the **item** model.
- 2026-11-11 position model removed the item symmetry; the lessons say a negative result
  only transfers to the same mechanism. S6 ("sample 40 UNKNOWNs per city and re-solve")
  stayed open. This study is S6, on the position model.

## Setup

Cities rebuilt from `docs/records` (`scripts/unknown_probes/rebuild_city.py`, from the
alt-solvers branch: no chains, so slightly easier than the real cities). 4-core VM
(about a low-end laptop). Skeletons from the BEST_PRESET generator (nonuniform, band 3-4,
full TH anchors, 200 per level) and the production prefilter (it rejected none);
8-12 sampled per level around each city's walk range. Probes: production position probe,
30 s x 2 threads, 2 at a time (`sample.py`).

## 1. What UNKNOWN probes look like (30 s, current probe)

| city | levels | probes | SAT | UNSAT | UNKNOWN | UNKNOWN share of probe time |
|---|---|---|---|---|---|---|
| FR16 | 76-88 | 48 | 13 | 8 | 27 | 97% |
| FR17 | 105-121 | 50 | 2 | 39 | 9 | 91% |
| darkzig | 103-115 | 40 | 25 | 0 | 15 | 91% |
| FR24 | 222-238 | 24 | 0 | 24 | 0 | 0% |

Time is bimodal: decided probes take 0.2-1 s (a few SATs 7-14 s); UNKNOWNs always run
to the limit. In a 300 s laptop run the walk ends at 80 s, so the current probe finishes
only 2-6 probes per run; the rest are UNKNOWNs cut off by the deadline.

## 2. What did not decide them

| attempt | result |
|---|---|
| Same probe, 180 s x 2 threads (FR16, 15 of 27) | 1 SAT (at 41 s), 14 still UNKNOWN |
| `linearization_level=2` (LP relaxation), 30 s (FR16, 27) | 0 decided |
| Plain SAT solver (CaDiCaL via pysat, same model as CNF) | far slower: an UNSAT CP-SAT proves in 0.2 s took 184 s |

## 3. The change that decides them: maximise placed area

Same position model (same anchors, same at-most-one per cell, same two-lane tiles), with
two changes (`maxplace.py`):

1. each class's `sum(anchor literals) == members` becomes `<= members`;
2. objective: maximise sum of placed area; stop as soon as a solution places everything
   (SAT) or the best bound drops below the total area (UNSAT, a proof).

Why it works: with no objective CP-SAT only has propagation to refute a packing; with an
area objective it gets an LP bound on how much area the frontage can host. On FR16 the former UNKNOWNs miss
by 8-44 cells of area (the clear UNSATs by up to 147): small enough to defeat propagation,
large enough for the bound.

| city | old -> new status | probe seconds old -> new | new p50 / p90 / max |
|---|---|---|---|
| FR16 | 13 SAT=SAT, 8 UNSAT=UNSAT, UNKNOWN -> 1 SAT + 26 UNSAT | 837 -> 15 | 0.31 / 0.37 / 0.85 s |
| FR17 | 2 SAT=SAT, 39 UNSAT=UNSAT, UNKNOWN -> 9 UNSAT | 298 -> 23 | 0.42 / 0.59 / 1.12 s |
| darkzig | 25 SAT=SAT, UNKNOWN -> 1 SAT + 14 UNSAT | 495 -> 79 | 1.76 / 3.51 / 5.18 s |
| FR24 | 24 UNSAT=UNSAT | 31 -> 44 | 1.74 / 2.61 / 3.75 s |

Cost: easy probes are a little slower on the larger cities (darkzig SAT median 1.1 -> 1.8 s,
FR24 UNSAT median 1.3 -> 1.7 s). The FR16 UNKNOWN that 180 s of the old probe needed
41 s for is SAT in 0.96 s.

## 4. End to end (4 cores, 300 s, workers 1 x probe_workers 2, improve mode)

| city | current | new probe | walk (current -> new) |
|---|---|---|---|
| FR16 | 72, 72 | **68, 68** | 2 finished probes -> 135-152; lowest feasible k 84 -> 76 |
| FR17 | 106, 107 | 106, 106 | 6 -> 93-97 probes; lowest feasible k 125 -> 119; final count made by polish |
| darkzig | 95, 97 | 93, 96 | 4-5 -> 11-12 probes; lowest feasible k 111 -> 105 |

Never worse in 6 pairs, better in 4. Caveats: 2 reps; darkzig's rebuilt start layout is not
used by seed_input (both arms start from scratch); during FR16 new-probe rep 1 a stray test
process held one core (rep 2 was clean and also gave 68); best layouts went through the
production `validate()` but were not re-verified with `bench.py verify`.

## 5. Pre-signals (can the app skip UNKNOWNs before launching them?)

Cheap features (k, frontage, adjacency capacity, coverable cells / area, anchors per class)
separate UNKNOWN from decided probes inconsistently: ROC-AUC 0.61-0.67 on FR16, 0.71-0.94
on FR17, 0.75-0.99 on darkzig, with no single feature good everywhere. Skipping would also
drop real SATs (1 of 27 on FR16, 1 of 15 on darkzig, both at levels the run never
reached otherwise). With the new probe an UNKNOWN costs 1-5 s instead of 30 s, so a skip
rule is not worth building.

## 6. Shorter probe limit (owner's question)

With the current probe a 5 s cap would have lost 2 of 13 FR16 SATs and 1 of 2 FR17 SATs,
and the 2026-11-12 desktop A/B saw a 10 s cap cost FR17 2 roads at 600 s. With the new
probe every sampled probe finished within 5.2 s, so the limit stops mattering; 10 s would
keep a margin.

## 7. As an engine option, with PR 21 (polish the uploaded city first)

`probe_objective` = `"none"` | `"area"` (`foeopt/roads_first.py`, `_maximise_placed_area`),
threaded through the worker pool, the sequential path, the queue scheduler and the webapp
options; off by default. Tests: `tests/roads_first/test_probe_objective.py` (agreement with
the feasibility probe on 60 random small instances, legal SAT placements, the two-lane
tile, plumbing).

Same 4-core VM, 300 s, app sizing after PR 21 (1 x 2 threads, rebase_first 20 s),
rebuilt cities (`docs/experiments/2026-12-17-unknown-probes/ab-pr21/`):

| city | main (PR 21) | + probe_objective=area |
|---|---|---|
| FR16 | 69, 69 | **68**, 69 |
| FR17 | 106, 107 | 106, **106** |
| darkzig | 97, 97 | **95, 96** |

Never worse in 6 pairs, better in 3. PR 21's early polish already took most of FR16's gain
(the walk without the area probe now also starts from 70 at 18 s); the area probe still
lets the walk reach lower levels (lowest feasible k: FR16 84 -> 80/76, darkzig 111 -> 105;
FR17 121 feasible where the current probe proved no level in the walk's 80 s).

## 8. Owner's laptop (stronger than the VM), 2026-12-17 evening

`bench.py run --app-sizing`, same rebuilt cities, 300 s, 2 reps, verified layouts:

| city | preset | area |
|---|---|---|
| darkzig | 88, 90 | 90, 87 |
| FR16 | 67, 67 | 67, 67 |
| FR17 | 103, 103 | 103, 103 |

Better 1, worse 1, tie 4: the gate says REJECT at that sizing. The +-2 darkzig swing is
within its known noise. On the stronger machine the run is not short of probe time, so
deciding UNKNOWNs faster no longer changes the final count. **Decision (owner, 2026-12-17):
not shipped; kept in the docs only.** Revisit if probe time becomes the limit again, e.g.
on a real 4-core laptop run or a denser city.

## To adopt (not done)

- The backlog gate wants the 16-core desktop (120 s and 600 s, 2 paired reps, layouts
  re-verified by `bench.py`); it is not available. Next best: the owner's laptop with
  `scripts/bench.py run --app-sizing` (sizes arms like the app on that machine).
- Then switch it on (BEST_PRESET, or only on small machines like rebase_first).
- The "missed area" of an UNSAT (objective value) is a free near-miss score that the
  mutation phase could use to pick skeletons to mutate.
