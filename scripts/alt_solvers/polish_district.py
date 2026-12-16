"""Run the district local search on a saved layout (2 seeds, 2 processes).

    .venv/bin/python scripts/alt_solvers/polish_district.py --city fr17 \
        --layout output/alt/fr17-cpsat300.json --box 120 --out output/alt/hybrid.jsonl
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "scripts")]


def _work(args):
    city, layout_path, box, seed = args
    from bench_alt import START, _verify, apply_layout
    from district_lns import DistrictLNS
    from rebuild_city import load
    ref, _ = load(city, START.get(city))
    lay = apply_layout(ref, layout_path)
    events = []
    res = DistrictLNS(lay, seed=seed).run(lay, box, on_improve=lambda t, n: events.append([t, n]))
    v = _verify(ref, res["layout"])
    return {"seed": seed, "start": len(lay.roads), "best": res["best"] if v["ok"] else None,
            "delivered": res["best"], "verify": v, "events": events, "iters": res["iters"],
            "stats": res["stats"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", required=True)
    ap.add_argument("--layout", required=True)
    ap.add_argument("--box", type=float, default=120)
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", default="district")
    a = ap.parse_args()
    t0 = time.monotonic()
    with mp.get_context("spawn").Pool(2) as pool:
        outs = pool.map(_work, [(a.city, a.layout, a.box, s) for s in (1, 2)])
    oks = [o["best"] for o in outs if o["best"] is not None]
    rec = {"city": a.city, "method": a.label, "box": a.box, "start": outs[0]["start"],
           "best": min(oks) if oks else None, "wall_s": round(time.monotonic() - t0, 1),
           "per_seed": outs}
    with open(a.out, "a") as fh:
        fh.write(json.dumps(rec, default=str) + "\n")
    print(json.dumps({k: rec[k] for k in ("city", "method", "start", "best", "wall_s")}))


if __name__ == "__main__":
    main()
