# FoE City Planner implementation plan through v2.0

Updated 2026-12-28 · [Latest release](https://github.com/Banamangas/foe-city-planner/releases/latest) · [Checks](https://github.com/Banamangas/foe-city-planner/actions/workflows/checks.yml)

**Goal for v2.0** — A player can import a city, describe what they own, choose a playstyle, compare feasible changes, and export a layout they can actually build. Every recommendation must account for space, roads, population, ownership and competing kit uses. Show production, boosts and population from the first step. The current road optimizer stays usable without an inventory. See [where each player request lands](#where-each-player-request-lands).

## Live checklist

This file tracks product delivery. Keep optimizer experiments and prior decisions in [the engineering log](todo.md). The sequence from v1.1.3 through v2.0 is a proposal. Split a release if its checks are not ready. Do not silently drop a requirement to meet a version number.

| Release | Outcome | State | Depends on |
| --- | --- | --- | --- |
| [v1.1.1](https://github.com/Banamangas/foe-city-planner/releases/tag/v1.1.1) | Playstyle analysis and offline safeguards | Published | [#51](https://github.com/Banamangas/foe-city-planner/pull/51) |
| [v1.1.2](https://github.com/Banamangas/foe-city-planner/releases/tag/v1.1.2) | Chains, offline upgrade and one-piece comparison | Published | [#52](https://github.com/Banamangas/foe-city-planner/pull/52) |
| v1.1.3 | Regression checks, square counts and the 24h production fix | [Tagged](https://github.com/Banamangas/foe-city-planner/releases/tag/v1.1.3) at b35ecb0 | Verify published downloads |
| v1.2.0 | Great Buildings, population, bulk edits, boosted totals, step 1–2 views and grouped free space | Great Building inspection, population estimates, bulk additions and storage and free-space grouping merged, step 1–2 views in review | v1.1.3 and game evidence |
| v1.3.0 | Compare the whole edited city, groups, Allies and booster losses | Planned | City totals and validated edit preview |
| v1.4.0 | Local inventory import, Ally roster and owned comparison | Needs sample exports | Import format and identity matching |
| v1.5.0 | Joint allocation of buildings, upgrades and selection kits | Planned | Inventory and verified kit rules |
| v1.6.0 | Explain and test place, keep and store recommendations | Planned | Scenario scoring and allocation |
| v2.0.0-rc.1 → v2.0.0 | Complete, recoverable planning workflow | Planned | All release checks below |

**Update rule for every contributor**

1. Before coding, pick a task ID below. Record the branch or PR, baseline and any blocker in the progress log. Keep each PR small enough to revert independently. Never push to `main`.
2. While working, keep the box open. Record evidence with the exact base and tested revisions in the PR. Update the matching task and log in the **same PR**. For new work, add an ID under the relevant release first.
3. Check off work only when its acceptance tests pass and evidence is linked. A checked box means the work has been verified. Publication is tracked separately. Update the release table after merging and again after verifying the published assets. Reopen a failed item and link the reproducer.
4. Every implementation, fix, refactor, dependency, data or workflow change follows the [verification rules](#verification-rules). Update [the changelog](../CHANGELOG.md) for user-visible changes. Use the [PR checklist](../.github/pull_request_template.md).

## Evidence and open inputs

Baseline [98c958d](https://github.com/Banamangas/foe-city-planner/commit/98c958dcc4a70d65c377ab23b2135c90cc4af594) is the published v1.1.1 tree. The following checks used local copies and aggregate results only. Keep real exports, player IDs, screenshots with identifying details, credentials and raw private API responses out of Git and public CI.

- [x] **BASE-01** Reproduced the per-entry limit. Python accepts 50, rejects 51 and 999, yet accepts two entries of 50. It also converts 1.9 and true to 1. The advanced editor clamps quantities to 50. The wizard increments one at a time and removes an entire pending row.
- [x] **BASE-02** Loaded 31 cities across six size and optimization groups. Nine had more than 50 on-map copies of one full `W_` ID in one era. The maximum was 188. These counts describe placed buildings only.
- [x] **BASE-03** Confirmed `space.removed_cells`, `added_cells` and `free_cells` already exist in [the edit report](../foeopt/editing.py). [Advanced mode](../frontend/src/components/EditsPanel.tsx) shows them. [Step 2](../frontend/src/wizard/steps/BuildingsStep.tsx) only reports building counts.
- [x] **BASE-04** No explicit population balance was found in the 31 exports. Of 7,827 on-map building instances excluding Town Halls, 710 had no matching ID in the 32,154-row statistics snapshot. The compact stats omit both zeros and absent fields. These counts do not establish which buildings affect population.
- [x] **BASE-05** All 31 `storedBuildings` arrays were empty. [Forge Hammer export](../foeopt/export_v3.py) uses that field for buildings stored by a plan. It cannot certify the player's entire inventory.
- [x] **BASE-06** Audited 31 v3 exports. All 413 `cityData` records of type `greatbuilding` contained an integer `level` (8–338), `max_level` and nonempty `bonuses`. Among the bonuses, 159 carried `isBonusMultiplier: true` with global or mode-specific targets. Current Great Building levels are available in this sample. Verify the values against the game before relying on them across formats.
- [x] **BASE-07** The supplied lookup contained 35 `W_` IDs with six timed options. In a replay of the API parser, 759 building and era combinations across 33 IDs in the local snapshot had different production totals when restricted to the 24h option. Verify the remaining two IDs separately. The bulk analysis view exposes flattened metrics. The local planner snapshot reproduced the error in PROD-01.
- [x] **BASE-08** No explicit Ally-to-room assignments or Ally levels were identified in these files. The API parser reads the first room and the analysis view omits the room fields. A Great Building bonus mentioning Allies cannot identify an occupant. All 31 exports had `mapData` rectangles of both 4×4 and 16×16 and 144 `blockedAreas` entries each, despite different city sizes. Neither array length measures remaining expansions.
- [ ] **INPUT-01** Reconcile a zero-base calculation against the game's displayed free population before and after a known edit involving a producer, a consumer and a Great Building. Check era changes, offline buildings, temporary effects and modifiers. Record which values are authoritative. One current city matched the in-game balance exactly. The after-edit comparison is still open.
- [ ] **INPUT-02** Obtain redacted inventory samples with stack counts, stored buildings, fragments, building-specific upgrades and a selection kit shared across at least two alternatives. Record the expected legal choices and remaining counts. Synthetic fixtures can start earlier.
- [ ] **INPUT-03** Verify set bonus thresholds, duplicate handling, adjacency, eligible levels and attribution against known game examples before adding them to scores.
- [ ] **INPUT-04** Compare a redacted export with the in-game Great Building panel at two levels and with the combat panel in two modes. Confirm units, rounding, effect scope, stacking order and which exported bonus values already include other effects. Request additional export fields only for proven gaps.
- [ ] **INPUT-05** Compare the same city before and after assigning or moving a Military Ally and a Science Ally. Obtain the host, slot, Ally ID, level, restrictions and observed deltas. If missing, request these fields from Forge Hammer and support an optional local record.
- [ ] **INPUT-06** Obtain a known map boundary and paired exports before and after one expansion. Confirm blocked terrain, locked areas, unlocked land, eligibility and remaining count against the in-game view. Keep uncertain tiles distinct.

## Where each player request lands

| Request | First work | What must follow |
| --- | --- | --- |
| Six production choices | v1.1.3 · PROD-01–03 | Default to the 24-hour option. Individual schedules are deferred. |
| Great Building levels, bonuses and population | v1.2 · GB-01–03, POP-01–06 | Import current effects early. Preserve protection and verify every edit. |
| Production boosts and lost output | v1.2 · BOOST-01–03 | v1.3 · SCORE-05–07 values each edit in the full city. |
| Military multipliers and conditional effects | v1.2 · GB-03, COMBAT-01–02 | Keep unquantified effects visible throughout comparisons. |
| Goods from earlier eras | v1.2 · GOODS-01–02 | Preserve detailed origins and compare three player-relative buckets. |
| Step 1 city totals and expansion map | v1.2 · VIEW-01, LAND-01–02 | Keep future land out of the optimizer. |
| Step 2 preset and weight icons, building hover | v1.2 · VIEW-02–04 | v1.3 · update both maps and comparisons together. |
| Allies and rooms | v1.2 · ALLY-01, v1.3 · ALLY-02–03 | v1.4–1.6 · reconcile ownership and avoid duplicate assignments. |
| Before/after by playstyle | v1.3 · SCORE-01–07 | v1.6 · rank verified changes by their effect on the entire city. |

## v1.1.2 — Finish the chain release

- [x] **CHAIN-01** [PR #52](https://github.com/Banamangas/foe-city-planner/pull/52) uses the connected main instance, each link's effective era, shared colour, one comparison entry and a conditional single-piece removal preview. Both maps identify the head. Disconnected and ambiguous groups are distinguished.
- [x] **CHAIN-02** [10bf53c](https://github.com/Banamangas/foe-city-planner/commit/10bf53c88fce3ae33d9e89c2654c536826f4f392) restored 8/8 groups and 54/54 members on offline upgrade. Four groups mixed eras. Staging rejected a legacy snapshot and accepted 10 families, 49 piece IDs, 23 eras. Use these as comparison baselines. Coverage may grow.
- [x] **PUB-01** [356e6aa](https://github.com/Banamangas/foe-city-planner/commit/356e6aab486daf60b9428a73854050a2c765d77b) checks the API chain version, catalogue membership and era coverage before publishing statistics. Removing one link-era row and its bonus from a 32,154-row replay slipped through the earlier publisher. The new check blocked it. The complete input produced byte-identical statistics.
- [x] **PUB-02** [#54](https://github.com/Banamangas/foe-city-planner/pull/54) checks the API quota before bulk downloads and between pages, handles HTTP 429 with a bounded retry and finishes validation before publishing. The companion API change adds per-key usage, batch estimates and live remaining quota. Local replay verified a 100-request key with 73 prior calls stopped after two checks. A full rebuild with 38 slots and a statistics-only refresh with 35 slots produced identical statistics.
- [ ] **PUB-03** Check the live quota headers and budget on the next normal Building list run from #54 or later. The successful retry of #33 used the earlier workflow. No additional forced refresh is needed solely for this check.
- [x] **CHAIN-03** [Building list #33, attempt 2](https://github.com/Banamangas/foe-city-planner/actions/runs/51335409982/attempts/2) published 32,154 rows with force enabled. All desktop builds validated chain version 1 and coverage of 10 families, 49 pieces and 23 eras. Replaying all 31 cities with the packaged data returned identical scores in clean and v1.1.1 cache scenarios, including eight connected groups, four mixed-era groups and one loose piece.
- [x] **CHAIN-04** [Desktop app #12](https://github.com/Banamangas/foe-city-planner/actions/runs/51344121630) passed all three native headless self-tests on [c792644](https://github.com/Banamangas/foe-city-planner/commit/c79264491c1625c3cd8f0be40e1307d1ef95e108). Verified matching packaged datasets and checked a single-piece removal preview on both maps in English and French in the browser. Manual installation, upgrade and rollback checks remain with the release owner under REL-04.

## v1.1.3 — Make edit previews trustworthy

**Chain removal on the step 2 map**

- [x] **CHAIN-05** Keep a removed chain piece in place, greyed out and clickable. Update the chain's score, percentile and colour from the planned removals, and say below the map that the remaining pieces are reconnected during the run. Never promise a repair the edit report marks as failed. Keep the comparison group and Analyze city on the original upload.

**PR A · Validation and tests**

- [x] **SAFE-01** Expand [Planner checks](../.github/workflows/checks.yml) beyond the current Python subset. Cover editing, API previews, optimizer submission, chains, legality, v3 export and reload, sessions and cancellation. Keep frontend tests and the production build. Run the longer suite separately. Test the checks with a deliberately failing fixture on a temporary branch.
- [x] **SAFE-02** Tie each preview to the loaded upload revision, normalized edits, relinking choices and data revision. Ignore stale responses after a new edit, reimport or undo. Clear outdated totals immediately. Prevent an edited run from advancing with a pending, failed or mismatched preview. Provide Retry and Undo. Keep the unedited route working.
- [x] **SAFE-03** Validate on the server again before queuing work. Exercise direct requests that bypass the UI. Return an actionable error with no job, partial edit or damaged saved layout.

- [x] **SAFE-04** Keep the submitted edits on every result through undo, save, reopen and resave. Reuse an exact preview on save only while its upload and catalogue are current. Revalidate every optimization.

**PR B · Changes panel in both editors**

- [x] **SPACE-01** Use the same normalized report for both editors. Show removed and added building counts, squares freed, squares added, net free-square change and free squares before roads. Count actual stored instances from `to_store`, including cascades exactly once. Explain direct removals versus additional stored pieces. Reattached pieces cost no additional squares.
- [x] **SPACE-02** Keep physical area separate from the theoretical road share used for scores. Show the uploaded road footprint separately and measured final road squares after optimization. A positive area balance cannot guarantee a legal layout.
- [x] **SPACE-03** Test removing three 2×3 buildings and adding four 2×2 buildings. The panel must show 18 freed, 16 added and **+2 free squares**. Also test zero edits, exact fit, overflow, chain cascades, shifted links, double-lane roads and reverting a batch. Verify the same numbers in both languages.

- [x] **SPACE-04** Use actual storage counts in Advanced mode's Run panel. Check both languages on narrow screens without horizontal page scrolling.

**PR C · Correct mutually exclusive production choices before showing city totals**

- [x] **PROD-01** Add an API regression fixture for `W_MultiAge_Expedition16aBase` in Bronze Age. The six alternatives are 40 coins (5m), 110 supplies (15m), 260 supplies (1h), 9 medals (4h), 10 goods (8h) or 5 FP (24h). The local snapshot credited everything together. Under the default, one daily collection grants **5 FP only** from this choice. Preserve independent passive effects and population.
- [x] **PROD-02** In an API PR, expose a versioned, machine-readable production choice or dedicated 24h projection in bulk analysis. Match 86,400 seconds by duration, independent of order. Resolve era-specific and `AllAge` components without losing common products. Keep the six display options available for other clients. Distinguish alternatives from simultaneous rewards and probability-weighted outcomes. Test duplicates, missing times, no 24h option, fixed cycles and random rewards. Expose ambiguous choices as unresolved.
- [x] **PROD-03** In a separate planner PR, consume the verified projection in the scheduled snapshot. Ensure the change triggers a rebuild even if the source timestamp is unchanged. Check older caches, catalogue references, mixed versions, compressed size and offline fallback. Trace the fixture through API → published statistics → both maps. Compare all timed variants and require unchanged results for unaffected rows. No per-building private API requests.

Exit when a delayed or failed preview cannot submit stale work and the summary agrees with the actual edited layout after reload. Verify the 24h fixture against the published projection before using it for city totals.

## v1.2.0 — Know the city before editing it

Start with Great Building inputs and population. Develop quantity controls in parallel and merge server validation before enabling them by default. Ship the calculation and interface changes in separate reviewable PRs. Unknown effects may leave totals partial without preventing a city from loading.

### Great Buildings and population inputs first

- [x] **GB-01** Read the original `cityData` by instance ID before geometry conversion. For Great Buildings only, use the actual `level` and exported `bonuses`. `max_level` is a separate field. Keep ordinary building identity keyed by full ID with level suffix and effective era. Check multiple levels of the same Great Building across exports. Never infer bonus values from the level alone.
- [ ] **GB-02** Normalize each verified effect once by source, level, target, unit and scope. Check `amount` versus `value`, direct production, population, army boosts and conditional powers. Prefer validated exported effects. Use a verified level table only to fill gaps. Allow local correction with explicit provenance when needed. Missing levels or effects must remain visible and invalidate only dependent results.
- [ ] **GB-03** Include Great Buildings in totals and inspection while keeping them protected from storage, ordinary upgrade kits and removal rankings. Preserve instance identity, level and effects through layout changes and v3 export. Explain conditional powers separately. For Arctic Orangery, show the reported chance of dealing 150% base damage against same-age units. Never convert this to a fixed attack percentage or treat an unpriced effect as worthless.
- [ ] **ALLY-01** Extend the offline catalogue with every room, compatible role and rarity where known. Distinguish room capacity, confirmed empty slots, occupied slots and unknown occupancy. Identify which effects depend on Ally data. Do not grant a bonus for an empty room.

### Available population is a hard constraint

- [ ] **POP-01** Start at **zero**. Sum signed effects of every active placed building, including Great Buildings, legacy IDs, consumers and buildings ignored by the preset. Exclude unplaced stock. Compare with the in-game balance. When coverage is incomplete, a player-confirmed available balance may anchor deltas for this city revision. Record its source and timestamp. Never add that balance to the calculated total or count a missing value as zero.
- [ ] **POP-02** Publish signed population effects with full ID, era and level variant, distinguishing a verified zero from missing data. Compare the API's population fields before normalization. Resolve automatic aging, production and demand, modifiers and conditional effects from validated examples. Keep a compact offline representation with version and coverage checks. Never ship the API key.
- [ ] **POP-03** For additive effects compute **after = starting free + signed effects added − signed effects removed + changes to retained effects**. Removing a consumer releases population. Removing a producer costs population. Recompute non-additive effects from the resulting city and count each change once. Show before, delta, after, data source, unresolved rows and exact shortfall.
- [ ] **POP-04** Allow an invalid draft so a player can correct it. Block application, optimization of the edited plan, recommendation and export if the balance is negative. Zero is legal. Verify the final result again on the server, including requests that bypass the UI and restored sessions. For multi-step plans supply a legal order that never dips below zero, or explain why it cannot be verified.
- [ ] **POP-05** If a change can affect population and its impact is unknown, mark it **Unverified** and request the missing balance or signed values. Never silently use zero. Allow browsing, editing and unchanged population-neutral rearrangements. Custom buildings must have an explicit effect or remain unverified. Invalidate previous checks on changed city, data or inputs.
- [ ] **POP-06** Test a zero-base city with a +40 producer and a −10 consumer. The starting balance is +30. Plan to store both. Final balance is 0 and the consumer must go first. Removing the producer first must be blocked with a deficit of 10. Repeat with a protected +40 Great Building as the only producer and reject storage of that building. Cover −1, 0, +1, 999 copies, mixed eras, upgrades, cascades, unknowns, old saves, undo and stale export requests. Verify preset changes cannot alter the population verdict.

### Exact quantities

- [x] **QTY-01** Give [AddBuildingDialog](../frontend/src/wizard/steps/AddBuildingDialog.tsx) a numeric field, stepper and quick add of one. Support **Add N**, **Set planned quantity to N**, **Remove N planned copies** and a separate clear-row action. Example — add 120, remove 17, set to 90, undo to 103. Zero clears an existing row only through an explicit action.
- [x] **QTY-02** Support **Store N existing copies** and **Restore N** separately. Group by full building ID including the level suffix, effective era and relevant chain target. Resolve actual instance IDs before preview. Exclude protected, pinned and already selected instances. Offer map selection or a deterministic proposed selection with a visible list. Ask the player to choose when effects differ. Never silently store another era or a chain head.
- [x] **QTY-03** Use one rule in [wizard helpers](../frontend/src/wizard/edits.ts), [advanced helpers](../frontend/src/edits.ts), custom buildings, sessions, API preview and optimization. Accept whole quantities **1–999 per distinct planned addition**. Normalize duplicate rows before enforcing 999. Include custom dimensions, road requirements and link target in identity where applicable. Keep different buildings independent. Real removals cannot exceed available copies.
- [x] **QTY-04** Replace silent rounding, clamping and boolean coercion with field errors. Test 1, 49, 50, 51, 188, 998, 999, 1,000, zero, negatives, decimals, blank, booleans and repeated rows. Convert UI input to an integer only after validation. Decide and test compatibility for old serialized quantities. Preserve unaffected edits on failure.
- [x] **QTY-05** Sum counts and footprint costs before expanding instances. Reject malformed or impossible batches cheaply. Include chain cascades in the final check. Avoid scanning every chain for each new copy. Keep one debounced request per settled change. Test 999 small buildings, 999 oversized buildings, many distinct entries, cancellation, restore and export with unique IDs. A valid quantity is not a guarantee of placement.

### City production, goods and army statistics

- [ ] **BOOST-01** Audit the API-to-[planner metric mapping](../foeopt/playstyles.py). The parser recognizes `FP boost`, `Goods Boost`, guild goods and special goods percentages that the current planner omits. Check each definition and unit, including coin, supply and medal effects. Version the offline snapshot, keep preset keys stable and test migration. Use the same calculation for displayed totals and scoring.
- [ ] **BOOST-02** Track base output, eligible base, applicable sources, bonus gained and effective output per resource and building. A Great Building can boost ordinary production. A normal source can also boost eligible ordinary buildings. Its own production and that of every other Great Building are excluded from production boosts, including FP and goods. Test ordinary and Great Building sources together. Verify which chains, packages, special goods and random rewards qualify, plus rounding per collection. Do not apply a boost twice to a value already adjusted.
- [ ] **BOOST-03** Use a common 24h reporting window and label collection assumptions. Separate base, boosted, expected random and conditional amounts. For fixed durations without a 24h choice, show the native cycle and the assumed collection count, or leave daily output unverified. Distinguish modelled production from observed collections. Preserve unavailable effects as unknown.
- [ ] **GOODS-01** Resolve each reward's actual era from its producing instance's effective era and the reward's offset. A connected chain member uses its own era. Then group the result relative to the player as lower, current or next. Only the era immediately above the player counts as next. Keep exact era totals available on demand. Flag unknown or out-of-range rewards. Keep guild and special goods separate.
- [x] **GOODS-02** For a player in era E, test an E−2 building's same-era and next-era goods. Both are lower. An E−1 building's next-era goods are current. An E building's next-era goods are next. Cover first and latest eras, automatic aging, mixed-era chains and boosts. Check that the detailed totals reconcile with the summary.
- [x] **COMBAT-01** Capture additive bonuses and multipliers separately for attack and defence of the attacking army and of the defending army. Preserve global and mode-specific targets, including GBG, GE and QI. Retain the source flag from the export even when the API lacks a mapping. Expand combined effects into the correct channels once.
- [ ] **COMBAT-02** Validate the formula with INPUT-04 before adding multipliers to scores. Show base, additive contributions, multiplier and effective result per mode. Test global only, mode only, both together, two sources and removal of an additive contributor. A GBG effect cannot leak into GE. Until verified, show the known values and label the unresolved impact.

### What the player sees

- [ ] **VIEW-01** On **step 1**, automatically show a compact production and stats overview after loading a city. Include the 24h assumptions, FP, goods buckets, other resources, population balance, army bonuses by mode, Great Building effects and data coverage. Let the player expand details and inspect unknowns. Keep loading and road planning usable offline or with incomplete stats. Leave the Analyze city button on step 2.
- [ ] **VIEW-02** On **step 2**, show one compact icon row per preset grouped into High, Medium, Low and Ignored. Publish and test the grouping rule for each preset's actual scoring mode. A zero direct weight can still have an indirect impact through boosted production. Mark a boost Ignored only if neither path contributes. Label unsupported data separately. Provide exact weights and explanations on focus or tap. Update immediately after changing or resetting weights.
- [ ] **VIEW-03** Reuse the same locally bundled icons in the weight editor, comparison and both maps. Default to icons with a persistent option to show text. Preserve numeric values, localized accessible names, keyboard navigation, tooltips and fallbacks for missing icons. Verify English and French at 390 and 1366 pixels without relying on colour alone.
- [ ] **VIEW-04** On hover, keyboard focus or tap, show the building's era, level where applicable, base → effective production and stats, active boost sources, effects provided to others, Ally room and chain context. Show uncertainty separately. Support protected buildings. On the removal map, inspecting a building on touch must not accidentally store it.

### Expansion visibility

- [ ] **LAND-01** On the step 1 map, outline the verified expansion grid and show unlocked, locked but available, blocked and unknown areas with a legend. Compute remaining expansions using the region boundary, rectangle union and validated grid rules. Separate remaining possible locations from currently unlockable entitlements. If entitlement data is missing, label it unknown.
- [ ] **LAND-02** Test the INPUT-06 pair, zero coordinates, mixed-size and overlapping rectangles, irregular edges, fully expanded cities and missing boundaries. Unlocking one confirmed plot must reduce the remaining count by one. Keep the overlay read-only. Verify identical solver inputs, roads and export geometry with it on or off.

### Group the free space

Requested outside the original sequence. It works on the final layout, after the road search.

- [x] **PACK-01** Repack the best layout with its roads fixed so the free squares form one large area. Keep every road need, two-lane path and chain link. Never lose the search's own layouts if this step fails. Code in [free_space.py](../foeopt/free_space.py).
- [x] **PACK-02** Use up to 15 seconds of the time remaining on runs of 5 minutes or more, including layout selection. Offer extra time behind a switch (30 s, 1 min, 2 min or custom), added after the run.
- [x] **PACK-03** Show each layout's biggest free rectangle, sort by it and mark packed layouts. Turn the whole-computer checkbox into a matching switch.
- [ ] **PACK-04** Say whether the free area can be reached from a road. Many buildings need one, and a tight road network often has no frontage left.

Exit when a batch can be entered, inspected, undone, saved, restored and exported with consistent counts and no negative population at any required step. Confirm the step 1 overview against a hand-calculated city and show the matching step 2 breakdown on both maps.

## v1.3.0 — Compare the actual city before and after

**PR A · Shared scenario calculation**

- [ ] **SCORE-01** Keep the upload immutable. Derive a candidate from the server edit report, normalized additions, retained instances and selected layout. Distinguish a provisional preview from a validated placement. Show original, candidate and difference for total weighted score, score per effective square, measured space, population and data coverage. Compute the city ratio from totals. Do not average building ratios.
- [ ] **SCORE-02** Reuse [the statistics projection](../foeopt/efficiency.py) and the existing preset definitions. Match full ID including the level suffix and effective era. Check automatic aging against the catalogue flag. Test two copies of the same ID in different eras. Use `width × length + min(width, length) / 2` for a road user and just the footprint otherwise. Keep half squares until display. A 3×4 road user costs 13.5 effective squares and 12 physical ones.
- [ ] **SCORE-03** Compare against either the original city's scored units or the eligible catalogue through the player's era, one vote per eligible ID at its latest allowed era. Freeze that reference, preset and data revision for both sides. Recompute both sides together after a change. Handle ties, missing era, an empty reference and all-zero scores. Show missing contributions in grey and flag incomplete totals. Avoid declaring a gain from dropping unknown buildings.
- [ ] **SCORE-04** Keep Analyze city on step 2. Synchronize preset, reference, legend and selection across the large map and removal minimap. Show the building name, era, raw contributions, weights and projected impact on click or keyboard focus. Keep red–yellow–green plus readable labels. Test keyboard, touch and bilingual text. Preserve the existing local weight editor, reset and bounds. Measure snapshot and bundle growth before adding metrics.

**PR B · Recalculate connections**

- [ ] **GROUP-01** Replace single-piece assumptions for batches with actual connectivity after removal, relinking and final placement. Sum the head once plus connected contributions at each member's own era. Count each member's area once. Give the group one score, colour and comparison entry. Resolve by actual instance. Distinguish detached, ambiguous and unknown pieces.
- [ ] **GROUP-02** Test two identical heads, a cut in the middle, multiple simultaneous removals, reconnection to another head, mixed-era goods, a missing bonus and undo. Compare incremental updates with a full recomputation. Never sum independent removal previews for a shared chain.
- [ ] **GROUP-03** After INPUT-03, implement set rules separately with threshold and duplicate tests. Count each unlocked bonus once. Recompute lost bonuses after storage. If rules are unverified, label the limitation and exclude affected comparisons from automatic recommendations. Keep verified chains usable independently.
- [ ] **DATA-01** Keep periodic statistics generation in the trusted workflow, using the existing secret and bulk data. No player-triggered private API calls. Track coverage by reason and era, including older non-`W_` IDs. Prioritize unresolved population effects over legacy scoring coverage. Reject corrupt or incompatible updates while retaining the last working pair of files.

**PR C · Allies and affected buildings**

- [ ] **ALLY-02** From INPUT-05, join each equipped Ally by identity, level, host instance and room. Confirm the appropriate host and city-wide scope of each effect. Apply Military Ally effects to the correct army and mode and Science Ally effects to eligible production. Check existing totals for embedded effects. Preserve unknown levels and assignments without estimating a best-case bonus.
- [ ] **ALLY-03** Recompute the consequences of storing, upgrading or moving a host under verified rules. Show displaced Allies, slot conflicts and lost output. Allow a legal reassignment or undo. Test two hosts competing for one Ally and one host with multiple rooms. Never silently relocate or duplicate an Ally. Flag comparisons affected by unknown assignments.

**PR D · Value each edit in the whole city**

- [ ] **SCORE-05** Score a removable booster by comparing the full city's weighted effective output with and without that instance, holding the preset, normalization factors and reference fixed. Include its own output and the change to every eligible producer. Use marginal points per effective square for city removal ranking. Preserve direct output separately. Never sum marginal scores to compute a city total. Avoid double credit for an output gain and the percentage that caused it. Keep catalogue-only estimates separate when a city context is missing.
- [ ] **SCORE-06** Fixture with one eligible producer giving 100 FP, a Great Building giving 40 FP and a separate +20% FP booster with no output. Total is 160 FP. Storing the booster costs 20 FP, storing the producer alone costs 120 FP, and storing both costs 120 FP. Recompute the batch together. Never sum individual losses. Repeat with a protected Great Building supplying the boost, with goods, and with an Ally or chain affecting production.
- [ ] **SCORE-07** On step 2 and on the result screen, show before, after and signed differences for the selected preset’s relevant stats, actual units and weighted points. Keep a toggle for all stats, including zero-weight effects. Show population and legality regardless of preset. A preset switch changes priorities and scores while physical production and population stay fixed. Invalidate previews when levels, assignments, schedules or rule versions change.

Exit when a hand-calculated mixed-era scenario matches both maps, the result screen and a fresh reload, with every score difference explained.

## v1.4.0 — Import an inventory locally

- [ ] **INV-01** From INPUT-02, document supported source formats and versions. Build a read-only parser with size, count and type checks. Parse into a temporary snapshot. On malformed input or cancellation keep the previous inventory intact. The existing city-only path must still work.
- [ ] **INV-02** Normalize each stack to its source identity, item kind, full item ID, era or era rule, integer amount and known building or recipe mapping. Separate ready buildings, stored copies, upgrade kits, choice kits, fragments and unsupported items. Preserve unresolved quantities for inspection. Keep them out of usable stock.
- [ ] **INV-03** Distinguish items already placed, newly stored by this plan and originally in stock. Replacing the same snapshot twice must leave stock unchanged. Test duplicate rows, legitimate split stacks, stale snapshots, different players or worlds and ambiguous matches. Ask for explicit reconciliation when identity is unavailable.
- [ ] **INV-04** Provide an optional import, review, replace and clear flow. Show import date, matched and unresolved counts and reasons. Keep data local to the active player and session. Avoid raw exports in logs and analytics. Make persistence explicit. Clearing inventory invalidates reservations and dependent recommendations.
- [ ] **INV-05** Add an **Owned** comparison using the city and confirmed ready inventory. Explain eligible variants and quantities. Keep City and Catalogue available. Show potential kit outcomes separately until allocation is solved. Do not let an unspent choice inflate the reference. Allow hypothetical additions in a clearly labelled sandbox.
- [ ] **INV-06** Reconcile owned Allies with confirmed occupants. An equipped Ally cannot be offered as a spare. Keep level, role, rarity and compatible hosts distinct. Reimporting inventory must not count an occupied slot twice.

Exit when repeated import, replacement, cancellation and reset conserve stock exactly, including an offline restart if saving was enabled. Compare a redacted real inventory with a manually counted expected result.

## v1.5.0 — Allocate shared kits once

- [ ] **KIT-01** Build a versioned recipe table from verified game mappings. Describe inputs, outputs, prerequisites, eligible eras and mutually exclusive options. Use full building IDs for each transition. Do not infer the next level by incrementing an ID. Detect cycles, unknown outputs and unavailable prerequisites. Only craft fragments with verified thresholds.
- [ ] **KIT-02** Model every plan as integer transactions with a starting stock, consumption, resulting stock and the instance being upgraded or placed. Reserve across the entire plan. Upgrading consumes the prior state. Prevent counting the base again, using the same kit twice or treating a planned removal as freely reusable without verifying storage rules and costs.
- [ ] **KIT-03** Show which specific stacks fund a choice, what remains, alternatives lost and any missing steps. Confirm a change to an earlier choice only after showing dependent actions that must be undone. Undo, redo and reload must reproduce the same balances. No actions are sent to the game.
- [ ] **KIT-04** Test one selection kit offering base A, base B or an upgrade to A. With no A, that kit alone cannot make upgraded A. With A already available, choosing the upgrade leaves no kit for B. Add two competing upgrades, partial fragments, multi-level chains, identical stacks and a player-locked kit.
- [ ] **KIT-05** Use bounded search with deterministic tie-breaking. Compare tiny cases to exhaustive enumeration. For larger inventories record states explored, time, peak memory and cancellation delay. Return only feasible allocations with a reproducible action order. Report unfinished search without claiming optimality.
- [ ] **KIT-06** Revalidate room eligibility, effects, production choice and population after each host upgrade. A normal building kit must never change a Great Building or Ally level. Undo must restore all assignments and the prior bonus totals.

Exit when replaying the complete action list from original stock produces the exact displayed city and remaining balances, with no negative stock or population at any step.

## v1.6.0 — Recommend what to place, keep and store

- [ ] **REC-01** Start from the unchanged city. Let the player choose preset, protected buildings, reserved kits and an edit budget. Offer a reviewable shortlist with the largest verified total gain and a lower-cost alternative where available. Explain why a red building may still be worth keeping for population, connectivity or a bonus.
- [ ] **REC-02** Use per-square efficiency to shortlist candidates. Rank full plans by change in total weighted output for the same preset and known coverage. Break ties by fewer scarce items, fewer moves and fewer road squares. Keep the unchanged option. Never recommend a lower-scoring default or call an uncertain result an improvement.
- [ ] **REC-03** Check the joint inventory ledger, population sequence, protected IDs, available land and dimensions before expensive search. Require a saved, legal placement with every required instance, actual road connections, two-lane rules and confirmed group bonuses. Re-score the actual placement. Distinguish impossible, unresolved and timed out. A free-area estimate alone cannot qualify a plan.
- [ ] **REC-04** Present a before/after map and action list with scores, gained or lost outputs by era, buildings added and stored, physical area, roads, population, kit costs and stock left. Allow lock, dismiss, recalculate and undo. Invalidate results on any change of city, inventory, catalogue, constraints or weights.
- [ ] **REC-05** Test a high-score building that cannot fit, a necessary producer, a weak-looking link that unlocks a strong chain, two competing uses for a rare kit, zero viable swaps and cancellation. Compare small maps with exhaustive feasible solutions. Benchmark candidate generation, allocation and layout checks separately. Keep the best verified plan if the time budget expires.
- [ ] **REC-06** Re-evaluate the whole city for each candidate. Include booster losses, mode-specific army multipliers, goods by era and displaced Allies. Only use unlocked land. Exclude protected Great Buildings from removal. Show conditional powers and incomplete comparisons explicitly. Never claim a verified gain when an unresolved effect could reverse the ranking.

Exit when every recommendation is reproducible from its listed inputs and passes independent validation after saving. Label bounded results as the best found within the time budget.

## v2.0.0-rc.1 → v2.0.0 — Complete the planning workflow

- [ ] **RC-01** Exercise import → preset → bulk edits → inventory → kit choices → placement → compare → save → restart → export, plus a city-only route. Make every stage reversible. Show the difference between a hypothetical layout and a verified owned plan. Keep an accessible way to resume the last valid city.
- [ ] **RC-02** Version saved plans separately from game exports. Migrate [version 1 desktop sessions](../frontend/src/wizard/session.ts) with a backup. Test v1.1.1 and v1.1.2 caches, absent inventory, stale catalogue, unsupported newer files, corrupt saves, interrupted writes and recovery. Never overwrite the original upload or the last good session on failure.
- [ ] **RC-03** Preserve the Forge Hammer v3 contract. Keep `cityData` unchanged, write the verified layout to `mapBuildings` and put exactly the stored instances in `storedBuildings`. Re-read the planned representation and check identity, quantities, era, coordinates, roads and legality. Keep the action list and inventory ledger in a separate local plan. Verify import into Forge Hammer with sanitized examples.
- [ ] **RC-04** Run a release candidate through the full matrix below. Test clean installs, upgrades and rollback on all supported desktop targets plus the browser runner. Verify offline operation after a failed refresh. Document limitations, controls, data retention and recovery in English and French.
- [ ] **RC-05** Resolve every blocker, add a reproducer for each fix and rerun affected scenarios plus the full suite on the final revision. Compare performance and placement quality against the previous stable release. Publish only after the release checklist is complete through the draft review.
- [ ] **RC-06** Reopen a city with a Great Building, mixed-era production, an Ally host and a booster. Compare step 1, step 2, the saved result and the restored plan. Check versioned local inputs, icon fallbacks, unknowns, expansion counts and zero population. Preserve the original Great Building levels and bonuses in the export.

Exit when a player can follow an independently verified action list, reopen it offline and recover the original city, with or without inventory. Preserve the stable v1.x download until v2.0 is verified.

## Deferred options after the core workflow

These items remain open without blocking v2.0. Schedule them separately after the supporting rules and data are reliable.

- [ ] **FUTURE-01** Offer per-instance production choices and bulk defaults for 5m, 15m, 1h, 4h, 8h and 24h where available. Save the choice and realistic daily collection count. Compare schedules on a common time basis. Keep 24h as the default where offered.
- [ ] **FUTURE-02** Explore hypothetical expansion unlocking only after LAND-01–02. Require confirmed eligibility, costs and placement rules. Run the solver on a separate proposed region with an explicit budget. Compare it with the unchanged city. Prove an unowned plot can never enter a normal export.

## Verification rules

These are proposed merge and release requirements. [Current CI](../.github/workflows/checks.yml) runs the regular and slow Python suites, frontend tests and a build. Attach manual results and explain skipped cases in the PR.

### For each change

1. **Establish the baseline.** Record base and candidate revisions, fixture version, environment, commands, seed and limits. For a bug, reproduce it on the base, add a failing regression test and demonstrate it passes on the fix. For new functionality, test the acceptance case and an invalid path. For a refactor, capture equivalent outputs first.
2. **Run targeted tests and the regression suite.** Use Python 3.12 and Node 24 for PR parity. Run from a clean checkout with development dependencies installed. Record passed, failed and skipped counts and each skip reason. Run missing release-critical fixtures privately or replace them with equivalent sanitized cases before sign-off.

   ```sh
   FOEOPT_NO_UPDATE=1 python -m pytest -q -rs -m "not slow"
   FOEOPT_NO_UPDATE=1 python -m pytest -q -rs -m slow
   (cd frontend && npm ci && npm test && npm run build)
   ```

3. **Test integration.** Exercise both editors, direct API calls, cancel/retry, stale responses, undo and save/reopen. For UI work, check English and French at 390 and 1366 pixels, keyboard and touch, and attach sanitized before/after screenshots. For data or packaging, include offline, first install, upgrade, truncated downloads, incompatible versions and fallback.
4. **Validate independently.** Compare expected and actual instance multisets. Verify no overlaps, rotations, out-of-bounds cells, missing buildings, bad chain links, invalid road access or two-lane violations. Validate the saved result again with [legality checks](../foeopt/legality.py). Check population and stock at every step as those features land. Never erase a valid result on error, cancellation or timeout.
5. **Benchmark base and candidate.** Use the same hardware, data, settings and workloads. Include wall time, memory, output quality and deltas. Use the matrix below. For a new operation unsupported on the base, report that explicitly, measure the new absolute cost and compare the existing path on both revisions. For documentation-only PRs, check links, headings, checklist IDs, whitespace and factual claims.
6. **Decide.** Block on new failures, crashes, hangs, data loss, illegal plans, unexplained regressions, missing critical evidence or leaked credentials. Triage any pre-existing failure against the base. Record limitations, mitigation and a tested rollback. Rerun after changes. Keep unverified tasks open. Tests reduce risk and cannot prove an absence of defects.

### Benchmark matrix

Use generated fixtures in public CI. Recheck the 31-city corpus locally when available. Publish only aggregates. Time runs serially under `scripts.bench.machine_lock`. For fast paths use two warm-ups and at least 30 measured samples per case, reporting median and p95. Measure cold starts separately. A repeatable slowdown above 10% in either timing triggers investigation before merge. Check smaller regressions too. Record peak memory separately from timing.

| Scope | Cases | Report alongside timing |
| --- | --- | --- |
| Preview, quantity, population | 0, 1, 50, 51, 188, 999, 1,000, split duplicates, oversized footprints and a cascade | Requests per settled edit, allocations on rejection, area and population agreement, cancel latency |
| Scoring, maps and offline data | `python -m scripts.bench_efficiency`, real cities, preset changes, mixed-era groups, cold and warm cache | Coverage, first paint, interaction latency, projection time, compressed data and desktop size, private API calls from clients (zero) |
| City totals and edit comparisons | 31 local exports, 24h fixture, mixed-era chain, multiplier scopes, booster removal, Ally displacement, expansion overlay | Step 1 load, step 2 preview, recalculation time, peak memory, exact deltas, cache and icon size, unchanged solver region |
| Inventory and kits | Small exhaustive examples, large repeated stacks, many shared choices and invalid data | Parse time, peak stock entries, search states, exact agreement on small cases, stock conservation |
| Recommendations and solver | Paired seeds, identical time limits, near-full and sparse cities, save and reload | Legal placements, unplaced counts, measured roads, score gain, timeout and cancellation rate |
| Release | Install, launch, import, edit, optimize, export and reopen on each target | Startup, memory, package size, recovery and compatibility with previous stable version |

For optimizer changes, apply [the existing experimental rules](todo.md#rules-for-every-agent-picking-up-an-item). Read [prior results](lessons.md), isolate the change behind a disabled option, use [the benchmark harness](../scripts/bench.py) and verify that treatment and control actually differ. Before changing defaults, run darkzig, FR16 and FR17 at 120 and 600 seconds with at least two paired repetitions each. Require no worse result in any pair and a strict improvement in at least one, with independently verified saved layouts. If inputs are unavailable, leave the default unchanged.

## Release checklist

Copy these IDs to the release PR for **each** version. Record the version and evidence in the progress log. Keep this reusable template blank.

- [ ] **REL-01** Review the milestone's task IDs, linked PRs, known limitations, test results, skipped cases, paired benchmarks and rollback instructions. Resolve blockers. Check translations and user documentation.
- [ ] **REL-02** Confirm the exact `## vX.Y.Z` heading in [CHANGELOG.md](../CHANGELOG.md) and run `python scripts/release_notes.py vX.Y.Z` with the actual tag. Match the PR's version and release notes to what ships.
- [ ] **REL-03** After approved merges, verify the release commit and its catalogue requirements. When data or packaging changes, refresh Building list on `main` as needed. Verify compatible versions, coverage and first offline launch. Stop on a stale or incomplete bundle.
- [ ] **REL-04** Run [Desktop app](../.github/workflows/desktop.yml) manually before tagging. Smoke-test Windows, Linux and Apple Silicon macOS artifacts and the web runner. Check a fresh installation and an upgrade. Confirm recovery with the previous stable package and backup.
- [ ] **REL-05** The release owner tags the reviewed commit only. Verify the resulting draft, notes and all three downloads. Publish manually after smoke tests. Never move a published tag.
- [ ] **REL-06** Verify the published downloads, update the release table and link the results. On a regression, reopen the task, preserve affected saves, document recovery and prepare a tested patch PR. Keep the previous known-good build available.

## Progress log

Append a row when work starts, changes status, is verified or ships. Include the task IDs, PR or revision, evidence and next step. Keep the PR as the detailed test record.

| Date | Tasks | State and evidence | Next step |
| --- | --- | --- | --- |
| 2026-12-22 | BASE-01–05 | [v1.1.1](https://github.com/Banamangas/foe-city-planner/pull/51) examined. 31 local exports. Selected Python checks passed 116, skipped 7 because four private fixtures were absent from the checkout. | Add repeatable sanitized cases in SAFE-01. |
| 2026-12-22 | CHAIN-01–02 | [#52](https://github.com/Banamangas/foe-city-planner/pull/52) verified on its branch. Fresh and upgraded cache results matched on 54 connected members. | Review, then CHAIN-03 and CHAIN-04. |
| 2026-12-22 | QTY-03–05 | Baseline only on [98c958d](https://github.com/Banamangas/foe-city-planner/commit/98c958dcc4a70d65c377ab23b2135c90cc4af594). Two rows bypass the per-entry limit. See measurements below. | Rebenchmark against the implementation. |
| 2026-12-23 | PUB-01, CHAIN-01–02 | [#52 checks](https://github.com/Banamangas/foe-city-planner/actions/runs/51325618180) passed. Local Python suite passed 1,113 with 68 skipped. All 220 frontend tests and the build passed. Both maps checked in English and French. The publication check took 17.5 ms median and 25.1 ms p95 on an isolated replay of 40 calls. | CHAIN-03 and CHAIN-04 remain open until the release owner merges #52 and the live data and packaged builds are verified. |
| 2026-12-23 | BASE-06–08 | [#53](https://github.com/Banamangas/foe-city-planner/pull/53) mapped player feedback to releases. Inspected Great Building levels, multiplier flags, production options and land data. | PROD-01 first. Confirm INPUT-04–06 before claiming complete effects or unlock eligibility. |
| 2026-12-23 | PUB-02, CHAIN-03 | #52 merged. The [first forced run](https://github.com/Banamangas/foe-city-planner/actions/runs/51335409982) stopped on HTTP 429 after uploading geometry. [#54](https://github.com/Banamangas/foe-city-planner/pull/54) covered that case offline and saved 25 admitted requests in the replay. | Deploy API headers and verify a live refresh after #54 merges. Keep CHAIN-03 and CHAIN-04 open. |
| 2026-12-23 | CHAIN-03–04, PUB-03 | [Desktop #12](https://github.com/Banamangas/foe-city-planner/actions/runs/51344121630) packaged the successful #33 retry. Windows, Linux and macOS contained identical data. Each native test produced 30 layouts and reduced road tiles from 24 to 4. Release notes extracted successfully. | Review the native apps, tag the tested revision and verify the draft. Check quota headers with the next normal refresh. |
| 2026-12-23 | SAFE-01–03 | [Preview safety](https://github.com/Banamangas/foe-city-planner/tree/codex/v1.1.3-preview) from a183a06. A disposable failing test triggered the expanded selector. Regression tests cover invalid requests, delayed responses, repeated imports, undo, retries and changed catalogue generations. | Review both CI jobs. SPACE and PROD follow separately. |
| 2026-12-23 | SAFE-02–03, SPACE-01–03 | Continued on `claude/project-thread-4drk2x`, merged with main 6acff50. A refusal by the server now states its reason and offers no Retry, additions stop at 50 copies with a message, and the advanced editor again saves a plan that does not fit yet (it still cannot run). Both editors share one space summary. Tests cover 18 freed, 16 used, +2, zero edits, exact fit, overflow, cascades, shifted links and double roads in both languages. Checked in a browser at 390 and 1366 pixels. | PROD-01–02 in the API, then PROD-03. |
| 2026-12-23 | PROD-01–03 | API side in [foe_buildings_database_api#39](https://github.com/Banamangas/foe_buildings_database_api/pull/39). Planner side in [#56](https://github.com/Banamangas/foe-city-planner/pull/56). Replayed the published 32,154 rows with the API branch: 759 rows across 33 IDs changed, the other 31,395 and all chains are identical, and the rebuild starts although the source timestamp is unchanged. The two remaining IDs of BASE-07 have no era rows, so they are not in the statistics. | Deploy the API, run Building list on main, then check the published fixture on both maps before ticking PROD-02 and PROD-03. |
| 2026-12-23 | CHAIN-05 | Branch `claude/project-thread-w3hbjw` on [a183a06](https://github.com/Banamangas/foe-city-planner/commit/a183a06). All 54 mid-chain removals tried across 30 local exports were reconnected by the server. A synthetic run returned every layout with the chain reconnected. Before and after compared in the browser, in English and French. | Review, then check the packaged app. |
| 2026-12-23 | PROD-02–03 | [Building list #34](https://github.com/Banamangas/foe-city-planner/actions/runs/51389210161) published 759 daily projections across 33 IDs. Replay matched all 448,931 bytes. All 31 cities agreed across clean installs and upgrades. Both maps showed 0.016 per tile for the Bronze Age farm using the default preset. | The next changed snapshot records per-era coverage. A forced refresh is unnecessary. |
| 2026-12-23 | SAFE-04, SPACE-04, PROD-03 | [v1.1.3 corrections](https://github.com/Banamangas/foe-city-planner/pull/57) from 33c1164. Verified saved history after undo, matching cascade counts, English and French at 320–1366 px, rejected unsupported versions, missing and ambiguous production checks. | Review CI and desktop checks before tagging. QTY-03 remains scheduled for v1.2. |
| 2026-12-24 | GB-01–02, COMBAT-01 | Started `codex/v1.2.0-great-buildings` from v1.1.3 (`b35ecb0`). Cross-check Forge Hammer values against foe-website before exposing them. | Validate imported effects on the 31-city corpus. |
| 2026-12-24 | GB-01, GB-02, COMBAT-01 | [Importer](../docs/great-buildings.md) verified across 31 cities. All 1,064 exported bonuses on 413 Great Buildings matched the website column units and values at the current level. Preserved all 159 multiplier flags. | GB-02 corrections and COMBAT-01 channel expansion remain open. Next, inspection and storage protection. |
| 2026-12-24 | GB-03, VIEW-01, VIEW-04 | Started `codex/v1.2.0-gb-inspection` on [#58](https://github.com/Banamangas/foe-city-planner/pull/58) (`f94977b`). Reproduced storage via editor and direct requests. | Verify inspection and recovery of older drafts. |
| 2026-12-24 | GB-03, VIEW-01, VIEW-04 (partial) | [Inspection and storage protection #59](https://github.com/Banamangas/foe-city-planner/pull/59) verified in EN and FR at 390 and 1366 px. Rejected 413 storage attempts on 31 cities. Tested older sessions and exports. | Keep these tasks open for totals, rankings, kits and inspection of all buildings. Next, signed population coverage. |
| 2026-12-24 | POP-02 (partial) | [API #40](https://github.com/Banamangas/foe_buildings_database_api/pull/40) resolves era-specific values before using common defaults. Replayed 32,154 pairs on `4c001fe` and `21eb113`. Changed 21 population values for Steelport Warship level 2 only. The 13,501 rows without a compact population value still lack a coverage signal. | After deployment and data refresh verify 13,500 in Arctic Future and 39,563 in Stellar Age Discovery. Distinguish missing data from zero before enforcing balances. |
| 2026-12-28 | GB-01, GB-02 (partial) | #58 review on `f94977b`. Reproduced off-grid duplicates and conflicting bonus values. All 23 importer tests passed after the fix. Verified 413 Great Buildings and 1,064 effects across 31 cities. | Check session recovery and inspection on #59. |
| 2026-12-28 | GB-03, VIEW-01, VIEW-04 (partial) | #59 review on `377707f` with #58 merged at `91590b8`. Tested draft recovery separately from saved plans, unanswered connection choices, inspection without effects, and French percentages. Chromium returned focus in all eight EN/FR keyboard checks. All 256 frontend tests and the production build passed. | Review #59 alongside #58. |
| 2026-12-28 | GB-03, SAFE-04 | Desktop recovery also exposed field sorting on cached city reads. Keeping the original field order restored matching city IDs and load responses on 31/31 exports (previously 0/31). Verified the saved session after undo, a discarded plan and an unanswered step 1 in EN and FR. | Keep old IDs and cache format intact. Check native builds before release. |
| 2026-12-28 | v1.1.4 | Requested outside the roadmap. When a file's plan differs from its in-game city, step 1 and advanced mode ask which one to load. Built on v1.1.3 so it can ship before v1.2.0, then merged with main. On a real 180-road city, one-minute runs exported 86 roads, reopened as a plan and exported 83, with the in-game city unchanged. All 31 local exports mirror their city, so none triggers the question. | Tag the v1.1.4 commit, not main. |
| 2026-12-28 | GB-01, GB-03, POP-02 | #58 and #59 merged at `f43cd77`. Started `codex/v1.2.0-population-catalog` there. The raw lookup already downloaded for the Building list includes signed population and older era-specific requirements. | Compare with API #40, preserve unknowns and verify actual city coverage. INPUT-01 still needs a game comparison. |
| 2026-12-28 | INPUT-01, POP-01–03, POP-05–06 (partial) | [Direct population](../foeopt/population.py) matched one independent in-game balance including a Great Building. Offline rebuild agreed with API #40 on all 32,154 modern rows. Seven examples confirmed that valid era records can omit neutral effects. Confirmed both retired Sentinel Outpost levels as neutral. All 7,858 placed instances in 31 more exports resolved. Synthetic tests cover signed deltas, linked storage and missing inputs. | Check an actual edit in game and any conditional modifiers. Refresh Building list after merge. Keep enforcement, ordering and player-confirmed fallback open. |
| 2026-12-28 | POP-01–03, POP-05, REL-03 (partial) | Reviewed #60 at `ba81371`. Desktop packaging now requires supported, nonempty population data. Older lists still load and future versions retain geometry. Isolated invalid entries and unrelated Great Building effects. The only four catalogue changes were neutral main-city decorations. All 31 city balances matched in paired tests. | Check published data after merge. Keep retirement policy and in-game edit validation open. |
| 2026-12-28 | POP-03, POP-05, VIEW-01 (partial) | Started `codex/v1.2.0-population-overview` from [#60](https://github.com/Banamangas/foe-city-planner/pull/60) at `a47762c`. Checked import, storage, shortfall and undo in Chromium in English and French at 390 and 1366 px, plus both languages in advanced mode at 1366 px. Tests cover partial balances and stale previews. Integrated the layout choice from #62 and checked that switching the source replaces the population estimate. | Estimates remain advisory. Verify a real edit and add server checks before release. |
| 2026-12-28 | POP-03, POP-05, VIEW-01 (partial) | Reviewed #61 at `441604e` with #60 at `e7f72d0`. Both editors keep pending, failed and refused estimates blank and announce the result once. Chromium checks in English and French at 390 and 1366 px covered rapid removals, failure, refusal, retry and undo. The list below the wizard summary moved 0 px during checks, down from 189–282 px. | Verify an edit in game before enabling enforcement. |
| 2026-12-28 | POP-01–03, POP-05, QTY-03–05 (partial) | #60 and #64 merged. Started `codex/v1.2.0-quantity-validation` from `e409647`. The server validates 1–999 per distinct addition, counts repeated rows together, rejects impossible batches before expansion and reuses placement scans. Paired 31-city checks matched the old reports for 1 and 50 copies. The 999-copy synthetic plan exported and reopened. | Merge server validation before enabling controls. Verify in-game population after a known edit. Run Building list before packaging. |
| 2026-12-29 | QTY-01–05 review | Checked #65 and #66 on `7ac20b9`. The advanced shortcut mixed eras or chains in 167 of 874 repeated groups and included four groups of chain heads. Matched independent selections for 7,858 buildings across 31 exports. Median grouping time across all 31 fell from 30.71 to 2.36 ms (Node, 2 warm-ups, 30 samples). Covered automatic storage, relinking, delayed searches, draft counts and quantity limits. | Keep these cases in both editors when comparing before and after production. |
| 2026-12-28 | QTY-01–05 | Added quantity controls to both editors on top of [#65](https://github.com/Banamangas/foe-city-planner/pull/65), on `claude/project-thread-ga2n38`. Planned copies can be added, taken off, set and cleared. Existing copies are stored or put back per full ID, era and chain, and never include Great Buildings or chain main buildings. Undo goes back one change. Rejected quantities change nothing. Replayed 420 random edits on 30 local exports for #65: 414 identical to `e409647`, 6 newly refused because they could never fit. Chromium at 1366 px in English and 390 px in French, no horizontal scrolling. | Merge #65 first. No pinned buildings exist yet, so nothing to exclude there. |
| 2026-12-28 | BOOST-01–03, GOODS-01–02, VIEW-01 (partial) | #65 and #66 merged. Added [daily production](../docs/production.md) to step 1 with base, boost, Great Building and total columns, boost sources and buildings not fully counted. The statistics file gains an optional `boosts` field beside the unchanged rows. The API already sends the four missing percentages. Rules and newest-age goods follow FoE Helper. Ran on 30 local exports with boosts derived from the raw lookup, 14–91 ms per city. | Run Building list after merge and before packaging. Compare totals with real collections in game. Still open: the same boosts in playstyle scores, exact era totals, native cycles without a 24h option, army bonuses in the overview. |
| 2026-12-29 | BOOST-01–02, GOODS-01 review | Checked #67 at `691534e`. Grouped linked production by main and reward age before rounding. Blocked empty boost publications. On 31 local exports, existing base amounts, Great Building output and missing sources matched. Median overview time with simulated boosts fell from 43.80 to 38.31 ms per batch. | Rebuild Building list after #67 reaches main. Confirm rounding on a real boosted collection with linked pieces and mixed reward ages. |
| 2026-12-29 | VIEW-01–04, COMBAT-01, LAND-01–02 (partial) | Step 1 shows army bonuses per army and mode, with multipliers listed and not applied, and an [expansion map](../docs/production.md). Step 2 shows the icons of each playstyle and building details by mouse, tap or keyboard. All 31 local exports share the same 144 blocked plots on a 23×23 grid with no overlap, which leaves 385 buildable plots. Icons are drawn for the app. | COMBAT-02 needs INPUT-04. LAND needs the INPUT-06 pair to confirm that one unlock lowers the count by one in a real city. ALLY-01 and Ally rooms in the details are still open. |
| 2026-12-29 | GOODS-01, VIEW-04, LAND review | Reviewed #71 at `29aaf46`. Fixed latest-age reward collisions in 16 of 31 exports. All 7,858 buildings now reconcile with city base totals. Verified keyboard inspection in Chromium in EN and FR at 390 and 1366 px. Incomplete corner data now leaves the expansion count unknown. | Keep INPUT-04 and INPUT-06 open for in-game comparisons. |

Baseline method — Python 3.12, Linux AMD EPYC 9V74, serialized `apply_edits` on the 20×10 [editing fixture](../tests/test_editing.py) with 1×1 `DECO` additions, two warm-ups and 40 timed calls per accepted case. The p95 is the 38th sorted sample. Peak Python allocations come from a separate tracemalloc run. These figures exclude HTTP, rendering and layout optimization. Rerun both revisions on the same machine for the bulk-edit PR. The targeted baseline covered editing, edit API, v3 export and API, chains, legality, efficiency and offline tests.

| Submitted quantities | Result | Median | p95 | Peak Python allocations |
| --- | --- | --- | --- | --- |
| 1 | 1 added | 0.10 ms | 0.23 ms | 14.2 KiB |
| 50 | 50 added | 4.05 ms | 6.00 ms | 63.9 KiB |
| 50 + 50, same ID | 100 added | 12.63 ms | 18.85 ms | 122.5 KiB |
| 51 or 999, single row | Rejected | — | — | — |

### Free-space grouping

| Date | Tasks | State and evidence | Next step |
| --- | --- | --- | --- |
| 2026-12-28 | PACK-01–03 | Built on a88d3d2. 30 local exports, 15 s, 2 threads: the biggest free rectangles add up to 1,375 squares instead of 503, better in 24 cities, every layout legal with identical roads. Nine saved planner results: 261 to 571. A 5-minute run in the browser ended at 4:57. Checked in English and French at 390 and 1000 px. | Review, then PACK-04. |
| 2026-12-29 | PACK-01–02 review | Reproduced loss of a completed search on a ranking exception in #63. Kept its legal layout and tested expired, short and extended budgets. An expired 300 s run now grants 0 s of automatic packing instead of 5 s. | Check road access separately under PACK-04. |

### Population checks

| Date | Tasks | State and evidence | Next step |
| --- | --- | --- | --- |
| 2026-12-29 | POP-03–06, partial | Recheck direct population before optimization and both Forge Hammer export paths. Keep drafts editable and show a population-safe order for independent changes. Tested zero, ±1, 999 copies, protected Great Buildings, chain storage, undo and stale exports. All 31 original cities passed offline submission checks. Removing ordinary providers caused 31 deficits and all were refused before search. Median population preview CPU time across the batch went from 1.99 to 2.01 ms in 30 paired runs. | INPUT-01 still needs a matching in-game after-edit reading. Keep missing effects unverified. Confirm modifiers and support corrections before treating estimates as complete. |
