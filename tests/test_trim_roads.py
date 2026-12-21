"""Small complete layouts for the local road-end pass. No player data."""
from copy import deepcopy
from dataclasses import replace
import random

import pytest

from foeopt import roads_first as rf
from foeopt.legality import check
from foeopt.model import Building, Footprint, Layout, Region
from foeopt.trim_roads import trim_roads


def _b(i, x, y, w=1, h=1, *, road=True, level=1, chain=None):
    return Building(i, f"c{i}", "main_building" if i == 1 else "g",
                    Footprint(x, y, w, h), road and i != 1, level, i == 1,
                    None, chain, "test")


def _layout(buildings, roads, extra=()):
    cells = set(roads) | set(extra)
    for b in buildings:
        cells.update(b.footprint.cells())
    return Layout(Region(frozenset(cells)), buildings, buildings[0], roads)


def _line():
    return _layout([_b(1, 0, 0), _b(2, 4, 0)], {(x, 0): 1 for x in (1, 2, 3)})


def test_move_onto_freed_tile_preserves_source_and_never_uses_a_hole():
    src = _line()
    original = deepcopy(src)
    out = trim_roads(src)
    assert src == original and check(out, src).ok
    assert out.roads == {(1, 0): 1}
    assert out.buildings[1].footprint == Footprint(2, 0, 1, 1)
    assert trim_roads(out) is out


@pytest.mark.parametrize("split", [False, True])
def test_one_swap_or_two_displaced_decorations(split):
    # A missing cell under the road prevents sliding the 1x2 consumer.
    decorations = ([_b(3, 1, 1, road=False), _b(4, 1, 2, road=False)]
                   if split else [_b(3, 1, 1, 1, 2, road=False)])
    src = _layout([_b(1, 0, 0), _b(2, 3, 0, 1, 2), *decorations],
                  {(1, 0): 1, (2, 0): 1})
    out = trim_roads(src)
    assert check(out, src).ok and len(out.roads) == 1
    assert out.buildings[1].footprint == Footprint(1, 1, 1, 2)
    assert trim_roads(src, off_road=frozenset({3})) is src


def test_a_failed_second_move_rolls_back_the_whole_deletion():
    src = _layout([_b(1, 0, 1), _b(2, 2, 0), _b(3, 2, 2)], {(1, 1): 1, (2, 1): 1})
    before = deepcopy(src)
    assert trim_roads(src) is src
    assert src == before


def test_chain_members_are_never_moved():
    head = _b(2, 4, 0, chain="a")
    head.link_positions = ((1, 0, 1, 0),)
    src = _layout([_b(1, 0, 0), head, _b(3, 5, 0, road=False, chain="a")],
                  {(x, 0): 1 for x in (1, 2, 3)})
    assert check(src, src).ok and trim_roads(src) is src


def test_level_two_tile_and_service_are_preserved():
    lane = {(x, y): 2 for x in (1, 2) for y in (0, 1)}
    src = _layout([_b(1, 0, 0), _b(2, 3, 1, level=2)], {**lane, (3, 0): 1})
    out = trim_roads(src)
    assert out.roads == lane and check(out, src).ok


def test_no_publish_on_cancellation_unknown_metadata_or_invalid_city():
    src = _line()
    assert trim_roads(src, should_stop=lambda: True) is src
    invalid = replace(src, roads={(1, 0): 1})
    assert trim_roads(invalid) is invalid
    src.catalog_known = False
    assert trim_roads(src) is src


def test_repeatable_on_irregular_networks_with_loops_and_many_consumers():
    rng = random.Random(142)
    for _ in range(60):
        roads = {(x, y): 1 for x in range(1, 12) for y in (2, 5)}
        roads.update({(x, y): 1 for x in (1, 7) for y in (3, 4)})
        bs = [_b(1, 0, 2)]
        for y in range(8):
            for x in range(12):
                if (x, y) in roads or (x, y) == (0, 2) or rng.random() < 0.3:
                    continue
                near = bool(Footprint(x, y, 1, 1).border_cells() & roads.keys())
                bs.append(_b(len(bs) + 1, x, y, road=near and rng.random() < 0.8))
        src = _layout(bs, roads)
        out = trim_roads(src)
        assert check(out, src).ok and out.roads.items() <= src.roads.items()
        assert trim_roads(src) == out


def test_search_offers_seed_then_strictly_better_trim_even_when_walk_fails(monkeypatch):
    monkeypatch.setattr(rf, "_probe_level", lambda *a, **k: ("INFEASIBLE", None))
    for enabled in (False, True):
        events = []
        search = rf.RoadsFirstSearch(_line(), time_box=4, workers=1, k_start=3,
                                     seed_input=True, trim_roads=enabled)
        res = search.run(on_improvement=lambda l, k, n: events.append(("best", n)),
                         on_layout=lambda l, k, n: events.append(("offer", n)))
        assert res["seed_input"]["roads"] == 3
        assert events == [("best", 3)] + ([("offer", 1), ("best", 1)] if enabled else [])
        assert res["best_achieved"] == (1 if enabled else 3)


def test_finish_trims_a_fresh_search_result_before_the_exact_router(monkeypatch):
    src = _line()

    def fake_level(*args, **kw):
        if args[3] == 3:
            kw["on_improvement"](src, 3, 3)
            return "FEASIBLE", 3
        return "INFEASIBLE", None

    seen = []
    monkeypatch.setattr(rf, "_probe_level", fake_level)
    monkeypatch.setattr(rf.RoadsFirstSearch, "_apply_exact_finish",
                        lambda self, latest, *a: seen.append(latest["achieved"]))
    search = rf.RoadsFirstSearch(src, time_box=10, workers=1, k_start=3,
                                 trim_roads=True, exact_finish=True)
    res = search.run()
    assert seen == [1] and res["best_achieved"] == 1
