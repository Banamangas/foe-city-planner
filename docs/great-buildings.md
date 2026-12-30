# Great Buildings in city imports

The load response includes `great_buildings`, keyed by the same instance IDs as
`buildings`. Join the two by ID, never by position, display name or array index.
Only placed Great Buildings are included. Off-grid copies cannot mask a
placed building. Two placed copies with the same instance ID have unknown
levels and effects. Each record reports its source section,
current level, separately reported maximum, list of effects and a `partial` flag
for incomplete effects. Missing levels are null independently of effect coverage.
The original export remains the source of truth for saving and restoring a city.
The road solver receives the same geometry as before.

## Reading an effect

- Keep `category`, `type`, `target` and `multiplier` together. For example, a
  Guild Battlegrounds attack bonus stays separate from a global bonus or
  multiplier until the [army overview](production.md#army-bonuses) calculates totals. A reported critical hit chance is a conditional power.
- Use `value` with `unit` and the optional `amount` with `amount_unit`.
  An amount of −1 is absent. Zero remains zero. For Blue Galaxy, the amount
  is the number of collections and the value is a percentage. For Temple of
  Relics, the amount is the percentage. Never add the two columns.
- Unrecognized units, malformed records, absent bonuses and duplicate effects
  mark coverage partial. Identical bonuses appear once. When bonuses with the
  same type, target, category and multiplier disagree on value or amount,
  omit the entire conflicting bonus and keep unrelated effects.
  Values with unknown semantics are for inspection only.
  No effective combat multiplier, population balance or boosted production is
  calculated here. No effects are inferred from a maximum level or a nearby row.

## Missing production and army bonuses

Open a Great Building in the step 1 list or on the step 2 map. If the file
identifies an active bonus but omits its value, choose **Enter a value from
the game**. Use whole numbers for production and percentages for boosts.
A boost can exceed 100%. A reported zero already counts as a value.

**Your entry** applies only to that instance. Production boosts update
eligible buildings and their playstyle scores. A Great Building’s own
production stays unboosted. Army bonuses and multipliers affect the
estimated totals for their modes. They do not change removal scores.
Each overview counts entered and omitted values separately. The import
warning still describes the original file. **Clear my entry** or loading
a city again removes the correction. Saving and exporting keep the original
bonus data.

The planner offers this field only for supported resources, boosts and
army channels. It needs an explicit target for army bonuses and a known
collection count for paired coin and supply boosts. Conflicting duplicates,
unrecognized targets and ambiguous multi-age guild goods stay unresolved.

### Preview requests

For eligible gaps, the load response supplies a `bonus_revision` for the
upload and a `gap.key` for each editable value. Send the revision as
`revision` and the complete map of entries as `values` in a JSON POST to
`/api/cities/<city_id>/production` or `/api/cities/<city_id>/efficiency`.
Use the returned keys as opaque identifiers. The server rejects stale
uploads (409) and invalid values or unknown keys (400). Both endpoints
still accept GET for the original city. No correction is stored on the server.

## Conditional powers

Open a Great Building in step 1 or select it on the step 2 map. The
**Conditional powers** section shows when an effect can trigger and which
collections, battles or other actions qualify. The planner keeps these
powers separate from daily production, army totals and removal scores.

For example, a level 100 Blue Galaxy can report 65% for the first 13
eligible collections. If the file contains only that chance for the
double collection bonus, the planner can show 13 from its offline table.
The Quantum Incursions bonus has its own count and chance.

When one field is missing, **Enter a value from the game** lets you
supply it or replace the suggestion for this building. Enter a percentage
between 0 and 100 or a nonnegative whole count. Zero is a valid entry.
**Clear my entry** returns to the table value or a dash. The list and
map share your correction until the next city load. It stays out of
saved sessions and Forge Hammer exports.

### How the planner handles missing values

- The export must identify the active power. An absent bonus list,
  a conflicting duplicate or an unsupported scope cannot activate one.
- For a paired power, an offline suggestion requires the exact building ID,
  effect type and current level. The other field must match the same row.
  A locked row or missing level gives no suggestion. The reported maximum
  never substitutes for the current level.
- The response leaves a missing field null. An optional `gap` names the
  missing `field` and supplies a nullable `reference`. Single chances such
  as a critical hit have no companion field for verification, so only a
  manual entry is available. If both fields of a pair are absent, neither
  receives a suggestion. The original record stays marked incomplete.
- Only the inspection dialog combines sources. Values from the table and
  the player carry separate labels. The original upload remains unchanged.

## Reference check

The [website level tables](https://github.com/Banamangas/foe-website/tree/f0d22309fabeb5367a134412e21f35c677b2a6e2/assets/great-buildings)
are an independent check during development. Match `X_` plus `assetId`, then
compare the column unit and `levels.values[column][level - 1]` at the exported
level. Resolve type aliases (for example `strategy_points` to `forgepoints`)
and match army, mode and multiplier before comparing values. Ignore empty
locked columns. A website row alone cannot confirm which powers are active.

The application makes no requests to the website or private API for these
effects. Its [offline reference](../foeopt/gb_power_levels.py) contains
12 paired powers from nine buildings. Each tuple ends a run of levels with
identical values, including locked rows. To reproduce it, check out
`foe-website` at `f0d22309fabeb5367a134412e21f35c677b2a6e2` alongside
the planner and run the following from the planner root.

```sh
python scripts/build_gb_powers.py ../foe-website/assets/great-buildings > foeopt/gb_power_levels.py
python -m pytest -q tests/test_great_buildings.py
```

The generator checks both column units, level counts and value ranges.
Keep individual player exports and comparisons private.
