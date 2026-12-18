"""Benchmark CP-SAT (the app's BEST_PRESET) against heuristic alternatives on
cities rebuilt from docs/records (scripts/alt_solvers/rebuild_city.py).

    .venv/bin/python scripts/alt_solvers/bench_alt.py --city fr16 --method lns \
        --scenario improve --box 300 --out output/alt/runs.jsonl

Methods (same thread budget: 2, what the app gives a 4-core laptop,
foeopt.machine.pick_parallelism(4)):
- cpsat:  RoadsFirstSearch with BEST_PRESET, workers=1, probe_workers=2.
- anneal: the existing foeopt.anneal, 2 seeds in 2 processes, best kept.
- lns:    scripts/alt_solvers/lns_heuristic.py, 2 seeds in 2 processes.

Scenarios:
- improve: start from a weaker saved record (the player's current city);
  CP-SAT gets seed_input (as in the app), the heuristics start from it.
- scratch: no starting layout; CP-SAT runs without seed_input; the heuristics
  start from foeopt.packer.repack (20% of the box) and fail when the packer
  cannot place every building.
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

START = {"fr16": None, "fr17": None, "darkzig": "darkzig-90", "fr24": None}


def _verify(ref, lay):
    from foeopt.legality import check
    from foeopt.validate import is_valid
    rep = check(lay, ref, military="connect")
    return {"violations": rep.violations[:3], "valid_roads": is_valid(lay),
            "ok": not rep.violations and is_valid(lay)}


def _heur_worker(args):
    city, start, method, box, seed, scenario = args
    from rebuild_city import load
    lay, _ = load(city, start)
    t0 = time.monotonic()
    events = []
    if scenario == "scratch":
        from foeopt.packer import repack
        from foeopt.router import RouteError, route
        from foeopt.validate import is_valid
        from foeopt.model import Layout
        packed = repack(lay, budget_seconds=0.2 * box).layout
        ids = {b.entity_id for b in packed.buildings}
        if len(ids) != len(lay.buildings):
            return {"seed": seed, "best": None,
                    "note": f"packer placed {len(ids)}/{len(lay.buildings)} buildings"}
        try:
            packed.roads = route(packed)
        except RouteError:
            return {"seed": seed, "best": None, "note": "packer layout not routable"}
        if not is_valid(packed):
            return {"seed": seed, "best": None, "note": "packer layout invalid"}
        start_lay = Layout(packed.region, packed.buildings, packed.townhall, packed.roads)
        events.append([round(time.monotonic() - t0, 1), len(packed.roads)])
    else:
        start_lay = lay
    left = box - (time.monotonic() - t0)
    if method == "anneal":
        from foeopt.anneal import anneal
        r = anneal(start_lay, seed=seed, budget_seconds=left)
        best = r.layout
    else:
        from lns_heuristic import LNS
        r = LNS(start_lay, seed=seed).run(
            left, on_improve=lambda t, n: events.append([round(t + box - left, 1), n]))
        best = r["layout"] if r else None
    if best is None:
        return {"seed": seed, "best": None, "note": "start not routable"}
    v = _verify(lay, best)
    return {"seed": seed, "best": len(best.roads) if v["ok"] else None,
            "delivered": len(best.roads), "verify": v, "events": events}


def run_heur(city, start, method, box, scenario):
    with mp.get_context("spawn").Pool(2) as pool:
        outs = pool.map(_heur_worker, [(city, start, method, box, s, scenario) for s in (1, 2)])
    oks = [o["best"] for o in outs if o["best"] is not None]
    return {"best": min(oks) if oks else None, "per_seed": outs}


def save_layout(lay, path):
    pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(path).write_text(json.dumps({
        "roads": sorted([x, y, lv] for (x, y), lv in lay.roads.items()),
        "buildings": {str(b.entity_id): [b.footprint.x, b.footprint.y]
                      for b in lay.buildings}}))


def apply_layout(lay, path):
    """The rebuilt city `lay` with the buildings and roads of a saved layout."""
    from dataclasses import replace
    from foeopt.model import Footprint, Layout
    d = json.loads(pathlib.Path(path).read_text())
    bs, th = [], None
    for b in lay.buildings:
        x, y = d["buildings"][str(b.entity_id)]
        b = replace(b, footprint=Footprint(x, y, b.footprint.width, b.footprint.length))
        bs.append(b)
        th = b if b.is_townhall else th
    return Layout(lay.region, bs, th, {(x, y): lv for x, y, lv in d["roads"]})


def run_cpsat(city, start, box, scenario, save=None):
    from bench import search_kwargs
    from foeopt.roads_first import RoadsFirstSearch
    from rebuild_city import load
    lay, _ = load(city, start)
    from foeopt.machine import machine_info
    import os
    info = machine_info(all_cores=os.environ.get("ALL_CORES") == "1")  # app sizing (PR 21)
    kw = search_kwargs({**{k: info[k] for k in ("workers", "probe_workers", "rebase_first")},
                        "seed_input": scenario == "improve"}, box)
    t0 = time.monotonic()
    events, best = [], {"n": None, "lay": None}

    def on_imp(bl, k, achieved):
        events.append([round(time.monotonic() - t0, 1), achieved])
        if best["n"] is None or achieved < best["n"]:
            best.update(n=achieved, lay=bl)

    res = RoadsFirstSearch(lay, **kw).run(on_improvement=on_imp)
    out = {"events": events, "verdict": res.get("verdict"),
           "wall_s": round(time.monotonic() - t0, 1)}
    if best["lay"] is not None:
        v = _verify(lay, best["lay"])
        out.update(verify=v, delivered=best["n"], best=best["n"] if v["ok"] else None)
        if save:
            save_layout(best["lay"], save)
    else:
        out["best"] = None
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", required=True)
    ap.add_argument("--method", choices=["cpsat", "anneal", "lns"], required=True)
    ap.add_argument("--scenario", choices=["improve", "scratch"], required=True)
    ap.add_argument("--box", type=float, default=300)
    ap.add_argument("--out", required=True)
    ap.add_argument("--save", help="cpsat: write the best layout here")
    a = ap.parse_args()
    from rebuild_city import rebuild
    start = START.get(a.city)
    _, info = rebuild(a.city, start)
    t0 = time.monotonic()
    if a.method == "cpsat":
        r = run_cpsat(a.city, start, a.box, a.scenario, save=a.save)
    else:
        r = run_heur(a.city, start, a.method, a.box, a.scenario)
    rec = {"city": a.city, "method": a.method, "scenario": a.scenario, "box": a.box,
           "start_roads": info["start_roads"] if a.scenario == "improve" else None,
           "best_known": info["best_record"], "wall_s": round(time.monotonic() - t0, 1),
           **r}
    p = pathlib.Path(a.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a") as fh:
        fh.write(json.dumps(rec, default=str) + "\n")
    print(json.dumps({k: rec[k] for k in ("city", "method", "scenario", "start_roads",
                                          "best_known", "best", "wall_s")}))


if __name__ == "__main__":
    main()
