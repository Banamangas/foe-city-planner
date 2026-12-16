#!/bin/sh
# Sequential: CP-SAT limits are wall-clock, so runs never overlap.
OUT=${1:-output/alt/runs.jsonl}
BOX=${2:-300}
for city in fr16 fr17 darkzig fr24; do
  for m in cpsat lns anneal; do
    .venv/bin/python scripts/alt_solvers/bench_alt.py --city $city --method $m --scenario improve --box $BOX --out $OUT
  done
done
for city in fr16 fr17 darkzig fr24; do
  for m in cpsat lns; do
    .venv/bin/python scripts/alt_solvers/bench_alt.py --city $city --method $m --scenario scratch --box $BOX --out $OUT
  done
done
