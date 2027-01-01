# Changelog

What changed in each release of the FoE City Planner app. The release
workflow copies the section for the new version tag into the release
text, and refuses to make a release without one: add a section
`## vX.Y.Z` here before you push the tag.

## v1.2.0

- **More accurate daily production and building scores.** When the
  Building list includes the possible rewards, the planner rounds each
  boosted payout before averaging. Connected pieces now show their share
  of the same rounded chain total in both steps.

- **See what depends on motivation.** Open Daily base breakdown in Step 1
  to see fixed rewards and average random rewards with and without a
  motivation requirement. Connected chain pieces have their own column.
  The daily estimate still assumes full motivation.

- **Read combat bonuses as they appear in game.** On the Buildings map
  and in Analyze city, tooltips and See details show a combined attack
  and defense bonus once, with its army and mode. Separate bonuses keep
  their own icons, even when their percentages match. City totals and
  scores still use each stat individually.

- **Trace a building’s production boosts.** On the Buildings map or in
  Analyze city, choose See details and expand a resource to see which
  buildings boost it. Check the bonuses it gives and the collection
  schedule it shares with its chain.
- **Navigate long steps without scrolling.** Back and Next also appear
  beside the step title when the bottom buttons are out of view on entry.
  Each step opens at the top.
- **Compare city summaries.** Step 1 opens Daily production, Army bonuses
  and Population in two columns on desktop. Other sections start closed.
  Switch to one column anytime. Narrow screens stack the summaries.
  Repeated buildings show the quantity first, as in **3x Eco Utopia**.
- **See more of your map.** Step 2 puts Changes below the map. The maps
  in steps 2 and 4 start with the Forge Hammer colours. The previous
  colour modes and road changes remain available.
- **Follow the search.** Step 3 counts distinct road layouts tested and
  keeps the best road count separate. Step 4 counts distinct arrangements
  tried during repacking. Expand the attempts to follow individual previews.

- **Check Ally rooms.** Step 1 lists host buildings, room types and rarity
  restrictions. Mark a room empty or occupied there or in the step 2 map
  details. Notes last until you reload. Ally bonuses stay out of totals
  and scores.

- **See goods by age.** Expand the daily production table in step 1 to
  check each age, including goods from chain pieces and Great Buildings.
- **See daily averages for slower buildings.** A weekly reward now counts
  for one seventh of its value per day in production and playstyle scores.
  Check the list of different or unknown collection times in step 1.

- **Check road access.** In step 4, open **Show details** to see the
  largest free rectangle outlined in turquoise. Each card tells you if a
  road already reaches it, how many ordinary road squares you would need
  to add, or whether the way is blocked. The outline also follows live
  repacking attempts. Your roads stay where they are.
- **Repack any layout.** Select a layout in step 4 and press **Repack**. It
  moves buildings to make one big free area and keeps the roads as they are.
  It takes one minute unless you choose another time. Watch the attempts live
  on the map, pick the one to follow, or stop early and keep the best.
  When an attempt gets stuck, it aims at another, bigger area instead of
  trying the same layouts again.
- **Fewer thin gaps.** In step 4, **Show details** counts free squares with
  no free neighbour above or below. Small buildings can still fit there.
- **Keep your best layout.** Repacking keeps the layout with the fewest
  roads even when the list is full. Each live map shows the arrangement
  that earned the figures next to it.
- **A bigger map in step 4.** Layout cards show only the picture and the road
  count until you press **Show details**. Fold the before and after table to
  the side to give the map its room. The app remembers both choices.
- **More layouts are packed.** Searches of 5 minutes or more now also pack
  layouts with up to 3 more roads, if your computer has threads to spare. You
  only see one when its free space beats every layout with fewer roads.
- **Check your available population.** Step 1 shows how many people your
  buildings provide and need, including your Great Buildings. In step 2
  and advanced mode, see how each edit changes the balance and how many
  people you would be short. If a value is missing, you can see which
  buildings still need checking. This is an estimate. Check your available
  population in the game before storing buildings.
- **Fill in missing population values.** If the planner lacks data for
  your city, enter the available population shown in the game before
  edits, or fill in what individual buildings provide or need. You can
  clear your values without losing your edits.
- **Set population for custom buildings.** In advanced mode, enter how
  many people each copy provides or needs when adding a building by size.
  You can change that value in the planned list. Forge Hammer leaves out
  these placeholders, so the planner checks the exported balance separately.
- **Avoid running short of people.** You can save and undo changes even
  when you need more people. The planner stops optimization and export
  if it finds a shortage. Exactly zero is fine. For independent changes,
  you can see which buildings to store or place first to avoid a shortage
  along the way. Check that you have room for each move.
- **See what your city makes in a day.** Step 1 now shows your daily Forge
  Points, goods, guild goods, coins, supplies and medals, with your
  production boosts and Great Buildings added in. Goods are split into your
  age, the next age and earlier ages. Linked pieces add to their main
  building and keep their own age for goods. Open the list to see which buildings
  give you each boost. This is an estimate for one visit a day. It
  leaves out happiness, allies and Blue Galaxy, and tells you which buildings
  it could not fully count.
- **See your army bonuses.** Step 1 adds up attack and defense for your
  attacking and defending armies, with separate columns for Guild
  Battlegrounds, Guild Expedition and Quantum Incursions. The estimates for
  Battlegrounds and Expedition include your base bonuses and the applicable
  Great Building multipliers. Select your **Castle System level** to add
  its army bonuses. The planner rounds down the final totals and leaves
  out temporary tavern boosts. Choose **Show separate bonuses** to see how
  much each mode adds before multipliers.
- **Recognize your bonuses at a glance.** The planner uses in-game icons
  even offline, including the icons for Great Building multipliers. Choose
  **Show names** to keep the labels visible. The planner remembers your
  choice. French labels now match the website more closely.
- **See your expansions.** A small map in step 1 shows which expansions you
  have and how many are left.
- **Know what each playstyle rewards.** Icons under the playstyle menu show
  what counts most, what counts a little and what is ignored. Select one to
  see its exact weights.
- **See what a production boost is worth.** Playstyle scores now include
  what a building makes with your boosts and the extra production it gives
  other buildings. Open the score breakdown to see the two amounts. The
  scores use your original city, so adding them together can overstate
  what you would lose by storing several buildings.
- **Look at a building without storing it.** Hover over a building on the
  step 2 map to see its age, its daily production with your boosts and the
  boosts it gives. Choose "See details" above the map to get the full list
  with a click or tap. Use the arrow keys and Enter to inspect buildings.
  After closing the details, you can continue from the same building.
  In the latest age, the details include both current and next-age goods.
- **Inspect your Great Buildings.** Open the list in step 1 or select a
  Great Building on the step 2 map to see its current level, production
  and bonuses from your export. The planner shows conditional effects and
  military multipliers separately and flags incomplete data. Great
  Buildings can boost other buildings’ production. Their own production
  stays unchanged and they never receive a removal score.
- **Fill missing Great Building bonuses.** When the file identifies a
  bonus but leaves its value blank, enter it in the list or on the map.
  Production and army estimates update, along with scores affected by
  production boosts. Clear an entry or reload to undo it. Your export
  keeps its original values.
- **Check conditional powers.** See which collections, battles or other
  actions can trigger a Great Building bonus. If one value is missing,
  the planner can suggest it from an offline level table when the other
  value matches. You can enter a value from the game for this upload.
  The list and map show its source. These powers stay out of city totals
  and scores.
- **Add up to 999 copies at once.** Type how many copies you want before you
  pick a building. In the list of changes you can then add more, take some
  off or set a new total.
- **Store many copies in one go.** "Store several copies" lists your
  buildings by era. Say how many should go to storage and the planner greys
  them out on the map, or tick the exact ones yourself. You can put them back
  the same way. In advanced mode, “remove all” also sticks to one era and
  one chain. Pieces stored with their main building are marked in the list.
- **Undo one step.** "Undo last change" takes back only your latest edit, on
  the map or in the lists.
- **Great Buildings stay in your city.** If an older draft puts one in
  storage, select it again in step 2 to keep it. You can still use earlier
  results that kept it in town. If a saved plan put it in storage, the
  planner removes that plan and explains how to start a new search.
- **Keyboard navigation.** Closing Great Building details or the city
  analysis returns you to the button you used to open it.
- **Your free squares, in one place.** For searches of 5 minutes or more,
  the planner uses up to 15 seconds of the time left to group empty squares
  without changing your roads. You keep the layouts it already found even
  if it cannot group the squares.
- **More time for it if you want.** Turn on "More time to group free space"
  before you start, then pick 30 seconds, 1 minute, 2 minutes or your own time.
  It is added after the search. It helps most in cities with a lot of free
  squares, and it also works with shorter searches.
- **Pick by free area.** Each layout shows its biggest free area, and you can
  sort by it. Layouts made by this new step are marked "Free space grouped".
- **Clearer run options.** "Use the whole computer" is now a switch next to the
  new one, and the total time shows above the Start button.

## v1.1.4

- **Start from your planned layout.** A Forge Hammer file holds your city as
  it is in the game and a planned layout. When the two differ, for example in
  a file you saved with this app, step 1 now asks which one to start from.
  Before, the planner always opened the city in the game without telling you.
- **Continue where you left off.** Reopening a saved city keeps your edits
  and no longer asks you to load the same file again.

## v1.1.3

- **Saved plans keep their own changes.** Editing or undoing a draft leaves
  earlier results intact. Advanced mode counts linked pieces consistently
  and skips duplicate work when saving a verified preview.
- **Safer daily production scores.** A missing previously verified choice
  stops publication. New ambiguous variants stay unrated, and the app
  ignores statistics with an unsupported production format.
- **Small screens.** The step bar now fits narrow screens and shows the
  current step name alongside the numbered steps.

- **Removing a chain piece is clearer.** In step 2, the piece you remove now
  stays where it is, greyed out like any other building. Click it again to
  bring it back. The other pieces no longer slide around, and the orange
  outlines are gone.
- A message below the map tells you that the remaining pieces will be
  reconnected when you optimize.
- **The score follows your clicks.** The chain's score, percentile and colour
  update as soon as you remove or restore a piece, right under your mouse.
  Hover over a removed piece to see what bringing it back would change.
- **Check changes before starting.** Both editors clear stale previews when
  you change or reload a city. Retry a failed check or undo the changes.
  The app checks the plan once more before it starts a run.
- **See what your changes do to your space.** Both editors now show the
  squares you free, the squares you use, and what is left before roads. Linked
  pieces that leave with their main building are counted too.
- **Fairer scores for buildings with a choice of productions.** When you pick
  one of several productions, only the 24-hour one now counts. Before, all of
  them were added together, so 33 buildings scored too high.
- **A clearer limit in step 2.** The building picker tells you when a
  planned entry has reached 50 copies. Bulk quantity controls are planned for v1.2.

## v1.1.2

- **Safer building list updates.** The publisher checks available API quota
  before bulk downloads and stops before uploading either dataset if the API
  throttles the refresh after a short retry or asks for a longer wait.

- **Compare complete chains.** Connected pieces share one score and colour
  with their main building. Select a member in Analyze city or hover on
  the playstyle map to highlight the chain. A diamond marks the main building.
- **Preview a removal.** Compare total score, effective area and score per
  tile before and after removing one piece, assuming the rest stay connected.
  Each piece contributes the bonuses from its own era.
- Offline upgrades use the bundled chain data when older cached stats lack it.
  Chain coverage is checked before publishing statistics and again before
  packaging the desktop app.
- Disconnected pieces are grey with a broken link. Incomplete chains and
  chains with ambiguous main buildings remain unscored.

## v1.1.1

- Desktop releases include the latest verified building list and playstyle
  statistics so automatic upgrades work on the first offline launch.
- Analyze city separates protected buildings from missing data. Select
  **Show unscored** to inspect the buildings that need attention.
- The daily publisher checks for missing eras and lost stats before release.
  Pull requests run scoring, offline data and frontend checks.

## v1.1.0

- **Find buildings that suit your playstyle.** In step 2, choose **Analyze
  city** to open a large map and a list ranked from lowest score to highest.
  Pick one of five presets or adjust 48 weights. Select a building to see
  which stats contributed to its score. Your weights stay on your device.
- **Compare buildings fairly across eras.** Choose your own city or the
  buildings available through your era. Each copy uses its own era and
  upgrade stage. Buildings that upgrade by themselves, such as the Fountain
  of Youth or the Garden of Eternal Dreams, count with the age you are in.
  Rank by total score or score per tile. A building that needs a road adds
  half its shorter side to the area used for scoring.
- **Choose removals on the map.** Under **Colours**, select **Playstyle**.
  Red means low, yellow means middle rank and green means high. Grey buildings
  are unrated. Hover for the score and percentile, then click to mark a
  building for removal. Click again to keep it. The map and full analysis
  share your settings and keep the original city as the comparison baseline.
- **Select the right chain piece.** After a chain shifts, clicks and
  tooltips follow the visible piece. Use **Restore** below the map to
  bring back a removed piece whose space has been filled.
- **Analyze offline** once the building statistics are on your device.
  The planner checks for updates in the background and keeps the last
  usable copy. The statistics keep updating when the game adds a new age.
  The new controls are available in English and French.

## v1.0.4

- **Identical buildings side by side:** layouts now put copies of the
  same building next to each other (same building, not just same size),
  so your city looks tidy and is easier to rebuild. Only which building
  stands in which spot changes: the roads and the road count are exactly
  the same, every building keeps its road, and a building the app left
  where you have it stays there. When the app fills the space left around
  the roads, it also puts identical buildings next to each other wherever
  that costs no room.
- **Better results when you start from your own city:** with "Start from
  my city" on, the search for new road networks used to get less time to
  improve the first good network it found, so on big cities it often
  ended on your own layout. It now gets the same time as a run from
  scratch until it has found a network of its own. On a big city (FR24,
  220 roads) it found a 214-road layout in one of four test runs, where
  before it always stayed at 220. The other cities we tested ended the
  same as before, within the usual difference between two runs.
- **Big, full cities get a layout without "Start from my city":** for
  big cities packed with 2x3 and 3x3 road buildings, the app now also tries
  roads made of straight lanes across the whole city, two rows of buildings
  apart, the way many players build them. It does this first in such cities,
  and in any city where the usual search finds nothing. In a test city of
  154 road buildings this gave 203 roads instead of 213 in a 5-minute run,
  and a 99%-full city of 269 road buildings, which used to get no layout at
  all, now gets one with 355 to 360 roads in 5 minutes, even on a 4-core
  computer. Other cities only see a change when the usual search finds no
  layout.

- **Faster search:** the app now checks each road network about a third
  faster (on six player cities, 26 s instead of 41 s for the same work,
  with the same networks found), so a run gets through more networks in
  the same time. It also never places two double-road squares on top of
  each other.
- **New option "Trim road ends"** (advanced settings, off by default): it
  removes dead-end roads and moves the buildings that would lose their road,
  on your starting city and on the best layout found. In our 5-minute test
  runs it did not lower the final road count, which is why it stays off.
- **Safer results:** every layout is now checked against your own city
  (building types, which buildings need a road, the Town Hall), and a road
  that is not joined to the Town Hall can no longer count as serving a
  building. We never saw these cases in test runs; the checks make sure a
  layout like that can never be shown as game-legal.
- **Stop reacts sooner** while the app is drawing road networks, and
  finished runs no longer keep their data in memory.
- **Faster building search** when you add buildings to your city, and the
  list now picks up building updates without restarting the app.
- **Run summary matches the map:** the road count in the final summary is
  always the one of the last layout you were shown.

## v1.0.3.2

- **Bug report info in Settings:** Settings now has a "For bug reports"
  section with your app version, your system (Windows, Mac or Linux
  version, processor threads, memory), the building list date and the
  last lines of the app's log. Press "Copy" and paste it into your bug
  report, so we can find the problem faster. It holds no city and no
  name, and nothing is sent: you choose where to paste it.
- **The app shows its version:** the version you have now shows next to
  the app's name at the top of the window (for example "v1.0.3.2"), and in
  the bug report info.

## v1.0.3.1

- **Saving your layout works again in the app:** in the Windows and Mac
  app, "Save file for Forge Hammer" did nothing, so you couldn't get your
  new layout out. It now opens the usual "Save as" window, so you choose
  where the file goes. "File saved." only shows once the file really is
  saved, and closing the window without saving shows nothing. The browser
  version is unchanged.

## v1.0.3

- **Big cities full of 3x3 buildings now get layouts:** the app also tries
  road networks with parallel roads exactly two building rows apart, and
  checks much faster whether your buildings fit around a network. On a big
  city like FR24, it now finds a layout from scratch in seconds (about 7
  roads fewer than the best saved so far), where it used to find none.
  Smaller cities are unchanged. You can turn both off in Advanced ("Also
  try roads spaced for your buildings", "Quick fit check").
- **Building sizes shown like in the game:** sizes now read length by
  width, the way Forge of Empires shows them (a building the app used to
  list as 2x3 now shows as 3x2). Only the labels changed; layouts and the
  map are the same.

## v1.0.2

- **Smarter search order:** before testing road networks, the app now
  tries first the ones that leave the most room for your hardest-to-place
  buildings. When your uploaded city can't be used as a starting point,
  this finds a good layout much sooner, often with a few roads fewer. You
  can turn it off in Advanced ("Try the roomiest road networks first").

## v1.0.1

- **See what the search is trying:** while it runs, a chart shows the best
  road count so far, the road counts it is testing and the time since the
  last gain. After the run, a plain-words summary explains each step and
  why the run ended.
- **Layout cards:** each result has a thumbnail, the roads saved and the
  number of buildings moved. You can sort them.
- **Richer map:** building types, road changes and moved buildings are
  highlighted, with a legend and a city overview.
- **Building pictures:** buildings show their in-game picture, kept on
  your computer after the first download. You can turn this off in Settings.
- **Advanced page:** same look as the rest of the app, with options listed
  in the order the search uses them and a search box.
- **Fix:** with "Use the whole computer" on, a first better layout appears
  again within seconds, instead of after about 90 s on 12-thread laptops.

## v1.0.0

First release of the desktop app, for Windows, macOS (Apple chip) and Linux.

- **Fewer roads:** load your city and the app searches for a layout that
  keeps every building connected with fewer road tiles. It runs on your
  computer; your city never leaves it.
- **Faster first result on laptops:** on computers with fewer than 12
  threads, the app first polishes the city you uploaded, so a better
  layout shows up in about 20 s.
- **"Use the whole computer" switch:** lets the search use every core,
  for a faster search when you don't need the computer meanwhile.
