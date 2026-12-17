"""Region CP-SAT polish on a saved layout.

    .venv/bin/python scripts/alt_solvers/polish_region.py --city fr24 \
        --layout output/alt/fr24-app300.json --box 1800 --frac 0.25 --solve 120 \
        --workers 2 --out output/alt/region.jsonl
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
    ap.add_argument("--box", type=float, required=True)
    ap.add_argument("--frac", type=float, default=0.33)
    ap.add_argument("--solve", type=float, default=120)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", default="region")
    a = ap.parse_args()
    from bench_alt import START, _verify, apply_layout
    from region_cpsat import RegionCPSAT
    from rebuild_city import load
    ref, _ = load(a.city, START.get(a.city))
    lay = apply_layout(ref, a.layout)
    events = []
    t0 = time.monotonic()
    r = RegionCPSAT(lay, seed=a.seed, frac=a.frac, solve_s=a.solve, workers=a.workers)
    res = r.run(lay, a.box, on_improve=lambda t, n: (events.append([t, n]),
                                                     print("improve", t, n, flush=True)))
    v = _verify(ref, res["layout"])
    rec = {"city": a.city, "method": a.label, "frac": a.frac, "solve": a.solve,
           "workers": a.workers, "box": a.box, "start": len(lay.roads),
           "best": res["best"] if v["ok"] else None, "delivered": res["best"],
           "verify": v, "events": events, "log": res["log"],
           "wall_s": round(time.monotonic() - t0, 1)}
    with open(a.out, "a") as fh:
        fh.write(json.dumps(rec) + "\n")
    print(json.dumps({k: rec[k] for k in ("city", "method", "frac", "solve", "workers",
                                          "start", "best", "events")}), flush=True)


if __name__ == "__main__":
    main()
