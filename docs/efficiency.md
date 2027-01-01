# Building efficiency

On step 2, **Buildings**, select **Colours → Playstyle** above the map.
Choose a preset, comparison group and ranking metric. Hover over a building
to see its score and percentile. Click to mark it for removal and click
again to keep it. Hatching marks removals. A removed chain piece stays in
place, and a message below the map says that the rest of its chain will be
reconnected during the optimization.

Choose **Analyze city** for the larger view and weight editor. The map and
dialog share the same controls. The comparison group is always the original
upload, so marking removals never changes how other buildings rank. Removing
a chain piece updates the score and colour of that chain on the step 2 map.
**Analyze city** keeps showing the original city. The same controls
are available on the current city in advanced mode.

In the full analysis, start with the lowest entries on the right, or select a building on the map.
**Locate** zooms to that copy. Drag the zoomed map to pan. Expand the score
breakdown to see how much each stat contributed.

Red means low rank for the selected playstyle, yellow is near the middle and
green is high. A low rank is a reason to take a closer look. A building may
still be important to a set or another part of your layout. Set bonuses, military multipliers, inventory and kits
remain outside these scores. The layout search is unchanged.

The coverage count excludes protected buildings. **Show unscored** filters
the list to buildings that could not be evaluated. Select a row to see why.
An actual score of zero still counts as scored.

## What a playstyle rewards

Under the playstyle controls, icons show each stat as High, Medium, Low or
Ignored. The app takes the weight of a stat times the best value one eligible
building reaches, and compares it with the strongest stat of the preset.
Half or more is High, 15% or more is Medium. Normalised presets scale every
stat to the same maximum, so their weights compare directly. "No data" marks
a stat that has a weight but that no compared building provides. Related
stats share an icon, placed at the strongest one. Select it for the exact
weights. Focusing an icon with the keyboard also shows the weights.

## Production in a score

The planner uses the [daily production rules](production.md) for both maps.
For longer cycles it averages each rounded collection over its duration,
including when calculating a booster's contribution to other buildings.
For [chance rewards](production.md#boosted-payouts), both placed buildings and
catalogue copies use each possible payout. Removing a boost changes the
rounded payout on each hit, weighted by its probability. A producer that
also grants a boost receives its own boosted output only once.
Population and passive bonuses retain their full value.
A building gets credit for its own boosted collection and the extra daily
output it gives other buildings. The breakdown separates those amounts.
Each extra unit earns the same points as a unit produced directly. Goods
use the reward age relative to the player. When the age cannot be resolved,
the planner keeps the original goods stat and flags the estimate.

For example, a producer makes 100 Forge Points, a separate booster adds 20%,
and a Great Building makes 40. The daily total is 160. The producer receives
credit for 120 and the booster for 20. Removing both costs 120, since the 20
is already included in the 120. **Never add removal scores to estimate a
batch.** The Great Building keeps its 40 in every case.

- The original city is the starting point for every score. Catalogue entries
  show what one extra copy would add to that city, including its own boost.
  Only the comparison group changes when you switch between the two views.
- A boost icon uses the strongest extra output from a placed source or an
  eligible catalogue copy, scaled with the same resource weight and divisor
  as the ranking. Goods use the strongest age bucket. A weighted boost with
  no measurable extra output appears under **No data**. Older statistics
  without Forge Point and goods boosts show a warning and use base amounts.
- Coins, supplies and medals also have percentage weights. These apply only
  if the corresponding production weight is zero. The editor keeps saved
  weights and the summary shows which ones are active.
- A connected chain gets credit for one collection per reward age. Members
  share its rounded production in proportion to their base amounts. If
  several members give the same boost, they share the extra output on
  other buildings in proportion to their rates. A shortened chain preview
  uses those original shares. It does not simulate a new city-wide rate.

## Connected chains

Both maps use the connections in the original city. Each connected chain
receives one colour and one city ranking. The total includes the main
building, each piece’s standalone stats and its conditional bonuses once.
The denominator adds the effective area of every member, including each
member’s own road share. **Eligible catalog** compares this group with
individual buildings, including unextended main buildings. Loose links
have no independent entry in the reference group.

Select a building in **Analyze city** or hover on the playstyle map to
highlight its chain. A gold diamond marks the main building. A white border
marks the selected member. Other chains of the same family stay dimmed.

Select a piece to compare the total, effective area and score per tile with
and without that piece. The efficiency change is a percentage for positive
starting scores and an absolute change otherwise. The estimate assumes the
other pieces stay connected. Removing the main building can put pieces
into storage or move them to another main. On the step 2 map, the preview
starts from the chain without the pieces you already removed. Hovering over
a removed piece shows the effect of putting it back.

A broken link on grey marks a disconnected piece. A connected group stays
unrated if its main building is ambiguous, required data is absent or the
statistics predate chain support. Each piece adds the bonus from its own
effective era. A main building can therefore receive goods from several
eras at once.

The publisher reads optional chain metadata from the existing analysis
pages. The first manifest advertising `chain_bonus_version: 1` triggers
a rebuild even if the data timestamp is unchanged. Earlier clients can
still read the same standalone rows and ignore the optional chains field.
Only the 48 supported statistics contribute. Fragments with no supported
weight are excluded.

## Daily production choices

The publisher uses the 86,400-second option when the game offers several
production durations. A newly ambiguous variant stays out of the scores.
Losing an already resolved building and era stops publication, so the last
verified snapshot remains available. Fixed cycles and simultaneous rewards
keep their existing meaning.

The release manifest records a bit mask per public building ID in
`choice_coverage`. Bit zero represents Bronze Age and the remaining bits
follow the append-only order of `foeopt.efficiency.ERAS`. The app downloads
the same compact statistics rows as before. [The migration baseline](../scripts/choice_baseline.json)
covers only the exact statistics file from [Building list #34](https://github.com/Banamangas/foe-city-planner/actions/runs/51389210161).
It was generated from that verified replay and can be retired once the
new coverage map is published. Other older manifests supply a count only.

## Reading the numbers

- **Total score** adds weighted stat contributions. **Score per tile** divides
  that total by the footprint plus half the shorter side for a building that
  needs a road. A 3 × 5 building with road access uses 16.5 theoretical tiles.
  A road-free one uses 15. Actual roads, temporary disconnections and lane
  count do not change this convention.
- **My city** ranks individual buildings and complete chains in the
  export. **Eligible catalog** counts each placeable full ID once at its latest
  available era up to and including the player's era. This is a comparison
  with potential buildings, regardless of inventory or current event availability.
  Without a known player era, only the city comparison is available.
- The complete ID includes the upgrade suffix. A placed building always uses
  its own era, except when it upgrades automatically, such as the Fountain of
  Youth or the Garden of Eternal Dreams. Those use the player's era, whatever
  era the export gives. The building list marks them with the game's own flag
  (`flags & 4`, an era's flags overriding `AllAge`), as the API does. The ID
  alone does not decide.
  Changing the comparison updates percentiles and colours while
  keeping the same score. Equal scores share their average rank. A completely
  tied city sits at the 50th percentile.
- Grey buildings have no score and never enter the city ranking. This includes
  the Town Hall, Great Buildings, unknown eras and missing or mismatched stats.
  A known building with zero points still counts. Limited-duration buildings
  are flagged and use their listed stats.

## Playstyles

The five starting weight sets come from
[FoE Buildings Database](https://github.com/Banamangas/FoE-Buildings-Database/blob/main/foe_buildings/config/scoring.py).
**Player ranking points** uses raw values times their weights. The two
balanced presets, Forge Points and Guild Battlegrounds scale each stat by
100 divided by the largest absolute value for that stat in the eligible
catalog before applying its weight. A stat with no nonzero catalog values uses
the city maximum instead. This is the planner's scoring convention. Other
tools may use different reference groups and bonus calculations.

**Edit weights** changes the selected preset on this device. Set a weight to
zero to ignore it. **Reset preset** followed by **Apply** restores that preset.
The browser recalculates scores locally from one snapshot shared by both views during the editing step.

## Distribution and offline use

The first successful **Building list** workflow on main publishes the numeric
snapshot to the public `catalog` release. It runs daily or by manual dispatch.
The existing `FOE_API_KEY` secret is used only by the publisher. A source
manifest check skips the bulk read when the data has not changed. The builder
reads sequential pages of up to 1,000 records, checks completeness and writes
the compressed asset before its manifest.

The published file contains full building IDs, eras, dimensions, road and
duration flags and nonzero values for the 48 supported metrics. Anyone with
the release can read those values. The workflow excludes raw API responses,
names, credentials and city data. Review this distribution scope before merging.

The release workflow verifies the latest catalog and statistics before
packaging. After merging the chain publisher, run **Building list** on
`main` before pushing the version tag. The desktop build requires chain
version 1, the declared number of pieces and statistics for every supported
era of each `W_` chain member in the game catalogue. Check the family,
piece and era counts in the Actions summary. If either download fails
validation, the build stops.

An old cache without chain data falls back to the bundled chain statistics.
A compatible cache still takes priority. The app checks GitHub for updates
in the background and keeps the last usable copy if a download fails.
Statistics for an era newer than the app are skipped and the rest still updates.
A file without any era the app knows is refused.
A source installation or local build without a bundled copy needs one
successful download. If statistics are missing, reopen the app online and
select **Retry** after the download. The rest of the planner works without
the file. `FOEOPT_NO_UPDATE=1` disables the background catalog and stats checks.

### Publication checks

Actions reports nonzero counts, ranges and medians for the supported
metrics, plus row counts per era. Changes above 25% are flagged for review.
The publisher refuses missing established metrics, losses above 50% of a
metric’s nonzero rows, or losses above 10% of any previously published era.
It also requires Forge Points and Red Attack. A forced rebuild still checks
quality. Before publishing statistics, the workflow checks chain support,
family membership and every supported era against the newly generated
building list or the previous list when geometry is unchanged. An incomplete
snapshot leaves the published statistics untouched. The first run compares against the verified previous snapshot.
Subsequent runs use summary counts in its manifest. Unmapped numeric keys
appear only in the workflow log.

## Reproducing the benchmark

From the repository root with the development dependencies installed on Linux
or macOS, run the following commands.

```sh
(cd frontend && npm ci && npm test && npm run build)
python -m pytest -q tests/test_efficiency.py
python -m scripts.bench_efficiency
```

The benchmark uses generated data with eight nonzero metrics per building and
era. It measures gzip size, median decode and validation time over five runs,
median projection and JSON encoding time over 15 runs, and 200 preset switches
including the map colour lookup table in Node after 50 warm-ups. Switch times exclude page rendering and network I/O.
No private API or city files are required.
