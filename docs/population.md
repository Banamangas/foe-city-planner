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
edit the draft and undo changes. The form above covers buildings already placed
in the uploaded city.

The planner saves your values and the time you entered them with the
cached city. They survive reopening the same upload. Changes to the
upload or the original population effects can invalidate them. Use
**Clear my values** to return to the original estimate without undoing
your edits. The planner leaves these entries out of Forge Hammer exports.

## Adding buildings by size

In advanced mode, open **Add buildings** and find **Custom size**. Enter
**Population per copy** before adding the building. For example, two
workshops at −15 each require 30 people. Use 0 for a neutral building or
leave the field blank if you do not know. A blank value stays unverified.

To change a value in advanced mode or in step 2, expand **Population per
copy** in the planned list. Choose **Apply to all copies** to update that
row. Clear the field and apply to mark the value unknown again. You can
undo either change. Buildings of the same size with the same road
requirements share the 999-copy limit even when their values differ.

Size-only buildings have no Forge Hammer ID. They count during planning
and optimization, but the exported plan leaves them out. The planner
checks the balance again using the buildings it can export. For example,
if a custom house provides the last 20 people a workshop needs, the
export will be blocked with a shortage of 20. Replace the house with a
building from the catalogue or reduce demand before exporting.
