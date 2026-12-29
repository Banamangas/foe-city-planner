"""Grouping the free squares with the roads fixed (foeopt/free_space.py)."""
import time

import pytest

from foeopt.free_space import free_cells, gather_free_space, largest_area, largest_rect, rect_rank
from foeopt.legality import chain_links, check
from foeopt.model import Building, Footprint, Layout, Region
from webapp.runner import JobManager, packing_seconds


def _b(eid, x, y, w, l, *, needs=False, level=1, th=False, chain=None, links=()):
    return Building(eid, f"c{eid}", "main_building" if th else "g", Footprint(x, y, w, l),
                    needs, level, th, None, chain, f"b{eid}", link_positions=links)


def _scattered(extra=()):
    """12x9: TH top left, one road along row 3, houses on it, and decorations
    below with a hole between each pair, so no free rectangle is 3 wide."""
    region = Region(frozenset((x, y) for x in range(12) for y in range(9)))
    th = _b(1, 0, 0, 3, 3, th=True)
    roads = {(x, 3): 1 for x in range(12)}
    houses = [_b(10 + i, 3 + 3 * i, 1, 2, 2, needs=True) for i in range(3)]
    decos = [_b(30 + i, 3 * (i % 4), 4 + 2 * (i // 4), 2, 2) for i in range(8)]
    return Layout(region, [th, *houses, *decos, *extra], th, roads)


@pytest.mark.parametrize("cells, want", [
    (set(), (0, 0)),
    ({(5, 5)}, (1, 1)),
    ({(x, 0) for x in range(31)} | {(x, y) for x in range(3) for y in range(5, 8)}, (3, 3)),
    ({(x, y) for x in range(4) for y in range(3)} - {(0, 0)}, (3, 3)),
])
def test_largest_rect_prefers_usable_shapes(cells, want):
    assert largest_rect(cells) == want


def test_largest_area_counts_side_by_side_cells_only():
    assert largest_area({(0, 0), (1, 1), (2, 1), (2, 2)}) == 3


def test_groups_the_holes_and_keeps_roads_and_needs():
    city = _scattered()
    before = largest_rect(free_cells(city))
    out = gather_free_space(city, seconds=2, threads=2)
    assert out
    for p in out:
        assert p.layout.roads == city.roads
        assert check(p.layout, city).status == "valid"
        assert len(free_cells(p.layout)) == len(free_cells(city))
        assert p.rect == largest_rect(free_cells(p.layout))
        assert p.rank > (*rect_rank(*before), largest_area(free_cells(city)))
    assert [p.rank for p in out] == sorted((p.rank for p in out), reverse=True)
    assert min(out[0].rect) >= 3 > min(before)


def test_a_linked_chain_moves_as_one_block():
    head = _b(50, 11, 4, 1, 1, chain="k", links=((0, 1, 0, 1),))
    tail = _b(51, 11, 5, 1, 1, chain="k")
    city = _scattered((head, tail))
    assert chain_links(city) == {(50, 51)}
    for p in gather_free_space(city, seconds=1.5, threads=2):
        assert chain_links(p.layout) == {(50, 51)}
        assert check(p.layout, city).status == "valid"


def test_two_lane_buildings_keep_their_two_lane_road():
    region = Region(frozenset((x, y) for x in range(12) for y in range(8)))
    th = _b(1, 0, 0, 2, 2, th=True)
    roads = {(x, y): 2 for x in (2, 3) for y in (0, 1)} | {(x, 2): 1 for x in range(2, 12)}
    barracks = _b(2, 4, 0, 2, 2, needs=True, level=2)
    decos = [_b(10 + i, 1 + 3 * i, 4, 2, 2) for i in range(3)]
    city = Layout(region, [th, barracks, *decos], th, roads)
    assert check(city, city).status == "valid"
    for p in gather_free_space(city, seconds=1, threads=1):
        assert check(p.layout, city).status == "valid"


def test_nothing_to_gain_and_stop():
    city = _scattered()
    full = Layout(Region(frozenset(city.occupied_cells() | set(city.roads))),
                  city.buildings, city.townhall, city.roads)
    assert gather_free_space(full, seconds=5) == []
    assert gather_free_space(city, seconds=0) == []
    t = time.monotonic()
    assert gather_free_space(city, seconds=30, threads=2, should_stop=lambda: True) == []
    assert time.monotonic() - t < 3


@pytest.mark.parametrize("args, want", [
    ((15, 0, 300, 17), 15),       # fits in what the search left
    ((15, 0, 300, 8), 8),         # the search used more: stay inside the box
    ((15, 0, 300, -1), 0),        # no time left
    ((15, 0, 300, 2), 2),         # only two seconds left
    ((15, 60, 300, -1), 60),      # only the requested extra
    ((15, 60, 300, 17), 75),      # extra time comes on top
    ((15, 0, 120, 100), 0),       # a short run skips it
    ((15, 30, 120, 1), 30),       # unless the player asks
])
def test_packing_seconds(args, want):
    assert packing_seconds(*args) == want


def _run(monkeypatch, search, **opts):
    import webapp.runner as runner_mod
    monkeypatch.setattr(runner_mod, "RoadsFirstSearch", search)
    jobs = JobManager()
    jid = jobs.submit(_scattered(), time_box=1.0, workers=1, probe_workers=2, **opts)
    for _ in range(400):
        if jobs.is_done(jid):
            break
        time.sleep(0.05)
    assert jobs.is_done(jid)
    return jobs, jid


class _SeedOnly:
    """A search that only confirms the player's own city."""

    def __init__(self, layout, **kwargs):
        assert not any(k.startswith("packing") for k in kwargs)
        self.layout = layout

    def run(self, on_improvement=None, **_kw):
        on_improvement(self.layout, 12, len(self.layout.roads))
        return {"best_achieved": len(self.layout.roads)}


def test_a_run_publishes_packed_layouts_of_the_players_own_roads(monkeypatch):
    jobs, jid = _run(monkeypatch, _SeedOnly, packing_extra=2.0)
    res = jobs.result(jid)
    info = res["packing"]
    assert info["layouts"] == len(res["layouts"]) >= 1 and "error" not in info
    assert min(info["after"]) >= 3
    top = res["layouts"][0]
    assert top["packed"] and top["achieved"] == 12 and top["stats"]["free_rect"] == info["after"]
    assert [p[1] for p in jobs.status(jid)["trace"]["phases"]] == ["packing"]


def test_a_packing_failure_keeps_the_run(monkeypatch):
    import webapp.runner as runner_mod

    def broken(*_a, **_k):
        raise RuntimeError("boom")
    monkeypatch.setattr(runner_mod, "gather_free_space", broken)
    jobs, jid = _run(monkeypatch, _SeedOnly, packing_extra=1.0)
    assert jobs.status(jid)["state"] == "done"
    assert jobs.result(jid)["packing"]["error"] == "RuntimeError: boom"


def test_no_packing_by_default_or_without_a_layout(monkeypatch):
    class Nothing(_SeedOnly):
        def run(self, **_kw):
            return {"best_achieved": None}
    jobs, jid = _run(monkeypatch, _SeedOnly)
    assert "packing" not in jobs.result(jid)
    jobs, jid = _run(monkeypatch, Nothing, packing_extra=1.0)
    assert "packing" not in jobs.result(jid)


def test_options():
    from scripts.bench import search_kwargs
    from webapp.params import BEST_PRESET, DEFAULTS
    assert BEST_PRESET["packing"] == 15.0
    assert DEFAULTS["packing"] == DEFAULTS["packing_extra"] == 0.0
    assert not {"packing", "packing_extra"} & set(search_kwargs({}, 60))


def test_ranking_failure_keeps_completed_search(monkeypatch):
    import webapp.runner as runner

    def broken(_layout):
        raise RuntimeError("ranking failed")

    class CompletedSearch(_SeedOnly):
        def run(self, on_layout, **kwargs):
            city = self.layout
            moved = [*city.buildings[:-1], _b(37, 10, 6, 2, 2)]
            on_layout(Layout(city.region, moved, city.townhall, city.roads), 12, 12)
            return {"best_achieved": 12}

    monkeypatch.setattr(runner, "free_cells", broken)
    jobs, jid = _run(monkeypatch, CompletedSearch, packing_extra=1.0)
    assert jobs.status(jid)["state"] == "done"
    result = jobs.result(jid)
    assert result["best_achieved"] == 12
    assert len(result["layouts"]) == 1 and not result["layouts"][0].get("packed")
    assert result["packing"]["error"] == "RuntimeError: ranking failed"
    assert result["packing"]["layouts"] == 0
