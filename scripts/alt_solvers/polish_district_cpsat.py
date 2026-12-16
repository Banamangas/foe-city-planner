"""District CP-SAT polish on a saved layout: one process, 2 CP-SAT workers.

    .venv/bin/python scripts/alt_solvers/polish_district_cpsat.py --city fr17 \
        --layout output/alt/fr17-cpsat300.json --box 120 --seed 1 --out output/alt/dcp.jsonl
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "scripts")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", required=True)
    ap.add_argument("--layout", required=True)
    ap.add_argument("--box", type=float, default=120)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    from bench_alt import START, _verify, apply_layout
    from district_cpsat import DistrictCPSAT
    from rebuild_city import load
    ref, _ = load(a.city, START.get(a.city))
    lay = apply_layout(ref, a.layout)
    events = []
    t0 = time.monotonic()
    d = DistrictCPSAT(lay, seed=a.seed, rmin=4, rmax=9, vmax=30, solve_s=5.0, workers=2)
    res = d.run(lay, a.box, on_improve=lambda t, n: events.append([t, n]))
    v = _verify(ref, res["layout"])
    rec = {"city": a.city, "method": "cpsat300+districtCPSAT120", "seed": a.seed,
           "start": len(lay.roads), "best": res["best"] if v["ok"] else None,
           "delivered": res["best"], "verify": v, "events": events, "stats": res["stats"],
           "wall_s": round(time.monotonic() - t0, 1)}
    with open(a.out, "a") as fh:
        fh.write(json.dumps(rec) + "\n")
    print(json.dumps({k: rec[k] for k in ("city", "seed", "start", "best", "events", "stats")}))


if __name__ == "__main__":
    main()
