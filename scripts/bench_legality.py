"""Benchmark validation of valid layouts and deliberately inconsistent copies.

    python -m scripts.bench_legality
"""
import json
import statistics
import time
from dataclasses import replace

from foeopt.legality import check
from scripts.bench import machine_lock
from scripts.unknown_probes.rebuild_city import load


def cases():
    for name in ("darkzig", "fr16", "fr17", "fr24"):
        start = "darkzig-90-roads-legal-rules" if name == "darkzig" else None
        src, _ = load(name, start)
        clean = replace(src, buildings=list(reversed(src.buildings)))
        yield src, clean, [
            replace(clean, roads={}, buildings=[replace(b, needs_road=False) for b in clean.buildings]),
            replace(clean, buildings=[replace(b, cityentity_id="other") if not b.is_townhall
                                      else b for b in clean.buildings]),
            replace(clean, townhall=replace(src.townhall, entity_id=-1)),
        ]


def benchmark():
    samples = list(cases())
    valid = sum(check(clean, src).ok for src, clean, _ in samples)
    accepted = sum(check(bad, src).ok for src, _, broken in samples for bad in broken)
    times = []
    for _ in range(9):
        t = time.perf_counter()
        for _ in range(25):
            for src, clean, _ in samples:
                check(clean, src)
        times.append(time.perf_counter() - t)
    return {"valid_accepted": valid, "invalid_accepted": accepted,
            "checks_per_repeat": 25 * len(samples),
            "median_ms": round(statistics.median(times) * 1000, 2)}


if __name__ == "__main__":
    with machine_lock(True, "legality"):
        print(json.dumps(benchmark()))
