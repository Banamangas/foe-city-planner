# Daily production

Step 1 opens **Daily production**, **Army bonuses** and **Population**
when their data is available. The production table shows daily totals
before and after boosts. The card describes the loaded city. It does
not follow the edits you make in step 2 and never changes the layout search.
The [playstyle scores](efficiency.md#production-in-a-score) in step 2 use the
same collections to estimate the output at stake for each building.

## Daily base breakdown

Open **Daily base breakdown** below the Step 1 table to see how the
**Buildings** column adds up before boosts. The estimate assumes full
motivation. The export does not have to report current motivation for
this estimate.

- **No motivation needed** shows fixed amounts and the daily average
  of chance rewards that a building can produce without motivation.
- **Requires motivation** shows the extra amounts from motivated buildings.
  A 25% chance of 20 Forge Points that requires motivation contributes 5 to
  the random average in this group alone.
- **Linked pieces** appears when connected pieces contribute to a collection.
  Their rewards follow the main building's collection period.
- **Unclassified** covers amounts where the catalogue is older or the
  source amounts disagree with the statistics. They stay in the estimate.

Receiving a random type of good in a fixed quantity counts as fixed.
For example, 10 goods of a randomly chosen type still give 10 goods.
A fixed reward from a multi-day cycle is shown as a daily average.
The Great Buildings column and the boosts in the main table remain separate.
Conditional powers such as Blue Galaxy's double collection remain excluded.

The Building list refresh stores numeric reward data in `rewards_v1`.
The planner checks each metric for the original building and era before
combining goods by age. No extra API request is needed to open this view.

## How it is calculated

- Assume one visit per day. Use the 24-hour option when there is a choice.
  A 12-hour Hedge Maze counts once per day. For a longer fixed cycle,
  calculate the collection with boosts first, then divide by the cycle in
  days. For example, 50 medals every seven days average 7.14 a day. That is
  a long-run estimate. The player still collects all 50 together.
- Random rewards count at their average. The estimate does not predict
  the time until a building is ready. Expand the collection times in step 1
  to see which buildings have a different cycle. Missing or conflicting
  times are listed separately and assume one collection a day.
- Boosts of the same resource add up, whether they come from ordinary
  buildings, connected chain pieces or Great Buildings. The sum applies once
  to each possible collection, rounded to the nearest whole unit with
  halves rounded up. A main building and its connected pieces count as
  one collection. The planner divides the rounded amount among members
  in proportion to their base output for that reward age. For example,
  1 Forge Point from each of two linked pieces gives 3 in total with a
  50% boost, assuming the main produces no Forge Points of its own.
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

## Boosted payouts

Three collections were checked in game at 117% extra Forge Points
and 80% extra goods. The amounts below are also [regression cases](../tests/test_boost_audit.py).

| Building | Base FP | Collected FP | Base goods | Collected goods |
| --- | ---: | ---: | ---: | ---: |
| Provisions blindées, level 2 | 15 | 33 | 27 | 49 |
| Didukh divin | 6 | 13 | 12 | 22 |
| Bar à ramen, level 2 | 150 | 326 | — | — |

The Bar à ramen payout confirms that a half point rounds up. Its
150 FP × 2.17 gives 325.5 FP, collected as 326 FP.

The player also confirmed that random rewards receive the same boost
as fixed rewards when they drop. For example, a 25% chance of 600 FP
at 117% extra gives 1,302 FP on a hit and zero otherwise. The daily
average stays at 325.5 FP for one collection per day.

A guaranteed amount of the same resource and age is included in every
outcome before rounding. Dividing by the collection period comes last.

The production response includes `eligible_base`, the daily ordinary
output that can receive the resource's boost. It excludes packs, exempt
producers and all Great Building output. Boosts can round away even on
eligible production. The source list still shows which rates applied.

The Building list stores each outcome in `rolls_v1` with its probability
and unboosted quantities. The app checks the weighted rewards against
`rewards_v1` and the selected statistics row. An omitted alternative
contributes no amount for that resource and keeps its probability.
Missing or conflicting data and multiple independent random slots use
the previous estimate from the snapshot. It scales fractional averages
directly and rounds whole amounts once. The existing preset keys and
statistics format stay unchanged.

## Goods and ages

A reward follows the age of the building that gives it. The card then groups
goods as seen from your age: earlier ages, your age, or the next age. For
example, "next age" goods from a building two ages behind you are still
goods of an earlier age. In the newest age of the game, "next age" rewards
are goods of that same age. Goods whose age cannot be established stay on
a separate line.

Open **Goods by age** under **Daily production** for the exact reward ages behind the
three groups. Each line shows the ordinary base, Great Building contribution
and daily total including boosts. Great Buildings that explicitly produce
previous-age goods contribute to the preceding age. An unavailable age stays
unknown. Guild and special goods have separate lines in the main table.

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
In **Analyze city**, select a tile or a ranked building and choose **See
details**. Escape returns to the same selection.

### Combat icons

The tooltip and **See details** on either map show the bonuses granted
by that building. A blue sword and shield with a green Guild Battlegrounds
banner and **50%** gives the defending army 50% attack and 50% defense
in that mode. Two independent 50% bonuses still get two icons. A bonus
for both armies and an additional bonus for defenders each appear once.

The scheduled **Building list** refresh saves the original groups in
`combat_v1`. The planner checks their contributions against the building's
individual stats for its era and active chain links. An older catalogue
or a mismatch leaves the individual icons in place. The inspection data
doesn't change the stats used for Step 1, scoring or comparisons.

### Production boosts

Expand a resource under **Boosts received** to see how much each source
contributes. For example, a building producing 150 Forge Points with an
88% boost gives 282. If five Eco Utopias account for 65 percentage points,
their line shows **5x Eco Utopia** and **65%**. The other sources account for
the remaining 23 points. A small boost can still appear when rounding leaves
the displayed amount unchanged. Goods from different ages share one list.

**Boosts provided** shows the building's own production bonuses. A source
can also receive a boost on eligible output. Linked pieces follow the main
building's collection schedule. Values describe the loaded city, including
any bonus corrections for this upload. They do not predict the edited layout.

## Ally rooms

Open **Known Ally rooms** in step 1 to see how many rooms the planner
can identify, grouped by role and rarity. A building with two rooms
contributes two slots. Copies of the same building have different instance
numbers. Match the number beside the name to the one in **See details**
on the step 2 map.

Every room starts with **Occupancy unknown**. Select **Occupied** or
**Empty** in the list or on the map to record what you see in the game.
The two views share the same notes. Loading a city again clears them,
even when reopening a cached city. They stay out of saved plans and
Forge Hammer exports.

The room describes who can move in. It cannot tell us which Ally is there
or what level they have. Great Building bonuses to Ally levels cannot
identify an occupant either. The planner excludes Ally production rewards
and army bonuses from estimates and scores. Marking a room occupied does
not protect a building from storage or move an Ally when you edit the layout.

### Catalogue coverage

The Building list job keeps the ordered rooms from each
`components.<age>.ally.rooms` array under `ally_rooms_v1` for the
full building ID. An omitted rarity means any rarity. An unreadable
restriction stays unknown. The planner checks the placed instance, size
and effective age against the offline catalogue. A conflicting age override
and a repeated instance ID both leave capacity unverified.

An older catalogue still loads. Without known rooms the section stays
hidden. The next Building list run rebuilds a catalogue missing the room
count, even with an unchanged source version. Packaging verifies the count
against the catalogue before shipping offline data.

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

The Building list job stores cycle lengths in seconds in `cycles_v1`.
The manifest counts resolved times, reward components and possible payouts.
The first refresh after upgrading rebuilds the list if `rolls_v1` is missing.
The desktop build checks the counts against the published catalogue.
Older catalogues still load with the data they provide.
The planner reads the local catalogue without additional API requests.

`GET /api/cities/<id>/production` includes `goods_by_era`, `cycles_unknown`
and `cycle_seconds` on buildings with a known non-daily schedule.
The optional `buildings[id].receives` lists the nonzero boost kinds applied
to this building's collection. Each kind refers to the citywide `sources`
list and the corresponding resource percentage. A collection excluded from
production boosts carries `boost_exempt: true`. Missing boost coverage
still gives a null total.
The calculation is in [production.py](../foeopt/production.py).
