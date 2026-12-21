"""scheduler="queue" (backlog S1): persistent workers, one queue across levels,
cooperative cancel instead of pool.terminate(), same walk decisions."""
import multiprocessing
import threading
import time
from types import SimpleNamespace

import pytest

import foeopt.roads_first as mod
from foeopt.model import Building, Footprint, Layout, Region
from foeopt.profiling import Profile
from foeopt.work_queue import LevelQueue

from tests.roads_first import _queue_fakes as fakes


def _city():
    th = Building(1, "c1", "main_building", Footprint(0, 0, 2, 2),
                  False, 1, True, None, None, "TH")
    c1 = Building(10, "c10", "g", Footprint(0, 0, 2, 2), True, 1, False,
                  None, None, "a")
    region = Region(frozenset((x, y) for x in range(12) for y in range(12)))
    return Layout(region, [th, c1], th, {})


def _pattern(k, i, **params):
    return mod.Pattern(th=Footprint(0, 0, 2, 2), roads=frozenset({(0, i), (k, 0)}),
                       params={"k": k, "i": i, **params})


def _truth(k, i, n):
    """Feasible from k=40 up (two SATs per level, lower count for the slower
    one), refuted below."""
    if k >= 40 and i in (0, n - 1):
        return {"status": "SAT", "achieved": k - 1 - (i > 0), "dur": 0.05 + 0.15 * (i > 0)}
    return {"status": "UNSAT", "dur": 0.03 + 0.01 * (i % 3)}


def _fake_generation(monkeypatch, behaviour, n=6):
    monkeypatch.setattr(mod, "prefilter", lambda *a, **k: None)
    monkeypatch.setattr(mod, "generate_patterns",
                        lambda region, w, l, k, rng, count, **kw:
                        [_pattern(k, i, **behaviour(k, i, n)) for i in range(n)])


@pytest.fixture
def fake_tasks(monkeypatch):
    # Both schedulers look _run_probe up at dispatch time and pickle it by
    # reference, so the fake reaches the worker processes too.
    monkeypatch.setattr(mod, "_run_probe", fakes.fake_task)


def _search(scheduler, **kw):
    opts = dict(time_box=60, workers=3, probe_workers=1, k_start=48,
                th_anchors="coarse", probe_model="item", keep_chains=False,
                scheduler=scheduler)
    opts.update(kw)
    return mod.RoadsFirstSearch(_city(), **opts)


@pytest.mark.parametrize("concurrent", [1, 3])
def test_queue_reaches_the_same_walk_as_batch(monkeypatch, fake_tasks, concurrent):
    _fake_generation(monkeypatch, _truth)
    out = {}
    for sched in ("batch", "queue"):
        seen = []
        res = _search(sched, concurrent_levels=concurrent).run(
            on_improvement=lambda lay, k, a: seen.append(a))
        out[sched] = res
        assert seen == sorted(seen, reverse=True) and len(set(seen)) == len(seen)
    b, q = out["batch"], out["queue"]
    assert {k: v[0] for k, v in q["results"].items()} == \
        {k: v[0] for k, v in b["results"].items()}
    assert q["best_achieved"] == b["best_achieved"] == 38
    assert q["verdict"] == b["verdict"] == "DONE"
    assert q["lowest_feasible_k_probed"] == b["lowest_feasible_k_probed"] == 40
    # the rest of each FEASIBLE level is still booked: same final counts
    assert {k: v for k, v in q["results"].items()} == {k: v for k, v in b["results"].items()}
    info = q["profile"]["info"]["queue"]
    assert info["dispatched"] == info["tasks"] and info["cancelled"] == 0
    assert 0.0 <= q["profile"]["walk"]["idle_share"] <= 1.0


def test_queue_mode_never_builds_a_pool_nor_terminates(monkeypatch, fake_tasks):
    """Long tasks and a short box: every level runs out of slice/deadline. The
    batch path would terminate (and rebuild) its pool; the queue must not."""
    _fake_generation(monkeypatch, lambda k, i, n: {"status": "UNKNOWN", "dur": 2.5}, n=8)

    def no_pool(*a, **k):
        raise AssertionError("queue mode must not create a multiprocessing.Pool")

    monkeypatch.setattr(mod.multiprocessing, "Pool", no_pool)
    terminated = []
    real_terminate = multiprocessing.Process.terminate
    monkeypatch.setattr(multiprocessing.Process, "terminate",
                        lambda self: (terminated.append(self.pid), real_terminate(self)))
    box = 6.0
    t0 = time.monotonic()
    res = _search("queue", time_box=box, probe_limit=2.5, concurrent_levels=2).run()
    wall = time.monotonic() - t0
    assert wall <= box + 1.5, f"box overrun: {wall:.2f}s for a {box}s box"
    assert terminated == [], "a worker was terminated instead of stopping cooperatively"
    assert res["deadline_hit"] and not res["walk_complete"]
    assert any(st == "UNDERSAMPLED" for st, _ in res["results"].values())
    assert res["profile"]["info"]["queue"]["cancelled"] > 0


def _queue(layout, params, workers=2, task_fn=None, **kw):
    region = set(layout.region.cells)
    return LevelQueue(layout, region, layout.road_needing(), __import__("random").Random(0),
                      params, workers=workers, init_args=(layout, 1.0, 1),
                      task_fn=task_fn, **kw)


def _params(deadline_in, slice_in=None):
    now = time.monotonic()
    return SimpleNamespace(patterns=8, probe_limit=5.0, probe_workers=1,
                           deadline=now + deadline_in, th_anchors="coarse",
                           pattern_family="comb",
                           slice_deadline=None if slice_in is None else now + slice_in,
                           profile=Profile())


def test_slice_expiry_drops_queued_tasks_and_cuts_running_ones(monkeypatch):
    _fake_generation(monkeypatch, lambda k, i, n: {"status": "UNSAT", "dur": 3.0}, n=8)
    lay = _city()
    params = _params(60, slice_in=0.6)
    cov = {}
    q = _queue(lay, params, task_fn=fakes.fake_task, coverage=cov)
    try:
        t0 = time.monotonic()
        ans = q.levels([40])
        took = time.monotonic() - t0
    finally:
        q.close()
    assert ans[40] == ("UNDERSAMPLED", None), "cut work is not evidence"
    assert took < 0.6 + 1.5, f"level held the controller {took:.2f}s past its slice"
    assert cov[40]["probed"] == 0 and cov[40]["surviving"] == 8
    # the two running tasks are cut, the buffered one is cancelled on start,
    # the rest never leave the parent
    assert q.stats["cancelled"] >= 2 and q.stats["cancelled"] + q.stats["dropped"] == 8


def test_a_feasible_level_answers_at_once_and_books_the_rest_later(monkeypatch):
    def beh(k, i, n):
        if i == 0:
            return {"status": "SAT", "achieved": 10, "dur": 0.05}
        return {"status": "SAT", "achieved": 8, "dur": 0.8}
    _fake_generation(monkeypatch, beh, n=4)
    lay = _city()
    params = _params(60)
    updates, published = [], []
    q = _queue(lay, params, task_fn=fakes.fake_task,
               on_level_update=lambda k, a: updates.append((k, a)),
               on_improvement=lambda lay_, k, a: published.append(a))
    try:
        t0 = time.monotonic()
        ans = q.levels([40])
        took = time.monotonic() - t0
        q.drain(until=time.monotonic() + 10)
    finally:
        q.close()
    assert ans[40] == ("FEASIBLE", 10)
    assert took < 0.6, "a FEASIBLE level must not wait for its stragglers"
    assert updates == [(40, ("FEASIBLE", 8))]
    assert published == [10, 8]
    assert q.stats["late_results"] == 3


def test_stop_ends_real_solver_runs_cooperatively(monkeypatch):
    """End to end with real CP-SAT solves that would run for 120 s: a user stop
    must end them through stop_search(), well inside the close() grace, with no
    worker terminated."""
    pytest.importorskip("ortools")
    _fake_generation(monkeypatch, lambda k, i, n: {"dur": 0}, n=4)
    lay = _city()
    params = _params(300)
    t_stop = time.monotonic() + 1.5
    terminated = []
    real_terminate = multiprocessing.Process.terminate
    monkeypatch.setattr(multiprocessing.Process, "terminate",
                        lambda self: (terminated.append(self.pid), real_terminate(self)))
    q = _queue(lay, params, task_fn=fakes.solver_task,
               should_stop=lambda: time.monotonic() >= t_stop)
    try:
        t0 = time.monotonic()
        ans = q.levels([40])
        took = time.monotonic() - t0
    finally:
        q.close()
    closed = time.monotonic() - t0
    assert ans[40][0] == "UNDERSAMPLED"
    assert took < 4.0, f"stop took {took:.2f}s to reach the controller"
    assert closed < 6.0
    assert terminated == []
    assert q.stats["cancelled"] >= 2 and q.stats["cancelled"] + q.stats["dropped"] == 4


def test_stop_active_solvers_interrupts_a_solve_from_another_thread():
    pytest.importorskip("ortools")
    from ortools.sat.python import cp_model
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = 120
    threading.Timer(0.5, mod._stop_active_solvers).start()
    t0 = time.monotonic()
    with mod._cancellable(solver):
        st = solver.Solve(fakes.golomb(12))
    took = time.monotonic() - t0
    if st == cp_model.OPTIMAL:
        pytest.skip("the model was closed before the stop: inconclusive")
    assert took < 5.0
    assert not mod._ACTIVE_SOLVERS, "the registry must be empty after the solve"


def test_a_worker_exception_reaches_the_caller(monkeypatch):
    _fake_generation(monkeypatch, lambda k, i, n: {"status": "UNSAT", "dur": 0}, n=2)
    lay = _city()
    q = _queue(lay, _params(60), task_fn=fakes.failing_task)
    try:
        with pytest.raises(RuntimeError, match="boom from a worker"):
            q.levels([40])
    finally:
        q.close(abort=True)


def test_scheduler_is_validated():
    with pytest.raises(ValueError, match="scheduler"):
        mod.RoadsFirstSearch(_city(), time_box=5, scheduler="nope")
    import inspect
    assert inspect.signature(mod.RoadsFirstSearch.__init__).parameters[
        "scheduler"].default == "batch"


def test_run_probe_outside_a_queue_is_unchanged(monkeypatch):
    """No task context -> the probe gets the full probe limit and an UNKNOWN is
    reported as such (the batch path's behaviour)."""
    seen = {}

    def fake_probe(pattern, region, consumers, *, probe_limit, **kw):
        seen["limit"] = probe_limit
        return ("UNKNOWN", None)

    monkeypatch.setattr(mod, "probe", fake_probe)
    monkeypatch.setattr(mod, "_WORKER_LAYOUT", _city())
    monkeypatch.setattr(mod, "_WORKER_PROBE_LIMIT", 30.0)
    assert mod._TASK_CTX is None
    res = mod._run_probe((_pattern(40, 0), 40, 0, time.monotonic() + 1.0))
    assert res["status"] == "UNKNOWN" and seen["limit"] == 30.0


def test_run_probe_in_a_queue_clamps_and_cancels(monkeypatch):
    seen = {}

    def fake_probe(pattern, region, consumers, *, probe_limit, **kw):
        seen["limit"] = probe_limit
        return ("UNKNOWN", None)

    monkeypatch.setattr(mod, "probe", fake_probe)
    monkeypatch.setattr(mod, "_WORKER_LAYOUT", _city())
    monkeypatch.setattr(mod, "_WORKER_PROBE_LIMIT", 30.0)
    deadline = time.monotonic() + 5.0
    monkeypatch.setattr(mod, "_TASK_CTX", {"deadline": deadline, "stopped": lambda: False})
    res = mod._run_probe((_pattern(40, 0), 40, 0, deadline))
    assert seen["limit"] <= 5.0, "the probe must be clamped to the level deadline"
    assert res["status"] == "CANCELLED"
    # past the deadline the task is not even started
    monkeypatch.setattr(mod, "_TASK_CTX", {"deadline": time.monotonic() - 1,
                                           "stopped": lambda: False})
    seen.clear()
    res = mod._run_probe((_pattern(40, 0), 40, 0, deadline))
    assert res["status"] == "CANCELLED" and "limit" not in seen


# --- early_publish (backlog S3) ----------------------------------------------

def test_early_publish_needs_the_queue():
    with pytest.raises(ValueError, match="early_publish"):
        mod.RoadsFirstSearch(_city(), time_box=5, early_publish=True)
    mod.RoadsFirstSearch(_city(), time_box=5, scheduler="queue", early_publish=True)


def test_early_publish_shows_the_probe_layout_before_the_objective(monkeypatch):
    """The probe's layout (12) is published and answers the level at once; the
    objective's better layout (9) follows when that task finishes."""
    def beh(k, i, n):
        return {"status": "SAT", "achieved": 9, "early": 12, "dur": 0.02,
                "objective_dur": 1.0}
    _fake_generation(monkeypatch, beh, n=1)
    lay = _city()
    t0 = time.monotonic()
    published, updates = [], []
    q = _queue(lay, _params(60), task_fn=fakes.fake_task, early_publish=True,
               on_improvement=lambda lay_, k, a: published.append(
                   (a, round(time.monotonic() - t0, 2))),
               on_level_update=lambda k, a: updates.append(a))
    try:
        ans = q.levels([40])
        took = time.monotonic() - t0
        q.drain(until=time.monotonic() + 10)
    finally:
        q.close()
    assert ans[40] == ("FEASIBLE", 12)
    assert took < 0.8, "the level must answer on the probe layout, not after the objective"
    assert [a for a, _ in published] == [12, 9]
    assert published[0][1] < published[1][1]
    assert updates == [("FEASIBLE", 9)]
    assert q.stats["early_published"] == 1


def test_early_publish_off_publishes_only_the_final_layout(monkeypatch):
    def beh(k, i, n):
        return {"status": "SAT", "achieved": 9, "early": 12, "dur": 0.02,
                "objective_dur": 0.2}
    _fake_generation(monkeypatch, beh, n=1)
    published = []
    q = _queue(_city(), _params(60), task_fn=fakes.fake_task,
               on_improvement=lambda lay_, k, a: published.append(a))
    try:
        assert q.levels([40])[40] == ("FEASIBLE", 9)
    finally:
        q.close()
    assert published == [9] and q.stats["early_published"] == 0


def test_run_probe_publishes_the_validated_probe_layout_before_the_objective(monkeypatch):
    calls = []
    monkeypatch.setattr(mod, "probe",
                        lambda *a, **k: (calls.append("probe"), ("SAT", {1: 1}))[1])

    def fake_validate(layout, pat, pos, **kw):
        calls.append(("validate", pos))
        return ("OK", f"layout-{pos}", 20 if pos == {1: 1} else 15)

    def fake_minimize(*a, **k):
        calls.append("objective")
        return {2: 2}

    monkeypatch.setattr(mod, "validate", fake_validate)
    monkeypatch.setattr(mod, "minimize_needed", fake_minimize)
    monkeypatch.setattr(mod, "_WORKER_LAYOUT", _city())
    monkeypatch.setattr(mod, "_WORKER_PROBE_LIMIT", 30.0)
    monkeypatch.setattr(mod, "_WORKER_OBJECTIVE_LIMIT", 30.0)
    deadline = time.monotonic() + 60
    monkeypatch.setattr(mod, "_TASK_CTX", {
        "deadline": deadline, "stopped": lambda: False,
        "early": lambda ach, lay, pos: calls.append(("early", ach, lay))})
    res = mod._run_probe((_pattern(40, 0), 40, 0, deadline))
    assert calls == ["probe", ("validate", {1: 1}), ("early", 20, "layout-{1: 1}"),
                     "objective", ("validate", {2: 2})]
    assert res["status"] == "SAT" and res["achieved"] == 15


def _real_city(n=14):
    th = Building(1, "c1", "main_building", Footprint(5, 5, 3, 3), False, 1, True,
                  None, None, "TH")

    def b(eid, w, l, needs=True):
        return Building(eid, f"c{eid}", "g", Footprint(0, 0, w, l), needs, 1, False,
                        None, None, f"b{eid}")
    bs = ([th] + [b(10 + i, 2, 2) for i in range(10)] + [b(30 + i, 3, 3) for i in range(4)]
          + [b(50 + i, 1, 1, needs=False) for i in range(4)])
    return Layout(Region(frozenset((x, y) for x in range(n) for y in range(n))), bs, th, {})


@pytest.mark.parametrize("early", [False, True])
def test_real_solver_run_publishes_only_legal_decreasing_layouts(early):
    """End to end with real CP-SAT: every published layout passes the game
    legality check, counts strictly decrease, and the walk equals batch's."""
    pytest.importorskip("ortools")
    from foeopt.legality import check
    lay = _real_city()
    kw = dict(time_box=30, workers=3, probe_workers=1, patterns=40, probe_limit=5,
              objective_limit=3, k_start=20, th_anchors="coarse", concurrent_levels=2,
              probe_model="position")
    runs = {}
    for sched in ("batch", "queue"):
        seen = []
        extra = {"scheduler": sched}
        if sched == "queue":
            extra["early_publish"] = early
        res = mod.RoadsFirstSearch(lay, **kw, **extra).run(
            on_improvement=lambda out, k, a: seen.append((a, out)))
        counts = [a for a, _ in seen]
        assert counts == sorted(counts, reverse=True) and len(set(counts)) == len(counts)
        for a, out in seen:
            assert check(out, lay).status == "valid"
            assert len(out.roads) == a
        runs[sched] = res
    assert {k: v[0] for k, v in runs["queue"]["results"].items()} == \
        {k: v[0] for k, v in runs["batch"]["results"].items()}
    assert runs["queue"]["best_achieved"] == runs["batch"]["best_achieved"]
    if early:
        assert runs["queue"]["profile"]["info"]["queue"]["early_published"] > 0


def test_queue_releases_probed_patterns_but_keeps_coverage(monkeypatch):
    import gc
    import weakref

    seen = []

    def patterns(region, w, l, k, rng, n, **kw):
        items = [_pattern(k, i, status="UNSAT", dur=0) for i in range(n)]
        seen.extend(weakref.ref(item) for item in items)
        return items

    monkeypatch.setattr(mod, "generate_patterns", patterns)
    monkeypatch.setattr(mod, "prefilter", lambda pat, *args: "filtered" if pat.params["i"] == 2 else None)
    cov = {}
    q = _queue(_city(), _params(30), task_fn=fakes.fake_task, coverage=cov)
    try:
        assert q.levels([40, 41]) == {40: ("INFEASIBLE", None), 41: ("INFEASIBLE", None)}
        assert cov == {k: {"generated": 8, "surviving": 7, "probed": 7} for k in (40, 41)}
        gc.collect()
        assert seen and not any(ref() is not None for ref in seen)
    finally:
        q.close()


def test_stop_during_scoring_does_not_dispatch_or_claim_infeasibility(monkeypatch):
    _fake_generation(monkeypatch, lambda *args: {"status": "UNSAT", "dur": 0}, n=60)
    scored = []

    def score(pat):
        scored.append(pat)
        return 0

    q = _queue(_city(), _params(30), task_fn=fakes.fake_task, scorer=score,
               should_stop=lambda: bool(scored))
    try:
        answers = q.levels([40, 41])
        assert all(pair == ("UNDERSAMPLED", None) for pair in answers.values())
        assert len(scored) < 60
        assert q.stats["dispatched"] == 0
    finally:
        q.close()


@pytest.mark.parametrize("family", ["comb", "lane", "nonuniform"])
def test_cut_generation_is_undersampled_before_any_probe(family, monkeypatch):
    lay = _city()
    params = _params(60)
    params.pattern_family = family
    params.slice_deadline = time.monotonic() - 0.1
    monkeypatch.setattr(mod, "_run_probe_seq", lambda *_: pytest.fail("late probe"))
    cov = {}
    answers = mod._probe_levels_batch(
        lay, set(lay.region.cells), lay.road_needing(), [20, 24],
        __import__("random").Random(0), params, lambda row: None, coverage=cov)
    assert answers == {k: ("UNDERSAMPLED", None) for k in (20, 24)}
    assert all(v["probed"] == 0 for v in cov.values())
