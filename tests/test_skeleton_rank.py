"""foeopt.skeleton_rank: the fast tight-ratio scorer must equal the set-based
reference on every skeleton (it only changes the probe order, so a mismatch
would silently reorder the queue), and the app must pass it to the search only
when `skeleton_rank` is on."""
from __future__ import annotations

import random

import pytest

from foeopt.model import Building, Footprint, Layout, Region
from foeopt.roads_first import generate_nonuniform_patterns
from foeopt.skeleton_rank import make_tight_ratio_scorer, tight_ratio


def _b(eid, w, l, *, level=1, contact=None):
    return Building(eid, f"c{eid}", "g", Footprint(0, 0, w, l), True, level, False,
                    None, None, f"b{eid}", contact=contact)


def _city(composite=False):
    """24x24 with a notch and a hole, so fit masks are not trivial."""
    cells = {(x, y) for x in range(24) for y in range(24)}
    cells -= {(x, y) for x in range(18, 24) for y in range(5)}     # notch
    cells -= {(x, y) for x in range(5, 8) for y in range(15, 18)}     # hole
    th = Building(1, "c1", "main_building", Footprint(0, 0, 4, 4), False, 1, True,
                  None, None, "th")
    blds = [th]
    eid = 10
    for (w, l), n in (((3, 3), 6), ((2, 2), 10), ((4, 3), 3), ((3, 4), 2), ((1, 1), 4)):
        for _ in range(n):
            blds.append(_b(eid, w, l)); eid += 1
    blds.append(_b(eid, 2, 2, level=2)); eid += 1        # two-lane: not scored
    if composite:                                       # contact edge = bottom row
        blds.append(_b(eid, 4, 2, contact=frozenset({(0, 2), (1, 2)})))
    return Layout(Region(frozenset(cells)), blds, th, {})


@pytest.mark.parametrize("composite", [False, True])
def test_fast_scorer_equals_reference(composite):
    lay = _city(composite)
    score = make_tight_ratio_scorer(lay)
    region = set(lay.region.cells)
    n = 0
    for k, seed in ((30, 0), (45, 1), (60, 2)):
        pats = generate_nonuniform_patterns(region, 4, 4, k, random.Random(seed), 25,
                                            th_mode="full")
        for p in pats:
            assert score(p) == pytest.approx(tight_ratio(lay, p), abs=1e-12)
            n += 1
    assert n >= 30


def test_ranking_order_matches_reference():
    lay = _city()
    score = make_tight_ratio_scorer(lay)
    pats = generate_nonuniform_patterns(set(lay.region.cells), 4, 4, 40,
                                        random.Random(5), 30, th_mode="full")
    fast = sorted(range(len(pats)), key=lambda i: score(pats[i]), reverse=True)
    slow = sorted(range(len(pats)), key=lambda i: tight_ratio(lay, pats[i]), reverse=True)
    assert fast == slow
    assert len({round(score(p), 9) for p in pats}) > 1, "scores should discriminate"


def test_app_forwards_the_option(monkeypatch):
    from tests.test_optimize_options import _submit_and_capture
    assert _submit_and_capture(monkeypatch, time_box=0.1, skeleton_rank=True)["skeleton_rank"] is True
    assert _submit_and_capture(monkeypatch, time_box=0.1)["skeleton_rank"] is False


def test_search_builds_the_scorer_only_when_on():
    from foeopt.roads_first import RoadsFirstSearch
    lay = _city()
    assert RoadsFirstSearch(lay, time_box=1, skeleton_rank=True).scorer is not None
    assert RoadsFirstSearch(lay, time_box=1).scorer is None
    mine = lambda pat: 0.0
    assert RoadsFirstSearch(lay, time_box=1, scorer=mine, skeleton_rank=True).scorer is mine


def test_best_preset_turns_it_on():
    from webapp.params import BEST_PRESET, DEFAULTS
    assert DEFAULTS["skeleton_rank"] is False
    assert BEST_PRESET["skeleton_rank"] is True
