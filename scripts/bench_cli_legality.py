"""Benchmark mixed single/double-road repairs with synthetic cities.

    python -m scripts.bench_cli_legality
"""
import json
import random
import statistics
import time

from foeopt.legality import check
from foeopt.lns import rebuild_corridor
from foeopt.model import Building, Footprint, Layout, Region
from scripts.bench import machine_lock


def mixed_city(count=4):
    def building(eid, x, y, level=1):
        hall = eid == 1
        return Building(eid, f"type{eid}", "main_building" if hall else "residential",
                        Footprint(x, y, 2, 2), not hall, level, hall, None, None, str(eid))

    hall = building(1, 4, 0)
    double = building(2, 0, 0, 2)
    houses = [building(i + 10, 8, 2 * i) for i in range(count)]
    region = Region(frozenset((x, y) for x in range(14) for y in range(2 * count + 3)))
    roads = {(x, y): 2 for x in (2, 3) for y in (0, 1)}
    run = [(7, y) for y in range(2 * count)]
    roads.update(dict.fromkeys(run, 1))
    roads[(6, 0)] = 1
    city = Layout(region, [hall, double, *houses], hall, roads)
    assert check(city, city).ok
    return city, run, houses


def benchmark():
    samples = [mixed_city(count) for count in (2, 3, 4, 5, 6, 7)]

    def batch():
        return [(city, rebuild_corridor(city, run, houses, random.Random(seed)))
                for city, run, houses in samples for seed in range(4)]

    results = batch()
    times = []
    for _ in range(9):
        start = time.perf_counter()
        actual = batch()
        times.append(time.perf_counter() - start)
        if actual != results:
            raise ValueError("Non-reproducible repair")
    returned = [(source, candidate) for source, candidate in results if candidate is not None]
    valid = [(s, c) for s, c in returned if check(c, s).ok]
    return {"attempts": len(results), "returned": len(returned), "valid": len(valid),
            "legal_improvements": sum(len(c.roads) < len(s.roads) for s, c in valid),
            "median_ms": round(statistics.median(times) * 1000, 3)}


if __name__ == "__main__":
    with machine_lock(True, "cli mixed road repair"):
        print(json.dumps(benchmark()))
