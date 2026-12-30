# Checking available population

Use **Enter missing population values** in step 1, step 2 or advanced mode
when the planner lacks population data for a building in your uploaded city.
If every placed building has a known effect, the planner calculates the
balance directly and hides the form.

- **Available in game before edits** is the free population shown in the game
  for the city you uploaded. It already includes all your placed buildings.
  The planner uses it as the starting balance and adds only the changes
  in your draft. The provided and required columns still count known values only.
- **Individual buildings** are identified by their instance number. Enter
  a positive whole number for population provided, a negative number for
  population required, or 0 for a building you know has no effect. Leave
  unknown values blank. Only missing effects with a unique ID can be filled.
  A value for a Great Building leaves its level, other bonuses and storage
  protection unchanged.
- Choose **Apply values**. You can enter either kind of value or both.
  If you fill all the gaps and also enter a starting balance, the two
  results must agree. Check the signs and the city you exported if they differ.

For example, suppose the game shows 30 people available and one house has
an unknown effect. Storing a building that requires 10 people raises the
balance to 40. Storing the house too leaves the result unverified until
you enter its effect. If it provides 40 people, storing the other building
first leaves exactly zero after both moves. Storing the house alone would
leave a shortage of 10.

With a confirmed balance, the planner blocks optimization and export if
a change has an unknown effect or the result is negative. You can still
edit the draft and undo changes. The form covers buildings already placed
in the uploaded city. It cannot supply an effect for a new custom addition.

The planner saves your values and the time you entered them with the
cached city. They survive reopening the same upload. Changes to the
upload or the original population effects can invalidate them. Use
**Clear my values** to return to the original estimate without undoing
your edits. The planner leaves these entries out of Forge Hammer exports.
