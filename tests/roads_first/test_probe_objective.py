"""S6 (2026-12-17): probe_objective="area" -- the position probe as "place as much
area as possible", SAT only when everything is placed."""
import random

import pytest

import foeopt.roads_first as rf
from foeopt.legality import check
from foeopt.model import Building, Footprint, Layout, Region
from foeopt.roads_first import (
    Pattern,
    generate_patterns,
    lane_tiles_of,
    prefilter,
    probe,
    validate,
)

pytest.importorskip("ortools")


def _b(eid, w, l, needs=True, th=False, level=1, x=0, y=0):
    return Building(eid, f"c{eid}", "main_building" if th else "g",
                    Footprint(x, y, w, l), needs, level, th, None, None, f"b{eid}")


def _legal(pat, region, consumers, pos):
    cells = []
    for b in consumers:
        x, y, w, l = pos[b.entity_id]
        assert (w, l) == (b.footprint.width, b.footprint.length)
        fp = Footprint(x, y, w, l)
        assert fp.cells() <= region
        assert not (fp.cells() & (set(pat.roads) | pat.th.cells()))
        assert fp.border_cells() & pat.roads
        cells += list(fp.cells())
    assert len(cells) == len(set(cells))


def test_area_objective_agrees_with_the_feasibility_probe_on_random_instances():
    """Same constraints, relaxed counts + objective: wherever both decide, the
    verdict must match, and every area SAT must place every building legally."""
    rng = random.Random(11)
    decided = agree = sat = 0
    for trial in range(60):
        side = rng.randint(7, 10)
        region = {(x, y) for x in range(side) for y in range(side)}
        sizes = [rng.choice([(1, 1), (2, 2), (2, 1), (1, 2), (2, 3), (3, 3)])
                 for _ in range(rng.randint(3, 10))]
        consumers = [_b(10 + i, w, l) for i, (w, l) in enumerate(sizes)]
        pats = generate_patterns(region, 2, 2, rng.randint(4, 10), random.Random(trial), 10)
        pats = [p for p in pats if prefilter(p, region, consumers) is None]
        if not pats:
            continue
        pat = pats[0]
        s0, _ = probe(pat, region, consumers, probe_limit=5.0, model="position")
        s1, p1 = probe(pat, region, consumers, probe_limit=5.0, model="position",
                       objective="area")
        if s1 == "SAT":
            sat += 1
            assert set(p1) == {b.entity_id for b in consumers}
            _legal(pat, region, consumers, p1)
        if s0 != "UNKNOWN" and s1 != "UNKNOWN":
            decided += 1
            agree += (s0 == s1)
    assert decided >= 30 and sat >= 5
    assert agree == decided


def test_area_objective_reports_the_bound_and_placed_area():
    # 4x3 region, TH 2x2 at (0,0), roads (2,1),(3,1): three road-touching spots
    # for a 2x1, at most two of them disjoint -> three 2x1s cannot all fit.
    region = {(x, y) for x in range(4) for y in range(3)}
    pat = Pattern(th=Footprint(0, 0, 2, 2), roads=frozenset({(2, 1), (3, 1)}), params={})
    consumers = [_b(10 + i, 2, 1) for i in range(3)]
    diag = {}
    st, pos = probe(pat, region, consumers, probe_limit=5.0, model="position",
                    objective="area", diag=diag)
    assert st == "UNSAT" and pos is None
    assert diag["area_total"] == 6 and diag["bound"] <= 4
    assert probe(pat, region, consumers[:2], probe_limit=5.0, model="position",
                 objective="area")[0] == "SAT"


def test_area_objective_keeps_the_two_lane_tile():
    region = frozenset((x, y) for x in range(14) for y in range(10))
    th = _b(1, 4, 4, needs=False, th=True, x=0, y=3)
    mil = _b(2, 3, 3, level=2)
    c1, c2 = _b(3, 2, 2), _b(4, 2, 2)
    lay = Layout(Region(region), [th, mil, c1, c2], th, {})
    pat = Pattern(th=th.footprint, roads=frozenset((x, 7) for x in range(12)), params={})
    st, pos = probe(pat, set(region), lay.road_needing(), probe_limit=10, model="position",
                    objective="area")
    assert st == "SAT"
    assert len(lane_tiles_of(pos)) == 1
    vst, out, _ = validate(lay, pat, pos)
    assert vst == "OK"
    assert check(out, lay).status == "valid"


def test_unknown_objective_is_rejected():
    region = {(x, y) for x in range(6) for y in range(6)}
    pat = Pattern(th=Footprint(0, 0, 2, 2), roads=frozenset({(2, 0)}), params={})
    with pytest.raises(ValueError):
        probe(pat, region, [_b(10, 1, 1)], probe_limit=1.0, model="position",
              objective="volume")


def _tiny_layout():
    region = frozenset((x, y) for x in range(12) for y in range(5))
    th = _b(1, 2, 2, needs=False, th=True, x=0, y=1)
    return Layout(Region(region), [th, _b(10, 1, 1), _b(11, 1, 1)], th, {})


def test_search_validates_probe_objective():
    lay = _tiny_layout()
    with pytest.raises(ValueError):
        rf.RoadsFirstSearch(lay, time_box=5, probe_objective="volume")
    with pytest.raises(ValueError):
        rf.RoadsFirstSearch(lay, time_box=5, probe_model="item", probe_objective="area")


def test_search_threads_probe_objective_to_params_and_workers(monkeypatch):
    captured = {}

    def fake_level(layout, region, consumers, k, rng, params, log, pool=None, **kw):
        captured["p"] = getattr(params, "probe_objective", None)
        return ("INFEASIBLE", None)

    real_pool = rf.multiprocessing.Pool

    def spy_pool(n, initializer=None, initargs=()):
        captured["init"] = initargs
        return real_pool(n, initializer=initializer, initargs=initargs)

    monkeypatch.setattr(rf, "_probe_level", fake_level)
    monkeypatch.setattr(rf.multiprocessing, "Pool", spy_pool)
    rf.RoadsFirstSearch(_tiny_layout(), time_box=5, workers=2, k_start=5,
                        probe_objective="area").run()
    assert captured["p"] == "area"
    assert captured["init"][-1] == "area"


def test_run_probe_seq_forwards_the_objective(monkeypatch):
    seen = []

    def fake_probe(*a, **kw):
        seen.append(kw.get("objective", "none"))
        return ("UNSAT", None)

    monkeypatch.setattr(rf, "probe", fake_probe)
    for name in [n for n in vars(rf) if n.startswith("_WORKER_")]:
        monkeypatch.setattr(rf, name, getattr(rf, name))   # restored after the test
    lay = _tiny_layout()
    pat = Pattern(th=lay.townhall.footprint, roads=frozenset((x, 2) for x in range(2, 12)),
                  params={})
    base = (pat, 3, lay, 30.0, 1, False, None, False, None, 0.0, 0.0, None, "position",
            False, False)
    rf._run_probe_seq(base)
    rf._run_probe_seq(base + ("area",))
    assert seen == ["none", "area"]
    assert rf._WORKER_PROBE_OBJECTIVE == "none"     # reset after the call
