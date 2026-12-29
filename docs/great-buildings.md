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

- Keep `category`, `type`, `target` and `multiplier` together. For example, an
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

## Reference check

The [website level tables](https://github.com/Banamangas/foe-website/tree/f0d22309fabeb5367a134412e21f35c677b2a6e2/assets/great-buildings)
are an independent check during development. Match `X_` plus `assetId`, then
compare the column unit and `levels.values[column][level - 1]` at the exported
level. Resolve type aliases (for example `strategy_points` to `forgepoints`)
and match army, mode and multiplier before comparing values. Ignore empty
locked columns. A website row alone cannot confirm which powers are active.

The application makes no requests to the website or private API for these
effects. It ships no additional level table. To check changes locally run
`python -m pytest -q tests/test_great_buildings.py`. Use only synthetic examples
in the repository. Keep individual player exports and comparisons private.
