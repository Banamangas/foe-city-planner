"""Big-city fit: the relaxed position probe (`relaxed_probe`) must answer exactly
like the plain one wherever the plain one decides (it only changes how fast an
answer comes), and the spaced extra draws (`spacing_draws`) must add networks
without changing the usual ones."""
from __future__ import annotations

import random
from types import SimpleNamespace

import pytest

from foeopt.model import Building, Footprint, Layout, Region, contact_cells
from foeopt.roads_first import (NONUNIFORM_GAPS, _generate_levels, generate_nonuniform_patterns,
                                probe, spacing_gap, spacing_gaps)


def _b(eid, w, l, *, needs=True, level=1):
    return Building(eid, f"c{eid}", "g", Footprint(0, 0, w, l), needs, level, False,
                    None, None, f"b{eid}")


def _city(mix=(((3, 3), 8), ((2, 3), 4), ((2, 2), 4)), fillers=0, size=22):
    cells = {(x, y) for x in range(size) for y in range(size)}
    cells -= {(x, y) for x in range(size - 5, size) for y in range(4)}      # notch
    th = Building(1, "c1", "main_building", Footprint(0, 0, 4, 4), False, 1, True,
                  None, None, "th")
    blds, eid = [th], 10
    for (w, l), n in mix:
        for _ in range(n):
            blds.append(_b(eid, w, l)); eid += 1
    for _ in range(fillers):
        blds.append(_b(eid, 2, 2, needs=False)); eid += 1
    return Layout(Region(frozenset(cells)), blds, th, {})


def _patterns(lay, ks=(26, 34, 42), n=12):
    region = set(lay.region.cells)
    out = []
    for i, k in enumerate(ks):
        out += generate_nonuniform_patterns(region, 4, 4, k, random.Random(i), n, th_mode="full",
                                            gaps=(4, 7))
    return out


def _check_placement(lay, pat, pos):
    region = set(lay.region.cells)
    seen = set()
    for b in lay.road_needing():
        x, y, w, l = pos[b.entity_id]
        cells = Footprint(x, y, w, l).cells()
        assert cells <= region and not (cells & seen) and not (cells & pat.roads)
        assert not (cells & pat.th.cells())
        assert contact_cells(b, x, y) & pat.roads, "a road building must touch a road"
        seen |= cells


def test_relaxed_agrees_with_plain_probe():
    lay = _city()
    region, cons = set(lay.region.cells), lay.road_needing()
    pats = _patterns(lay)
    assert len(pats) >= 20
    decided = {"SAT": 0, "UNSAT": 0}
    for p in pats:
        plain, _ = probe(p, region, cons, probe_limit=10, model="position")
        diag = {}
        relaxed, pos = probe(p, region, cons, probe_limit=10, model="position", relaxed=True,
                             diag=diag)
        if plain != "UNKNOWN":
            assert relaxed == plain, (plain, relaxed, diag)
            decided[plain] += 1
        if relaxed == "SAT":
            _check_placement(lay, p, pos)
            assert diag["placed"] == diag["placed_total"] == len(cons)
        elif relaxed == "UNSAT" and "placed" in diag:
            assert diag["placed"] < diag["placed_total"]
    assert decided["SAT"] and decided["UNSAT"], decided


def test_relaxed_keeps_the_plain_question_when_decorations_are_in_the_model():
    lay = _city(fillers=4)
    region, cons = set(lay.region.cells), lay.road_needing()
    fill = [b for b in lay.buildings if not b.needs_road and not b.is_townhall]
    for p in _patterns(lay, ks=(34,), n=6):
        diag = {}
        st, _ = probe(p, region, cons, probe_limit=10, model="position", fillers=fill,
                      relaxed=True, diag=diag)
        assert "placed" not in diag
        assert st == probe(p, region, cons, probe_limit=10, model="position", fillers=fill)[0]


def test_spacing_gap_is_two_rows_of_the_most_common_short_side():
    assert spacing_gap(_city().road_needing()) == 7                     # 3x3 most common
    assert spacing_gap(_city(mix=(((2, 3), 9), ((3, 3), 5))).road_needing()) == 5
    assert spacing_gap(_city(mix=(((4, 5), 6), ((3, 3), 2))).road_needing()) == 9
    two_lane = [_b(2, 2, 2, level=2), _b(3, 3, 3)]
    assert spacing_gap(two_lane) == 7                                   # two-lane ignored


def test_spacing_gaps_follow_the_depth_each_branch_direction_sees():
    # square buildings: one gap, the same as spacing_gap (FR24/FR16/FR17/darkzig draw as before)
    cons = _city().road_needing()
    assert spacing_gaps(cons) == spacing_gap(cons) == 7
    # 4 wide x 5 tall: 5-deep rows along horizontal branches, 4-deep along vertical ones
    assert spacing_gaps(_city(mix=(((4, 5), 6), ((3, 3), 2))).road_needing()) == (11, 9)
    # 2 wide x 3 tall (gongu9): rows along horizontal branches are 3 deep, along vertical ones 2
    cons = _city(mix=(((2, 3), 9), ((3, 3), 5))).road_needing()
    assert spacing_gap(cons) == 5
    assert spacing_gaps(cons) == (7, 5)
    assert spacing_gaps([_b(2, 2, 2, level=2), _b(3, 2, 3)]) == (7, 5)  # two-lane ignored


def _branches_horizontal(p):
    return p.params["side"] in ("left", "right")      # trunk vertical


def test_vertical_gaps_apply_to_vertical_branches_only():
    lay = _city()
    region = set(lay.region.cells)
    pats = generate_nonuniform_patterns(region, 4, 4, 36, random.Random(3), 30, th_mode="full",
                                        gaps=(7, 7), vertical_gaps=(5, 5))
    assert {_branches_horizontal(p) for p in pats} == {True, False}
    for p in pats:
        assert p.params["gaps"] == ("7-7" if _branches_horizontal(p) else "5-5")
    # without vertical_gaps nothing changes
    a = generate_nonuniform_patterns(region, 4, 4, 36, random.Random(3), 15, th_mode="full",
                                     gaps=(4, 7))
    b = generate_nonuniform_patterns(region, 4, 4, 36, random.Random(3), 15, th_mode="full",
                                     gaps=(4, 7), vertical_gaps=None)
    assert [p.roads for p in a] == [p.roads for p in b]


def test_paired_extra_gap_spaces_each_direction():
    lay = _city()
    region = set(lay.region.cells)
    base = generate_nonuniform_patterns(region, 4, 4, 36, random.Random(3), 15, th_mode="full")
    both = generate_nonuniform_patterns(region, 4, 4, 36, random.Random(3), 15, th_mode="full",
                                        extra_gap=(7, 5))
    assert [p.roads for p in both[:len(base)]] == [p.roads for p in base]
    extra = both[len(base):]
    assert extra
    for p in extra:
        assert p.params["gaps"] == ("7-7" if _branches_horizontal(p) else "5-5")
    # an equal pair is the same as the single gap
    one = generate_nonuniform_patterns(region, 4, 4, 36, random.Random(3), 15, th_mode="full",
                                       extra_gap=7)
    pair = generate_nonuniform_patterns(region, 4, 4, 36, random.Random(3), 15, th_mode="full",
                                        extra_gap=(7, 7))
    assert [p.roads for p in one] == [p.roads for p in pair]


def test_extra_draws_leave_the_usual_ones_unchanged():
    lay = _city()
    region = set(lay.region.cells)
    plain = generate_nonuniform_patterns(region, 4, 4, 36, random.Random(3), 15, th_mode="full",
                                         gaps=(4, 7))
    same = generate_nonuniform_patterns(region, 4, 4, 36, random.Random(3), 15, th_mode="full",
                                        gaps=(4, 7), extra_gap=None)
    assert [p.roads for p in plain] == [p.roads for p in same]

    base = generate_nonuniform_patterns(region, 4, 4, 36, random.Random(3), 15, th_mode="full")
    both = generate_nonuniform_patterns(region, 4, 4, 36, random.Random(3), 15, th_mode="full",
                                        extra_gap=5)
    assert [p.roads for p in both[:len(base)]] == [p.roads for p in base]
    extra = both[len(base):]
    assert extra and all(p.params["gaps"] == "5-5" for p in extra)
    assert len({p.roads for p in both}) == len(both)
    # a non-default spacing is left alone
    custom = generate_nonuniform_patterns(region, 4, 4, 36, random.Random(3), 15, th_mode="full",
                                          gaps=(4, 7), extra_gap=5)
    assert [p.roads for p in custom] == [p.roads for p in plain]
    assert NONUNIFORM_GAPS != (4, 7)


@pytest.mark.parametrize("on", [False, True])
def test_levels_add_the_spaced_draws_only_when_on(on):
    lay = _city()
    params = SimpleNamespace(patterns=15, pattern_family="nonuniform", th_anchors="full",
                             spacing_draws=on)
    state = _generate_levels(lay, set(lay.region.cells), lay.road_needing(), [36],
                             random.Random(0), params, lambda row: None)
    gaps = {p.params["gaps"] for p in state[36]["pats"]}
    assert ("7-7" in gaps) is on


def test_levels_space_oblong_cities_by_direction():
    lay = _city(mix=(((2, 3), 9), ((3, 3), 5)))
    params = SimpleNamespace(patterns=30, pattern_family="nonuniform", th_anchors="full",
                             spacing_draws=True)
    state = _generate_levels(lay, set(lay.region.cells), lay.road_needing(), [36],
                             random.Random(0), params, lambda row: None)
    spaced = [p for p in state[36]["pats"] if p.params["gaps"] in ("7-7", "5-5")]
    assert spaced
    for p in spaced:
        assert p.params["gaps"] == ("7-7" if _branches_horizontal(p) else "5-5")


def test_app_forwards_the_options(monkeypatch):
    from tests.test_optimize_options import _submit_and_capture
    got = _submit_and_capture(monkeypatch, time_box=0.1, relaxed_probe=True, spacing_draws=True)
    assert got["relaxed_probe"] is True and got["spacing_draws"] is True
    got = _submit_and_capture(monkeypatch, time_box=0.1)
    assert got["relaxed_probe"] is False and got["spacing_draws"] is False


def test_best_preset_turns_them_on():
    from webapp.params import BEST_PRESET, DEFAULTS
    for name in ("relaxed_probe", "spacing_draws"):
        assert DEFAULTS[name] is False
        assert BEST_PRESET[name] is True
