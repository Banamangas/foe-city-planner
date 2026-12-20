"""Full-lane networks (foeopt/full_lanes.py): the lane direction and spacing follow
the buildings, every network is one connected road system touching the town hall,
and a network that fits gives a legal layout with every decoration placed."""
from __future__ import annotations

import random
import time

import pytest

from foeopt import full_lanes as fl
from foeopt.legality import check
from foeopt.model import Building, Footprint, Layout, Region
from foeopt.roads_first import RoadsFirstSearch, th_anchor_candidates


def _b(eid, w, l, *, needs=True):
    return Building(eid, f"c{eid}", "g", Footprint(0, 0, w, l), needs, 1, False,
                    None, None, f"b{eid}")


def _city(w=30, h=24, mix=(((2, 3), 30), ((3, 3), 20)), decorations=(((2, 2), 4),)):
    cells = frozenset((x, y) for x in range(w) for y in range(h))
    th = Building(1, "c1", "main_building", Footprint(0, 0, 4, 4), False, 1, True,
                  None, None, "th")
    blds, eid = [th], 10
    for (bw, bl), n in mix:
        for _ in range(n):
            blds.append(_b(eid, bw, bl)); eid += 1
    for (bw, bl), n in decorations:
        for _ in range(n):
            blds.append(_b(eid, bw, bl, needs=False)); eid += 1
    return Layout(Region(cells), blds, th, {})


def test_direction_follows_the_buildings():
    # 2 wide x 3 tall: horizontal lanes give 3-deep rows and 2-tile frontage
    assert fl.directions(_city().road_needing()) == [(True, 7)]
    # the same buildings lying down (3 wide x 2 tall... and 3x3s) favour vertical lanes
    lay = _city(mix=(((3, 2), 30), ((3, 3), 20)))
    assert fl.directions(lay.road_needing()) == [(False, 7)]
    # square buildings only: both directions, same spacing
    lay = _city(mix=(((3, 3), 40),))
    assert sorted(fl.directions(lay.road_needing())) == [(False, 7), (True, 7)]


def _connected_to_th(pat):
    roads = set(pat.roads)
    border = pat.th.border_cells()
    todo = [c for c in roads if c in border]
    seen = set(todo)
    while todo:
        x, y = todo.pop()
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if n in roads and n not in seen:
                seen.add(n)
                todo.append(n)
    return seen == roads


def test_networks_are_lanes_joined_to_the_town_hall():
    lay = _city()
    region = set(lay.region.cells)
    pats = fl.generate(lay, 12, random.Random(0))
    assert len(pats) >= 6
    for p in pats:
        assert p.roads <= region
        assert not (p.roads & p.th.cells())
        assert _connected_to_th(p)
        # horizontal lanes every 7 rows: no lane on the city's top or bottom edge
        lane_rows = {y for (x, y) in p.roads if (x + 1, y) in p.roads and (x - 1, y) in p.roads}
        assert lane_rows and all((y - p.params["phase"]) % 7 == 0 for y in lane_rows)
        assert 0 not in lane_rows and 23 not in lane_rows


def test_generation_is_deterministic():
    lay = _city()
    a = [p.roads for p in fl.generate(lay, 6, random.Random(3))]
    b = [p.roads for p in fl.generate(lay, 6, random.Random(3))]
    assert a == b


@pytest.mark.slow
def test_a_fitting_network_gives_a_legal_layout():
    lay = _city()
    ok = None
    for p in fl.generate(lay, 20, random.Random(0)):
        row = fl.try_network(lay, p, 2, time.time() + 60)
        if row["status"] == "OK":
            ok = row
            break
    assert ok is not None, "no full-lane network fitted the lane city"
    assert check(ok["layout"], lay, military="connect").status == "valid"
    placed = {b.entity_id for b in ok["layout"].buildings}
    assert placed == {b.entity_id for b in lay.buildings}


@pytest.mark.slow
def test_fallback_runs_only_when_the_walk_finds_nothing(monkeypatch):
    import foeopt.roads_first as rf
    lay = _city()
    # the walk's own networks never fit here: no network at all
    monkeypatch.setattr(rf, "generate_nonuniform_patterns", lambda *a, **k: [])
    found = []
    res = RoadsFirstSearch(lay, time_box=60, workers=1, probe_workers=2,
                           pattern_family="nonuniform", probe_model="position",
                           relaxed_probe=True, full_lanes=True,
                           ).run(on_improvement=lambda L, k, n: found.append(n))
    info = res["full_lanes"]
    assert info is not None and info["networks"] >= 1
    assert info["layouts"] >= 1 and found and min(found) <= info["best"]


def test_no_fallback_when_off():
    import foeopt.roads_first as rf
    lay = _city(w=16, h=14, mix=(((2, 3), 6),), decorations=())
    res = RoadsFirstSearch(lay, time_box=3, workers=1, probe_workers=1).run()
    assert res.get("full_lanes") is None


def test_option_is_offered_and_in_the_best_preset():
    from webapp.params import BEST_PRESET, OPTION_SPECS
    spec = next(s for s in OPTION_SPECS if s["name"] == "full_lanes")
    assert spec["default"] is False and spec["type"] == "bool"
    assert BEST_PRESET["full_lanes"] is True
