# Daily production

After you load a city, step 1 shows what it produces in a day, before and
after your production boosts. The card describes the loaded city. It does
not follow the edits you make in step 2 and never changes the layout search.
The [playstyle scores](efficiency.md#production-in-a-score) in step 2 use the
same collections to estimate the output at stake for each building.

## How it is calculated

- Every ordinary building is collected once per 24 hours. Buildings with a
  choice of durations use their 24-hour production. Random rewards count at
  their average.
- Boosts of the same resource add up, whether they come from ordinary
  buildings, connected chain pieces or Great Buildings. The sum applies once
  to each building's production, rounded to a whole amount per building.
  Averages keep their fraction. A main building and its connected pieces
  count as one collection. For example, 1 Forge Point from each of two
  linked pieces gives 3 in total with a 50% boost, assuming the main
  produces no Forge Points of its own.
- Great Buildings give boosts but their own production is never boosted.
  The Wishing Wells and the Castle System are not boosted either.
- Forge Point packs are listed apart from Forge Points and are not boosted.
- A disconnected chain piece is listed as not fully counted.

| Resource | Boost from ordinary buildings | Boost from Great Buildings |
| --- | --- | --- |
| Forge Points | `FP boost` | none known |
| Goods | `Goods Boost` | `goods_production_boost` |
| Guild goods | `Guild Goods Production %` | none known |
| Special goods | `Special Goods Production %` | `special_goods_production_boost` |
| Coins | `Coin %` | `money_boost` |
| Supplies | `Supplies %` | `supplies_boost` |
| Medals | `Medal Boost` | none known |

The rules match what the FoE Helper browser extension applies. The totals
have not been compared with a real collection in the game yet.

## Goods and ages

A reward follows the age of the building that gives it. The card then groups
goods as seen from your age: earlier ages, your age, or the next age. For
example, "next age" goods from a building two ages behind you are still
goods of an earlier age. In the newest age of the game, "next age" rewards
are goods of that same age. Goods whose age cannot be established stay on
a separate line.

The estimate rounds goods of each reward age separately within the same
collection before adding earlier ages together. This rounding order still
needs an in-game comparison.

## Army bonuses

The [army overview](../foeopt/army.py) estimates attack and defence separately
for each army. **Show separate bonuses** displays each source column before
multipliers. The response retains these values in `army.bonuses`, the individual
Great Building multipliers in `army.multipliers` and the estimates in `army.totals`.

- Base uses the global bonus and global multiplier.
- Guild Battlegrounds and Guild Expedition each start from the original base
  bonus plus their own bonus. Apply the sum of the global and mode-specific
  multipliers once. For example, 10,000% base and 5,000% GBG with multipliers
  of 5% and 10% give 15,000% × 1.15 = 17,250%.
- Quantum Incursions uses only its own bonuses and multipliers.

Round down once, after applying the combined multiplier. In an ally-free
comparison, all 16 displayed values agreed with Forge Hammer after including
the reported temporary tavern bonus for the comparison only. The planner
excludes that temporary bonus. The estimates do not change scores.

### Castle System

The uploaded castle ID describes its appearance. Several levels can share
one appearance, so the overview leaves the castle out until the player
chooses a level. The choice lasts for the current upload. The local
production endpoint accepts an optional `castle_level` from 0 to 20
and returns `army.castle_bonus` separately from the original building sums.

The level table comes from the website’s `castle_system_levels.json`
permanent rewards for attacking and defending armies. Take the latest
applicable reward for each army. Levels 11 and 12 both give 30 percentage
points on all four channels. Add that bonus to the base before applying
multipliers in Base, GBG and GE. It has no effect on QI. This selector
only affects the army overview, leaving production estimates unchanged.

## Icons and names

The planner bundles the in-game PNGs from the website’s
[stat icons](https://github.com/Banamangas/foe-website/tree/f0d22309fabeb5367a134412e21f35c677b2a6e2/public/assets/icons)
and [Great Building bonuses](https://github.com/Banamangas/foe-website/tree/f0d22309fabeb5367a134412e21f35c677b2a6e2/assets/great-buildings/images).
The [icon mapping](../frontend/src/components/StatIcon.tsx) keeps multipliers
separate by army, bonus and mode. Unknown effects retain a text label.
Select **Show names** on the overview or beside a playstyle to keep names
visible across the planner. The preference is saved on this device.

## Building details

On the step 2 map, hover over a building to see its age, its daily
production before and after boosts, and the boosts it gives. Choose
**See details** above the map to open the full list with a click or tap
without storing the building. With the keyboard, use the arrow keys and Enter.

## Expansions

Step 1 can also show the expansion plots of the city. FoE Helper exports list
the unlocked areas and the plots that can never be built on. Everything else
inside that boundary has not been unlocked yet. If the boundary is missing or
contradicts the unlocked areas, the card says that it is unknown. The export
does not contain the number of expansions a player could unlock now. The
layout search never reads this data. The code is in
[expansions.py](../foeopt/expansions.py).

## Not included

Happiness, allies, active potions, the Town Hall, the double collections of
the Blue Galaxy and other chance-based powers. "Guild goods across three
ages" from a Great Building is listed as not fully counted, because the
export does not say whether its value is already a total.

## Data

The publisher writes the four boosts that are not scoring metrics to an
optional `boosts` field of the statistics file: full building ID, then era,
then the values in the order of `foeopt.efficiency.BOOSTS`. Chain pieces
carry their conditional boosts in `chains[*].boosts`. The `metrics` list is
unchanged, so installed apps keep reading the file. The first run after this
change rebuilds the file even if the source data is the same. Publication stops
if the table is empty or loses more than 10% of its building and era rows.
An empty table on disk is treated as missing. The desktop build refuses
statistics without boosts. With older statistics the app shows the base
amounts and says that the boosts are missing. It never shows them as zero.

`GET /api/cities/<id>/production` returns the overview for a loaded city.
The calculation is in [production.py](../foeopt/production.py).
