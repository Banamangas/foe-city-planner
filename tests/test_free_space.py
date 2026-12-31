"""Grouping the free squares with the roads fixed (foeopt/free_space.py)."""
import json
import time

import pytest

from foeopt.free_space import (
    Packed, _Attempt, _City, _targets, free_cells, free_rank, gather_free_space, largest_area, largest_rect, rect_rank, wasted_cells,
)
from foeopt.legality import chain_links, check
from foeopt.model import Building, Footprint, Layout, Region
from webapp.collector import layout_from_dict, layout_to_dict
from webapp.runner import (
    PACKING_RESULTS, JobBusy, JobManager, packing_seconds, packing_sources, worth_showing,
)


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


def test_wasted_cells_are_singles_and_rows_one_high():
    single, row, column = {(0, 0)}, {(x, 5) for x in range(4)}, {(9, y) for y in range(3)}
    block = {(x, y) for x in (20, 21) for y in (0, 1)}
    assert wasted_cells(single | row | column | block) == single | row
    # A row sticking out of a block is wasted; the block itself is not.
    assert wasted_cells(block | {(22, 0), (23, 0)}) == {(22, 0), (23, 0)}


def test_a_wasted_square_cancels_one_square_of_the_big_area():
    assert free_rank((6, 6), 0) > free_rank((8, 5), 10) > free_rank((6, 5), 1)
    assert free_rank((3, 3), 9) > free_rank((31, 1), 0)


def test_packs_several_layouts_and_reports_every_step():
    city = _scattered()
    other = Layout(city.region, city.buildings, city.townhall, {**city.roads, (0, 8): 1})
    steps = []
    out = gather_free_space([city, other], seconds=3, threads=2, targets=2,
                            on_step=lambda n, a: steps.append((n, a.source, a.step)))
    assert {p.source for p in out} <= {0, 1} and out
    for p in out:
        assert p.layout.roads == (city, other)[p.source].roads
        assert len(wasted_cells(free_cells(p.layout))) == p.wasted
    assert out == sorted(out, key=lambda p: p.rank, reverse=True)
    assert {source for _, source, _ in steps} == {0, 1}


def test_an_attempt_never_shows_the_same_layout_twice_for_one_aim():
    # Shapes only: which of two same-size buildings stands where does not count.
    city = _City(_scattered())
    a = _Attempt(city, _targets(city, 1)[0], 0)
    shown, before = {}, a.rank

    def note(at):
        shapes = shown.setdefault(len(at.aimed), [])
        shapes.append(frozenset((k[:2], p) for k, p in zip(city.keys, at.pos)))
        assert len(set(shapes)) == len(shapes)

    a.run(time.monotonic() + 2, lambda: False, note)
    assert shown and a.rank > before
    assert a.rank == a._see(city.free(a.best))


def test_a_stuck_attempt_aims_at_bigger_rectangles_once_each():
    city = _City(_scattered())
    a = _Attempt(city, _targets(city, 1)[0], 0)
    start = rect_rank(*largest_rect(a.free))
    seen = []
    for _ in range(20):
        if not a._aim():
            continue
        rect = set(a.near)
        assert rect <= city.open and len(rect) <= len(a.free)
        assert rect_rank(*largest_rect(rect)) > start
        assert all((a.far[c] == 0) == (c in rect) for c in city.open)
        assert rect not in seen
        seen.append(rect)
    assert seen


def test_layout_survives_the_trip_through_the_browser():
    city = _scattered()
    data = json.loads(json.dumps(layout_to_dict(city)))
    again = layout_from_dict(data, city)
    assert again.roads == city.roads and again.buildings == city.buildings
    assert again.townhall == city.townhall
    gone = {**data, "buildings": {k: v for k, v in data["buildings"].items() if k != "30"}}
    for bad in (None, [], {}, {**data, "roads": [[0, 0]]}, {**data, "roads": [[0, 0, 3]]},
                {**data, "roads": [[0.5, 0, 1]]}, {**data, "buildings": {"x": [0, 0, 1, 1]}}, gone):
        with pytest.raises(ValueError):
            layout_from_dict(bad, city)


def test_repack_job_shows_its_attempts_and_returns_better_layouts():
    city = _scattered()
    jobs = JobManager()
    jid = jobs.submit_repack(city, city, seconds=2, threads=2, k=12)
    with pytest.raises(JobBusy):
        jobs.submit_repack(city, city, seconds=2, threads=2)
    seen, shown = {}, []
    while not jobs.is_done(jid):
        shown += jobs.changed_attempts(jid, seen)
        time.sleep(0.02)
    assert jobs.snapshot(jid)["trace"]["packing_layouts"] > 0
    assert shown and all(len(a["buildings"]) == len(city.buildings) for a in shown)
    assert all({(x, y): lvl for x, y, lvl in a["roads"]} == city.roads for a in shown)
    assert len(jobs.changed_attempts(jid, {})) == len(seen)     # a new viewer sees them all
    for a in shown:
        free = free_cells(layout_from_dict(a, city))
        assert a["free_rect"] == list(largest_rect(free))
        assert a["wasted_cells"] == len(wasted_cells(free))
        assert a["free_area"] == largest_area(free)
    res = jobs.result(jid)
    assert res["before"]["free_rect"] == list(largest_rect(free_cells(city)))
    assert 1 <= len(res["layouts"]) <= 3
    for e in res["layouts"]:
        assert e["packed"] and e["k"] == 12 and e["achieved"] == len(city.roads)


def test_stopping_a_repack_keeps_what_it_found():
    city = _scattered()
    jobs = JobManager()
    jid = jobs.submit_repack(city, city, seconds=60, threads=2)
    while not jobs.changed_attempts(jid, {}) and not jobs.is_done(jid):
        time.sleep(0.02)
    time.sleep(0.5)
    jobs.stop(jid)
    t = time.monotonic()
    while not jobs.is_done(jid):
        time.sleep(0.02)
        assert time.monotonic() - t < 5
    assert jobs.status(jid)["state"] == "done" and jobs.result(jid)["layouts"]


def test_packing_sources_take_each_road_count_in_turn():
    city = _scattered()
    tidy = gather_free_space(city, seconds=2, threads=2)[0].layout
    more = Layout(city.region, city.buildings, city.townhall, {**city.roads, (0, 8): 1})
    leaders = [(more, 13), (city, 12), (tidy, 11)]
    assert packing_sources(leaders, 1) == [(tidy, 11)]
    assert packing_sources(leaders, 5) == [(tidy, 11), (more, 13), (city, 12)]


def test_more_roads_must_buy_better_free_space():
    city = _scattered()

    def packed(extra, side):
        roads = {**city.roads, **{(20 + i, 0): 1 for i in range(extra)}}
        lay = Layout(city.region, city.buildings, city.townhall, roads)
        return Packed(lay, (side, side), 0, side * side)
    a, b, worse, better, equal = packed(0, 5), packed(0, 6), packed(1, 6), packed(2, 8), packed(3, 8)
    assert worth_showing([a, equal, worse, better, b], 12) == [b, a, better]
    assert len(worth_showing([packed(0, n) for n in range(3, 12)], 12)) == PACKING_RESULTS


@pytest.mark.parametrize("width", [1, 3])
def test_cleanup_when_the_kept_row_is_all_the_free_space(width):
    th = _b(1, 0, 0, 2, 2, th=True)
    house = _b(2, 2, 0, 2, 2)
    region = Region(frozenset(th.footprint.cells() | house.footprint.cells()
                              | {(x, 2) for x in range(width)}))
    a = _Attempt(_City(Layout(region, [th, house], th, {})), (0, 2), 0)
    a.clean(time.monotonic() + 1, lambda: False)
    assert a.step == 0


def test_stopped_before_packing_never_starts_workers(monkeypatch):
    import foeopt.free_space as fs
    monkeypatch.setattr(fs, "_Crew", lambda *args: pytest.fail("unexpected worker pool"))
    assert not gather_free_space(_scattered(), seconds=10, should_stop=lambda: True)


def test_packing_limits_workers_to_actual_sources_and_machine(monkeypatch):
    import foeopt.free_space as fs
    sizes = []

    def pool(n, *_):
        sizes.append(n)
        raise RuntimeError("size recorded")

    monkeypatch.setattr(fs, "_Crew", pool)
    for targets in ([2, 2, 2, 2], [4096]):
        with pytest.raises(RuntimeError, match="size recorded"):
            gather_free_space(_scattered(), seconds=10, threads=4096, targets=targets)
    assert sizes[0] <= 2 and sizes[1] <= 6


def test_unimproved_cheaper_layout_counts_in_road_tradeoff():
    city = _scattered()
    improved = Packed(city, (4, 4), 0, 16)
    assert worth_showing([improved], 11, {11: free_rank((4, 4), 0, 17)}) == []
    assert worth_showing([improved], 11, {11: free_rank((4, 4), 0, 15)}) == [improved]


def test_packing_count_unites_worker_reports_across_rounds():
    import queue
    from foeopt.free_space import _Crew

    counts = []
    crew = _Crew(2, lambda: False, None, 100, counts.append)
    crew.steps = queue.SimpleQueue()
    for shape in [42, 42, 43, 42]:
        crew.steps.put((0, shape))
        crew._report()
    assert counts == [1, 2]
