"""Measure ranked probes before time-boxed polishing.

    python -m scripts.bench_first_fit fr16 --seed 0 --probes 4
    python -m scripts.bench_first_fit cities/example.json --probes 2 --limit 4 --repair 2

Accepts a local export or an approximate city reconstructed from docs/records.
Use the same inputs and seed on each revision. Compare network digests before
times or road counts. Keep output private, as layouts include game entity IDs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import time
from pathlib import Path
from types import SimpleNamespace

from ortools.sat.python import cp_model  # warm up the solver import before timing

from foeopt import roads_first as rf
from foeopt.bounds import pick_k_start
from foeopt.chains import compose
from foeopt.loader import load_layout
from foeopt.skeleton_rank import make_tight_ratio_scorer
from scripts.bench import machine_lock
from scripts.unknown_probes.rebuild_city import load
from scripts.verify_layout_file import verify
from webapp.collector import layout_to_dict


def benchmark(city, seed, probes, output, limit=10.0, repair=5.0):
    path = Path(city)
    if path.is_file():
        source = load_layout(str(path))
        city = path.stem
    else:
        source, _ = load(city)
    layout = compose(source)
    region = set(layout.region.cells)
    consumers = layout.road_needing()
    k = pick_k_start(layout, "nonuniform")
    params = SimpleNamespace(pattern_family="nonuniform", th_anchors="full", patterns=200,
                             quality_index_band=(3, 4), spacing_draws=True)
    rf._worker_init(layout, probe_limit=limit, probe_workers=1, symmetry_breaking=False,
                    model="position", relaxed_probe=True, road_witness=True, exact_repair=repair)
    t0 = time.perf_counter()
    state = rf._generate_levels(layout, region, consumers, [k], random.Random(seed),
                                params, lambda row: None, scorer=make_tight_ratio_scorer(source))
    patterns = state[k]["surviving"]
    t1 = time.perf_counter()
    rows = [rf._run_probe((p, k, i)) for i, p in enumerate(patterns[:probes])]
    end = time.perf_counter()

    if len(rows) != probes:
        raise ValueError(f"Only {len(rows)} networks available for {city} at k={k}")
    output.mkdir(parents=True, exist_ok=True)
    rejected = {}
    for i, row in enumerate(rows):
        if row["layout"] is None:
            continue
        result = row["layout"]
        path = output / f"{city}-{seed}-{i}.json"
        path.write_text(json.dumps({"achieved": row["achieved"], **layout_to_dict(result)}))
        report = verify(source, json.loads(path.read_text()))
        if not report["ok"]:
            rejected[i] = report
            row.update(status="INVALID", achieved=None)
    networks = [(p.th.x, p.th.y, sorted(p.roads)) for p in patterns]
    digest = hashlib.sha256(json.dumps(networks).encode()).hexdigest()[:16]
    return {"city": city, "seed": seed, "k": k, "networks": len(patterns), "digest": digest,
            "generate_rank_s": round(t1 - t0, 4), "total_s": round(end - t0, 4),
            "limit": limit, "repair": repair, "input_roads": len(source.roads),
            "rejected": rejected,
            "status": [r["status"] for r in rows], "roads": [r["achieved"] for r in rows],
            "phases": [r["phases"] for r in rows]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("city", help="export path or record name (darkzig, fr16, fr17, fr24)")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--probes", type=int, default=4)
    parser.add_argument("--limit", type=float, default=10.0)
    parser.add_argument("--repair", type=float, default=5.0)
    parser.add_argument("--output", type=Path, default=Path("output/first-fit"))
    args = parser.parse_args()
    if args.probes < 1 or args.limit <= 0 or args.repair < 0:
        parser.error("probes and limit must be positive, repair must be nonnegative")
    with machine_lock(True, "first-fit"):
        result = benchmark(args.city, args.seed, args.probes, args.output, args.limit, args.repair)
        print(json.dumps(result))
        if result["rejected"]:
            raise SystemExit(1)
