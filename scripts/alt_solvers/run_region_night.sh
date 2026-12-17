#!/bin/sh
# Overnight: region CP-SAT on FR24, then controls. Sequential (wall-clock limits).
OUT=output/alt/region.jsonl
P=scripts/alt_solvers
# FR24: start = the app's own 300 s result on current main (app sizing)
.venv/bin/python $P/bench_alt.py --city fr24 --method cpsat --scenario improve --box 300 --out $OUT --save output/alt/fr24-app300.json
for cfg in "0.15 60 2" "0.25 120 2" "0.33 240 2" "0.25 120 4"; do
  set -- $cfg
  .venv/bin/python $P/polish_region.py --city fr24 --layout output/alt/fr24-app300.json --box 1800 --frac $1 --solve $2 --workers $3 --out $OUT --label "app300+region1800"
done
# control: the app alone for the same total time (300 + 1800 s)
.venv/bin/python $P/bench_alt.py --city fr24 --method cpsat --scenario improve --box 2100 --out $OUT
# other cities: app 300 + region 600 vs app 900
for c in fr16 fr17 darkzig; do
  .venv/bin/python $P/bench_alt.py --city $c --method cpsat --scenario improve --box 300 --out $OUT --save output/alt/$c-app300.json
  .venv/bin/python $P/polish_region.py --city $c --layout output/alt/$c-app300.json --box 600 --frac 0.25 --solve 120 --workers 2 --out $OUT --label "app300+region600"
  .venv/bin/python $P/bench_alt.py --city $c --method cpsat --scenario improve --box 900 --out $OUT
done
echo ALL_DONE
