#!/bin/sh
OUT=output/alt/runs.jsonl; BOX=300
b() { .venv/bin/python scripts/alt_solvers/bench_alt.py --box $BOX --out $OUT "$@"; }
for c in fr16 fr17 darkzig fr24; do b --city $c --method cpsat --scenario improve; done
for c in darkzig fr24; do b --city $c --method lns --scenario improve; b --city $c --method anneal --scenario improve; done
b --city fr24 --method cpsat --scenario scratch
for c in fr16 fr17 darkzig fr24; do b --city $c --method lns --scenario scratch; done
