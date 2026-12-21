"""Measure job retention and /api/stream with a deterministic solver replay.

    FOEOPT_NO_UPDATE=1 python -m scripts.bench_layout_events
"""
import gc
import json
import statistics
import time
import tracemalloc
from unittest.mock import patch

from scripts.bench import machine_lock
from scripts.unknown_probes.rebuild_city import load
from webapp.app import create_app


class Replay:
    def __init__(self, layout, **kwargs):
        self.city = layout

    def run(self, on_layout, on_improvement, **kwargs):
        n = len(self.city.roads)
        on_layout(self.city, n, n)
        on_improvement(self.city, n, n)
        return {"verdict": "DONE", "best_achieved": n}


def benchmark():
    app = create_app(db_path=":memory:")
    jobs = app.extensions["foeopt_jobs"]
    city, _ = load("fr17")
    client = app.test_client()

    def submit():
        jid = jobs.submit(city, time_box=1)
        deadline = time.monotonic() + 10
        while not jobs.is_done(jid):
            if time.monotonic() > deadline:
                raise TimeoutError("Replay stalled")
            time.sleep(0.0005)
        if jobs.snapshot(jid)["state"] != "done":
            raise ValueError(jobs.snapshot(jid)["error"])
        return jid

    with patch("webapp.runner.RoadsFirstSearch", Replay):
        submit()
        gc.collect()
        tracemalloc.start()
        ids = [submit() for _ in range(32)]
        gc.collect()
        retained = tracemalloc.get_traced_memory()[0]
        tracemalloc.stop()
        durations = []
        for jid in ids[-7:]:
            start = time.perf_counter()
            with client.get(f"/api/stream/{jid}") as response:
                body = response.get_data(as_text=True)
            durations.append(time.perf_counter() - start)
            for event in ("layout", "improvement", "done"):
                if body.count(f"event: {event}\n") != 1:
                    raise ValueError(f"Expected a single {event} event")
        return {"runs": len(ids), "jobs_retained": sum(jobs.exists(jid) for jid in ids),
                "retained_kib": round(retained / 1024, 1),
                "median_stream_ms": round(statistics.median(durations) * 1000, 2)}


if __name__ == "__main__":
    with machine_lock(True, "layout events"):
        print(json.dumps(benchmark()))
