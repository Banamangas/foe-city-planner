"""Time one local corridor repair at the default cap of 12 buildings.

    python -m scripts.bench_corridor
"""
import hashlib
import json
import random
import statistics
import time

from foeopt.legality import check
from foeopt.lns import find_corridor, rebuild_corridor
from foeopt.model import Building, Footprint, Layout, Region
from scripts.bench import machine_lock
from webapp.collector import layout_to_dict


def corridor():
    hall = Building(1, "hall", "main_building", Footprint(0, 0, 2, 2),
                    False, 1, True, None, None, "Town Hall")
    houses = [Building(i + 2, "house", "residential", Footprint(4, i * 2, 2, 2),
                       True, 1, False, None, None, "House") for i in range(12)]
    roads = {(3, y): 1 for y in range(24)} | {(2, 0): 1}
    region = Region(frozenset((x, y) for x in range(10) for y in range(26)))
    return Layout(region, [hall, *houses], hall, roads)


def benchmark():
    city = corridor()
    times, plans = [], []
    for seed in range(7):
        rng = random.Random(seed)
        start = time.perf_counter()
        run, victims = find_corridor(city, rng)
        result = rebuild_corridor(city, run, victims, rng)
        times.append(time.perf_counter() - start)
        if len(victims) != 12 or result is None or not check(result, city).ok:
            raise ValueError("Unexpected repair")
        plans.append(layout_to_dict(result))
    return {"median_ms": round(statistics.median(times) * 1000, 3),
            "roads": [len(p["roads"]) for p in plans],
            "digest": hashlib.sha256(json.dumps(plans, sort_keys=True).encode()).hexdigest()[:16]}


if __name__ == "__main__":
    with machine_lock(True, "corridor"):
        print(json.dumps(benchmark()))
