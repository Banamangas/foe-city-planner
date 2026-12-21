import random

from foeopt.lns import find_corridor, lns_polish, rebuild_corridor, _partition
from foeopt.model import Building, Footprint, Layout, Region
from foeopt.router import route


def _b(eid, x, y, w, l, *, needs=True, th=False):
    return Building(eid, f"c{eid}", "main_building" if th else "g",
                    Footprint(x, y, w, l), needs_road=needs, road_level=1,
                    is_townhall=th, set_id=None, chain_id=None, name=f"b{eid}")


def _region(w, h):
    return Region(frozenset((x, y) for x in range(w) for y in range(h)))


def _comb_layout():
    """Deliberately wasteful: four 2x2 consumers in one column at x=4..5,
    served single-loaded by the road column x=3 (y=0..7). TH 2x2 at (0,0),
    roads: (2,0) links TH border to the column."""
    th = _b(1, 0, 0, 2, 2, needs=False, th=True)
    cons = [_b(10 + i, 4, 2 * i, 2, 2) for i in range(4)]
    roads = {(3, y): 1 for y in range(8)} | {(2, 0): 1}
    return Layout(_region(10, 11), [th, *cons], th, roads)


def test_find_corridor_locates_single_loaded_run():
    lay = _comb_layout()
    run, victims = find_corridor(lay, random.Random(0))
    assert set(run) <= set(lay.roads)
    assert len(run) >= 4                       # a real stretch, not one cell
    assert {b.entity_id for b in victims} <= {10, 11, 12, 13}
    assert victims                             # at least one adjacent consumer


def test_find_corridor_none_when_all_double_loaded():
    # road row y=1 double-loaded: consumers above and below every cell
    th = _b(1, 0, 0, 1, 1, needs=False, th=True)
    top = [_b(10 + i, 1 + i, 0, 1, 1) for i in range(4)]
    bot = [_b(20 + i, 1 + i, 2, 1, 1) for i in range(4)]
    roads = {(x, 1): 1 for x in range(5)}      # (0,1) borders the TH
    lay = Layout(_region(6, 3), [th, *top, *bot], th, roads)
    # every road cell has load 2 except (0,1) which is a TH-adjacent connector
    res = find_corridor(lay, random.Random(0), max_buildings=12)
    if res is not None:                        # only the load<=1 connector may qualify
        run, _ = res
        assert set(run) <= {(0, 1)}


def test_find_corridor_caps_victims():
    lay = _comb_layout()
    run, victims = find_corridor(lay, random.Random(0), max_buildings=2)
    assert len(victims) <= 2


def test_partition_is_exact():
    # frontages [4,3,3,2]: greedy-by-size gives sides {4,3}/{3,2} -> max 7;
    # the optimum is {4,2}/{3,3} -> max 6.
    mask = _partition([4, 3, 3, 2])
    side_a = sum(f for i, f in enumerate([4, 3, 3, 2]) if mask >> i & 1)
    assert max(side_a, 12 - side_a) == 6


def test_rebuild_comb_strictly_reduces_roads():
    lay = _comb_layout()
    baseline = len(route(lay))
    rng = random.Random(0)
    run, victims = find_corridor(lay, rng)
    cand = rebuild_corridor(lay, run, victims, rng)
    assert cand is not None
    assert len(cand.buildings) == len(lay.buildings)         # nobody lost
    assert len(cand.roads) < baseline                        # strict improvement


def test_rebuild_returns_none_when_nothing_fits():
    # freed area too small for any lane: single 1x1 victim in a 1-wide pocket
    th = _b(1, 0, 0, 1, 1, needs=False, th=True)
    c = _b(10, 2, 0, 1, 1)
    lay = Layout(Region(frozenset({(0, 0), (1, 0), (2, 0)})), [th, c], th, {(1, 0): 1})
    res = rebuild_corridor(lay, [(1, 0)], [c], random.Random(0))
    # the only re-placement is the original spot; None or an equal layout are both
    # acceptable — but never an invalid/worse claim of improvement
    if res is not None:
        assert len(res.roads) <= 1


def _lns_kwargs():
    return dict(repack_budget=2.0, anneal_budget=1.0, lns_budget=3.0, seed=0)


def test_lns_polish_never_worse_and_preserves_buildings():
    lay = _comb_layout()
    res = lns_polish(lay, **_lns_kwargs())
    assert res.final.unplaced == []
    assert len(res.final.layout.buildings) == len(lay.buildings)
    assert len(res.final.layout.roads) <= len(res.base_layout.roads)
    assert res.rounds >= res.accepted >= 0


def test_lns_polish_is_deterministic(monkeypatch):
    # Real time lets two runs with the same seed try different numbers of
    # moves. Advance both clocks by a fixed amount per budget check instead.
    from itertools import count
    from types import SimpleNamespace
    from foeopt import anneal, lns

    def replay():
        ticks = count()
        clock = SimpleNamespace(monotonic=lambda: next(ticks) / 1000)
        monkeypatch.setattr(lns, "time", clock)
        monkeypatch.setattr(anneal, "time", clock)
        return lns_polish(_comb_layout(), repack_budget=0.0, anneal_budget=0.0,
                          lns_budget=0.5, seed=0)

    a, b = replay(), replay()
    assert a.final.layout.roads == b.final.layout.roads
    assert a.final.layout.buildings == b.final.layout.buildings
    assert (a.rounds, a.accepted) == (b.rounds, b.accepted)
    assert a.rounds >= 1


def test_frontage_split_is_computed_only_once_per_repair(monkeypatch):
    from foeopt import lns

    calls = []

    def counted(frontages):
        calls.append(frontages)
        return _partition(frontages)

    monkeypatch.setattr(lns, "_partition", counted)
    lay = _comb_layout()
    rng = random.Random(0)
    run, victims = find_corridor(lay, rng)
    assert rebuild_corridor(lay, run, victims, rng) is not None
    assert len(calls) == 1


def test_partition_preserves_lowest_mask_on_ties():
    rng = random.Random(71)
    for n in range(13):
        for _ in range(6):
            values = [rng.randint(1, 8) for _ in range(n)]
            total = sum(values)

            def cost(mask):
                left = sum(v for i, v in enumerate(values) if mask & (1 << i))
                return max(left, total - left)

            assert _partition(values) == min(range(1 << n), key=cost)
