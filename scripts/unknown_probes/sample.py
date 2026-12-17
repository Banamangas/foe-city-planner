"""Probe a random sample of each level's skeletons, as the walk generates them.

    .venv/bin/python scripts/unknown_probes/sample.py fr16 --ks 76,80,84 \
        --per-level 16 --limit 30 --probe-workers 2 --procs 2 --out output/unknown_probes/fr16-sample.jsonl

Skeletons come from the BEST_PRESET generator (nonuniform, band 3-4, full TH
anchors, 200 patterns) and the production prefilter. Each probe is the
production position probe; the jsonl keeps the skeleton so it can be re-solved.
Rows already in --out are skipped, so an interrupted call can be resumed.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import pathlib
import random
import sys
import time
import types

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from rebuild_city import load

from foeopt import roads_first as rf

_CITY = {}


def params_ns(patterns=200):
    return types.SimpleNamespace(th_anchors="full", pattern_family="nonuniform",
                                 quality_index_band=(3, 4), patterns=patterns,
                                 comb_modes=("alternate",), chain_anchors=0)


def level_patterns(lay, k, seed=0, patterns=200):
    region = set(lay.region.cells)
    st = rf._generate_levels(lay, region, lay.road_needing(), [k], random.Random(seed * 1000 + k),
                             params_ns(patterns), lambda r: None)
    return st[k]["pats"], st[k]["surviving"]


def pat_to_json(p):
    th = p.th
    return {"th": [th.x, th.y, th.width, th.length], "roads": sorted(map(list, p.roads)),
            "params": {k: v for k, v in (p.params or {}).items()
                       if isinstance(v, (int, float, str, bool, list, tuple, type(None)))}}


def pat_from_json(d):
    from foeopt.model import Footprint
    return rf.Pattern(th=Footprint(*d["th"]), roads=frozenset(map(tuple, d["roads"])),
                      params=d.get("params") or {})


def _init(city):
    lay, _ = load(city)
    _CITY["lay"] = lay


def maxplace_probe(pat, region, consumers, limit, workers, overrides=None, diag=None,
                   weight="area"):
    """The position probe as an optimisation: every class may place FEWER
    members than it has, and the objective maximises the placed area. SAT iff
    the optimum places everything; UNSAT iff the bound proves it cannot. Lets
    CP-SAT use its objective machinery (LNS, LP bound) on a feasibility model."""
    from ortools.sat.python import cp_model
    m = cp_model.CpModel()
    built = rf._position_model(pat, region, consumers, m=m)
    if built is None:
        return "UNSAT"
    m, lits, classes = built
    # relax exactly the per-class count constraints (sum == members) to <=
    rows = {frozenset(v.Index() for _, v in row): key for key, row in lits.items()
            if key != rf.LANE_KEY}
    for c in m.Proto().constraints:
        if c.has_linear() and frozenset(c.linear.vars) in rows:
            c.linear.domain[0] = 0
    terms, total = [], 0
    for key, row in lits.items():
        if key == rf.LANE_KEY:
            continue
        w = key[0] * key[1] if weight == "area" else 1
        terms += [w * v for _, v in row]
        total += w * len(classes[key])
    m.Maximize(sum(terms))
    s = cp_model.CpSolver()
    s.parameters.num_search_workers = workers
    s.parameters.random_seed = 0
    s.parameters.max_time_in_seconds = limit
    for k, v in (overrides or {}).items():
        setattr(s.parameters, k, v)

    def on_bound(b):        # proven: not everything fits -> UNSAT now
        if b < total - 0.5:
            s.stop_search()
    s.best_bound_callback = on_bound

    class Stop(cp_model.CpSolverSolutionCallback):
        def on_solution_callback(self):
            if self.ObjectiveValue() >= total:
                self.StopSearch()
    st = s.Solve(m, Stop())
    obj = s.ObjectiveValue() if st in (cp_model.OPTIMAL, cp_model.FEASIBLE) else None
    if diag is not None:
        diag.update(total=total, best=obj, bound=s.BestObjectiveBound(),
                    branches=s.NumBranches(), solver_status=s.status_name(st))
    if obj is not None and obj >= total:
        return "SAT"
    if s.BestObjectiveBound() < total or st == cp_model.OPTIMAL:
        return "UNSAT"
    return "UNKNOWN"


def _probe(job):
    k, idx, pj, limit, pw, overrides = job
    lay = _CITY["lay"]
    overrides = dict(overrides or {})
    mode = overrides.pop("_mode", None)
    if mode == "maxplace":
        diag = {}
        t0 = time.monotonic()
        st = maxplace_probe(pat_from_json(pj), set(lay.region.cells), lay.road_needing(),
                            limit, pw, overrides, diag)
        return {"k": k, "idx": idx, "status": st, "secs": round(time.monotonic() - t0, 2),
                "limit": limit, "probe_workers": pw, "diag": diag, "pattern": pj}
    region = set(lay.region.cells)
    diag = {}
    t0 = time.monotonic()
    st, _ = rf.probe(pat_from_json(pj), region, lay.road_needing(), probe_limit=limit,
                     probe_workers=pw, model="position", diag=diag,
                     solver_overrides=overrides or None)
    return {"k": k, "idx": idx, "status": st, "secs": round(time.monotonic() - t0, 2),
            "limit": limit, "probe_workers": pw, "diag": diag, "pattern": pj}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("city")
    ap.add_argument("--ks", required=True)
    ap.add_argument("--per-level", type=int, default=16)
    ap.add_argument("--limit", type=float, default=30)
    ap.add_argument("--probe-workers", type=int, default=2)
    ap.add_argument("--procs", type=int, default=2)
    ap.add_argument("--max-wall", type=float, default=540)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if out.exists():
        for line in out.read_text().splitlines():
            r = json.loads(line)
            done.add((r["k"], r["idx"]))
    lay, _ = load(a.city)
    jobs = []
    for k in map(int, a.ks.split(",")):
        pats, surv = level_patterns(lay, k)
        rng = random.Random(k)
        pick = sorted(rng.sample(range(len(surv)), min(a.per_level, len(surv))))
        print(f"k={k}: {len(pats)} generated, {len(surv)} after prefilter, probing {len(pick)}",
              flush=True)
        jobs += [(k, i, pat_to_json(surv[i]), a.limit, a.probe_workers, None)
                 for i in pick if (k, i) not in done]
    t0 = time.monotonic()
    n = 0
    with mp.get_context("fork").Pool(a.procs, initializer=_init, initargs=(a.city,)) as pool, \
            out.open("a") as fh:
        for r in pool.imap_unordered(_probe, jobs):
            fh.write(json.dumps(r) + "\n")
            fh.flush()
            n += 1
            if time.monotonic() - t0 > a.max_wall:
                print(f"stopping at max-wall after {n} probes; rerun to resume", flush=True)
                pool.terminate()
                break
    print(f"{n} probes written, {len(jobs) - n} left", flush=True)


if __name__ == "__main__":
    main()
