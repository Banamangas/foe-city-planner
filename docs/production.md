# Daily production

After you load a city, step 1 shows what it produces in a day, before and
after your production boosts. The card describes the loaded city. It does
not follow the edits you make in step 2 and never changes the layout search.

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
