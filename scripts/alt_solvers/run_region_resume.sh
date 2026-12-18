#!/bin/sh
# Resume after the VM restart: remaining controls, other cities, FR24 repeats.
OUT=output/alt/region.jsonl; P=scripts/alt_solvers
.venv/bin/python $P/bench_alt.py --city fr24 --method cpsat --scenario improve --box 2100 --out $OUT
for c in fr16 fr17 darkzig; do
  .venv/bin/python $P/bench_alt.py --city $c --method cpsat --scenario improve --box 300 --out $OUT --save output/alt/$c-app300.json
  .venv/bin/python $P/polish_region.py --city $c --layout output/alt/$c-app300.json --box 600 --frac 0.25 --solve 120 --workers 2 --out $OUT --label "app300+region600"
  .venv/bin/python $P/bench_alt.py --city $c --method cpsat --scenario improve --box 900 --out $OUT
done
ALL_CORES=1 .venv/bin/python $P/bench_alt.py --city fr24 --method cpsat --scenario improve --box 2100 --out $OUT
for s in 2 3; do
  .venv/bin/python $P/polish_region.py --city fr24 --layout output/alt/fr24-app300.json --box 1800 --frac 0.25 --solve 120 --workers 4 --seed $s --out $OUT --label "app300+region1800"
done
echo ALL_DONE
