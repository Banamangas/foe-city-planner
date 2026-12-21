"""Measure fixed-position routing and compare output fingerprints across revisions.

    python -m scripts.bench_router --repeats 9
    python -m scripts.bench_router --cities /path/to/private-exports

The default cases are public reconstructions. Exports are loaded recursively.
"""
import argparse
import hashlib
import json
import statistics
import time
from pathlib import Path

from foeopt.legality import check
from foeopt.loader import UnknownBuildings, load_layout
from foeopt.model import Layout
from foeopt.router import RouteError, route
from scripts.bench import machine_lock
from scripts.unknown_probes.rebuild_city import load


def inputs(folder):
    if folder is None:
        for name in ("darkzig", "fr16", "fr17", "fr24"):
            start = "darkzig-90-roads-legal-rules" if name == "darkzig" else None
            yield load(name, start)[0]
    else:
        for path in sorted(folder.rglob("*.json")):
            try:
                yield load_layout(str(path))
            except UnknownBuildings:
                print(f"Skipped {path.name} due to missing catalog definitions")


def benchmark(layouts, repeats):
    cases = [(city, {c: level for c, level in city.roads.items() if level >= 2})
             for city in layouts]
    if not cases:
        raise ValueError("No benchmark inputs")

    def run():
        outputs = []
        for city, fixed in cases:
            try:
                outputs.append(route(city, fixed=fixed))
            except RouteError:
                outputs.append(None)
        return outputs

    expected = run()
    durations = []
    for _ in range(repeats):
        start = time.perf_counter()
        actual = run()
        durations.append(time.perf_counter() - start)
        if actual != expected:
            raise ValueError("Route changed between repeats")
    valid = sum(roads is not None and check(
        Layout(city.region, city.buildings, city.townhall, roads), city).ok
                for (city, _), roads in zip(cases, expected))
    output = [sorted(r.items()) if r is not None else None for r in expected]
    return {"cases": len(cases), "valid": valid, "failed": expected.count(None),
            "roads": sum(len(r) for r in expected if r is not None),
            "digest": hashlib.sha256(json.dumps(output).encode()).hexdigest()[:16],
            "median_ms": round(statistics.median(durations) * 1000, 3)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cities", type=Path)
    parser.add_argument("--repeats", type=int, default=9)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    with machine_lock(True, "router"):
        print(json.dumps(benchmark(list(inputs(args.cities)), args.repeats)))
