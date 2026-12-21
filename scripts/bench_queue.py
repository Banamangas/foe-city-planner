"""Measure parent queue bookkeeping and cancellation on a public reconstruction.

Run with python -m scripts.bench_queue. Probes deliberately return UNSAT
immediately to isolate generation, dispatch and retention from solver timing.
"""
import gc
import json
import random
import time
import tracemalloc
from types import SimpleNamespace

from foeopt.roads_first import Pattern
from foeopt.work_queue import LevelQueue
from scripts.bench import machine_lock
from scripts.unknown_probes.rebuild_city import load


def _task(payload):
    _, k, index, _ = payload
    return {"k": k, "status": "UNSAT", "achieved": None, "secs": 0.0, "pat_index": index}


def _queue(layout, patterns, should_stop=None):
    params = SimpleNamespace(patterns=patterns, deadline=time.monotonic() + 120,
                             pattern_family="nonuniform", th_anchors="full")
    return LevelQueue(layout, set(layout.region.cells), layout.road_needing(),
                      random.Random(0), params, workers=1, init_args=(layout, 1.0, 1),
                      coverage={}, task_fn=_task, should_stop=should_stop)


def benchmark():
    city, _ = load("fr16")
    q = _queue(city, 60)
    try:
        # Warm the anchor/geometry caches and worker pipes before measuring.
        q.levels([80])
        gc.collect()
        tracemalloc.start()
        for k in range(82, 98, 2):
            q.levels([k])
        q.drain(time.monotonic() + 10)
        gc.collect()
        retained = tracemalloc.get_traced_memory()[0]
        tracemalloc.stop()
        patterns = sum(isinstance(o, Pattern) for o in gc.get_objects())
        assert not q.pending and not q.outstanding
        result = {"dispatched": q.stats["dispatched"], "retained_patterns": patterns,
                  "retained_kib": round(retained / 1024, 1)}
    finally:
        q.close()

    city, _ = load("fr24")
    q = _queue(city, 200, should_stop=lambda: time.monotonic() >= stop_at)
    q.params.quality_index_band = (3, 4)
    q.params.spacing_draws = True
    try:
        stop_at = time.monotonic() + 0.05
        answers = q.levels([220, 216, 212])
        result.update(cancel_lag_ms=round((time.monotonic() - stop_at) * 1000, 2),
                      dispatched_after_stop=q.stats["dispatched"], answers=answers)
    finally:
        q.close()
    return result


if __name__ == "__main__":
    with machine_lock(True, "queue"):
        print(json.dumps(benchmark()))
