"""Two-lane buildings: a 2x2 tile touching the TH, chosen by the position model."""
import pytest

import foeopt.roads_first as rf
from foeopt.legality import check
from foeopt.model import Building, Footprint, Layout, Region
from foeopt.roads_first import Pattern, lane_tiles_of, minimize_needed, probe, validate
from foeopt.router import RouteError, route

pytest.importorskip("ortools")


def _b(eid, x, y, w, l, needs=True, level=1, th=False):
    return Building(eid, f"c{eid}", "main_building" if th else "g", Footprint(x, y, w, l),
                    needs, level, th, None, None, f"b{eid}")


def _city():
    """14x10 region, TH 4x4 at (0,3), a skeleton row along y=7 from the TH,
    one level-2 3x3 building and two ordinary 2x2 consumers."""
    region = frozenset((x, y) for x in range(14) for y in range(10))
    th = _b(1, 0, 3, 4, 4, needs=False, th=True)
    mil = _b(2, 0, 0, 3, 3, level=2)
    c1, c2 = _b(3, 0, 0, 2, 2), _b(4, 0, 0, 2, 2)
    lay = Layout(Region(region), [th, mil, c1, c2], th, {})
    roads = frozenset((x, 7) for x in range(0, 12))
    return lay, Pattern(th=th.footprint, roads=roads, params={})


def test_position_probe_places_a_tile_and_validate_keeps_it_two_lane():
    lay, pat = _city()
    region = set(lay.region.cells)
    st, pos = probe(pat, region, lay.road_needing(), probe_limit=10, model="position")
    assert st == "SAT"
    tiles = lane_tiles_of(pos)
    assert len(tiles) == 1
    vst, out, n = validate(lay, pat, pos)
    assert vst == "OK", vst
    rep = check(out, lay)
    assert rep.status == "valid", rep.violations
    tx, ty = tiles[0]
    assert all(out.roads[(tx + dx, ty + dy)] == 2 for dx in (0, 1) for dy in (0, 1))


def test_objective_model_also_keeps_the_tile():
    lay, pat = _city()
    region = set(lay.region.cells)
    st, pos = probe(pat, region, lay.road_needing(), probe_limit=10, model="position")
    opos = minimize_needed(pat, region, lay.road_needing(), pos, limit=10, model="position")
    assert opos is not None and len(lane_tiles_of(opos)) == 1
    vst, out, _ = validate(lay, pat, opos)
    assert vst == "OK" and check(out, lay).status == "valid"


def test_without_a_tile_validate_refuses_instead_of_faking_one():
    lay, pat = _city()
    pos = {2: (5, 4, 3, 3), 3: (0, 8, 2, 2), 4: (2, 8, 2, 2)}  # no lane2 entry
    vst, _, _ = validate(lay, pat, pos)
    assert vst == "ROUTE_FAIL"


def test_route_never_prunes_fixed_tiles_and_requires_one_for_level2():
    lay, _ = _city()
    th, mil = lay.buildings[0], lay.buildings[1]
    mil.footprint = Footprint(6, 3, 3, 3)
    lay2 = Layout(lay.region, [th, mil], th, {})
    tile = {(4, 4): 2, (5, 4): 2, (4, 5): 2, (5, 5): 2}
    roads = route(lay2, fixed=tile)
    assert all(roads[c] == 2 for c in tile)
    with pytest.raises(RouteError):
        route(lay2, fixed={})


def test_search_rejects_item_model_with_a_two_lane_building():
    lay, _ = _city()
    with pytest.raises(ValueError):
        rf.RoadsFirstSearch(lay, time_box=5, workers=1, probe_model="item")
    s = rf.RoadsFirstSearch(lay, time_box=5, workers=1, probe_model="item",
                            military="unconnected")
    assert not any(b.road_level >= 2 and b.needs_road for b in s.layout.buildings)


def test_exact_route_keeps_fixed_tiles():
    from foeopt.exact_router import exact_route
    lay, _ = _city()
    th, mil = lay.buildings[0], lay.buildings[1]
    mil.footprint = Footprint(6, 3, 3, 3)
    lay2 = Layout(lay.region, [th, mil], th, {})
    tile = {(4, 4): 2, (5, 4): 2, (4, 5): 2, (5, 5): 2}
    res = exact_route(lay2, time_limit=10, fixed=tile)
    assert res.optimal and res.count == 4 and all(res.roads[c] == 2 for c in tile)
    lay2.roads = res.roads
    assert check(lay2, lay2).status == "valid"


def _overlap_city():
    th = _b(1, 0, 2, 6, 2, needs=False, th=True)
    bs = [_b(2, 1, 0, 1, 1, level=2), _b(3, 5, 0, 1, 1, level=2)]
    region = Region(frozenset((x, y) for x in range(6) for y in range(4)))
    return Layout(region, [th, *bs], th, {}), Pattern(
        th.footprint, frozenset({(3, 0), (3, 1)}), {})


@pytest.mark.parametrize("soft", [False, True])
def test_two_tiles_cannot_share_even_a_skeleton_cell(soft):
    """Tile anchors (2,0) and (3,0) overlap *only* on the road skeleton.
    A pair that merely abuts at its edges must remain feasible."""
    from ortools.sat.python import cp_model

    lay, pat = _overlap_city()
    for x, allowed in ((2, False), (1, True)):
        m = cp_model.CpModel()
        needed = rf._needed_vars(m, pat) if soft else None
        _, lits, _ = rf._position_model(pat, set(lay.region.cells), lay.road_needing(),
                                        needed=needed, m=m, soft=soft)
        anchors = dict(lits[rf.LANE_KEY])
        m.Add(anchors[x, 0] == 1)
        m.Add(anchors[3, 0] == 1)
        status = cp_model.CpSolver().Solve(m)
        assert status == (cp_model.OPTIMAL if allowed else cp_model.INFEASIBLE)


def test_validate_rejects_overlapping_tiles_in_a_saved_placement():
    lay, pat = _overlap_city()
    pos = {2: (1, 0, 1, 1), 3: (5, 0, 1, 1),
           "lane2:0": (2, 0, 2, 2), "lane2:1": (3, 0, 2, 2)}
    assert validate(lay, pat, pos) == ("INVALID", None, 0)


def test_cli_saves_levels_for_an_independent_check(monkeypatch, tmp_path):
    import json
    from scripts import exp_roads_first as cli
    from scripts.verify_layout_file import verify

    lay, _ = _overlap_city()
    lay.roads = {(x, y): 2 for x in (2, 3) for y in (0, 1)}
    lay.buildings[-1].footprint = Footprint(4, 0, 1, 1)
    assert check(lay, lay).ok

    def fake_run(self, on_improvement, **kwargs):
        on_improvement(lay, 4, 4)
        return {"results": {}}

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "load_layout", lambda filename: lay)
    monkeypatch.setattr(cli.RoadsFirstSearch, "run", fake_run)
    cli.main(["example.json"])
    rec = json.loads((tmp_path / "output/roads-first/best-k4-a4.json").read_text())
    assert verify(lay, rec)["ok"]
