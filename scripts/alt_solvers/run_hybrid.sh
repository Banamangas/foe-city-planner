#!/bin/sh
# CP-SAT 300 s then district search 120 s, vs CP-SAT 420 s. Sequential.
OUT=output/alt/hybrid.jsonl
for c in fr16 fr17 darkzig fr24; do
  .venv/bin/python scripts/alt_solvers/bench_alt.py --city $c --method cpsat --scenario improve --box 300 --out $OUT --save output/alt/$c-cpsat300.json
  .venv/bin/python scripts/alt_solvers/polish_district.py --city $c --layout output/alt/$c-cpsat300.json --box 120 --out $OUT --label cpsat300+district120
  .venv/bin/python scripts/alt_solvers/bench_alt.py --city $c --method cpsat --scenario improve --box 420 --out $OUT
done
