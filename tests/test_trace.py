import time

from tests.test_runner import _tiny_layout
from webapp.runner import JobManager
from webapp.trace import RunTrace


def test_trace_records_phases_improvements_and_levels():
    tr = RunTrace(start=100.0)
    tr.phase("seed", now=100.0)
    tr.improvement(90, now=101.0)
    tr.phase("walk", now=105.0)
    tr.phase("walk", now=106.0)            # same phase again: one entry
    tr.level(80, "FEASIBLE")
    tr.level(78, "INFEASIBLE")
    tr.level(76, "WHATEVER")                # unknown outcome -> undecided
    tr.improvement(85, now=110.0)
    tr.improvement(85, now=111.0)           # no gain: not recorded
    tr.improvement(87, now=112.0)           # worse: not recorded
    d = tr.as_dict()
    assert d["phases"] == [[0.0, "seed"], [5.0, "walk"]]
    assert d["history"] == [[1.0, 90, "seed"], [10.0, 85, "walk"]]
    assert d["levels"] == {"76": "INCONCLUSIVE", "78": "INFEASIBLE", "80": "FEASIBLE"}
    assert d["last_level"] == 76


def test_job_status_carries_the_trace(monkeypatch):
    import threading

    import webapp.runner as runner_mod
    release = threading.Event()

    class FakeSearch:
        def __init__(self, layout, **kwargs):
            pass

        def run(self, on_improvement=None, on_status=None, should_stop=None,
                on_phase=None, **_kw):
            on_phase("walk")
            on_status(42, "FEASIBLE", 0, 0)
            release.wait(5)
            return {"verdict": "DONE", "results": {}}

    monkeypatch.setattr(runner_mod, "RoadsFirstSearch", FakeSearch)
    jobs = JobManager()
    jid = jobs.submit(_tiny_layout(), time_box=1.0, patterns=5, probe_limit=1.0, workers=1)
    for _ in range(200):
        if jobs.status(jid)["trace"]["levels"]:
            break
        time.sleep(0.02)
    tr = jobs.status(jid)["trace"]
    release.set()
    assert tr["levels"] == {"42": "FEASIBLE"} and tr["phases"][0][1] == "walk"
    for _ in range(200):
        if jobs.is_done(jid):
            break
        time.sleep(0.02)
    assert jobs.snapshot(jid)["trace"]["last_level"] == 42


def test_distinct_road_layouts_ignore_retries_but_not_equal_length_routes(monkeypatch):
    from foeopt.model import Footprint
    from foeopt.roads_first import Pattern

    class Search:
        def __init__(self, *args, **kwargs):
            pass

        def run(self, on_pattern, **kwargs):
            for x, y, seed in [(0, 1, 1), (0, 1, 2), (0, 2, 1), (1, 2, 1)]:
                on_pattern(Pattern(Footprint(x, 0, 1, 1), frozenset({(1, y)}), {"seed": seed}))
            return {"verdict": "DONE", "results": {}}

    monkeypatch.setattr("webapp.runner.RoadsFirstSearch", Search)
    jobs = JobManager()
    jid = jobs.submit(_tiny_layout(), time_box=1.0, patterns=5, probe_limit=1.0, workers=1)
    for _ in range(200):
        if jobs.is_done(jid):
            break
        time.sleep(0.01)
    assert jobs.snapshot(jid)["trace"]["road_layouts"] == 3
