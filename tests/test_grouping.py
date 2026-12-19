"""Grouping identical buildings (foeopt/grouping.py): same spots, same roads,
only which building stands where changes."""
from dataclasses import replace

from foeopt.grouping import group_same_type, grouping_score
from foeopt.legality import check
from foeopt.model import Building, Footprint, Layout, Region


def _b(eid, cid, x, y, w=1, l=1, needs=False, level=1, th=False, chain=None):
    return Building(eid, cid, "main_building" if th else "g",
                    Footprint(x, y, w, l), needs, level, th, None, chain, f"b{eid}")


REGION = Region(frozenset((x, y) for x in range(20) for y in range(20)))


def _row_city():
    """TH at (0,0); one row of 8 decorations at y=4 alternating two ids
    (A B A B ...), and a road along y=3 that none of them needs."""
    th = _b(1, "th", 0, 0, 2, 2, th=True)
    decos = [_b(10 + i, "A" if i % 2 == 0 else "B", i, 4) for i in range(8)]
    roads = {(2, y): 1 for y in range(4)}
    roads.update({(x, 3): 1 for x in range(8)})
    return Layout(REGION, [th, *decos], th, roads)


def _spots(layout):
    return sorted((b.footprint.x, b.footprint.y, b.footprint.width, b.footprint.length)
                  for b in layout.buildings)


def test_alternating_row_becomes_two_blocks():
    city = _row_city()
    out = group_same_type(city)
    assert _spots(out) == _spots(city)
    assert out.roads == city.roads
    row = "".join(b.cityentity_id for b in sorted(out.buildings, key=lambda b: b.footprint.x)
                  if not b.is_townhall)
    assert row in ("AAAABBBB", "BBBBAAAA")
    assert grouping_score(out)["contact"] == 6
    assert grouping_score(city)["contact"] == 0
    assert check(out, city).status == "valid"


def test_result_is_deterministic():
    city = _row_city()
    a, b = group_same_type(city), group_same_type(city)
    key = lambda L: sorted((x.entity_id, x.footprint.x, x.footprint.y) for x in L.buildings)
    assert key(a) == key(b)


def test_road_needer_never_loses_its_road():
    """Two 1x1 'R' buildings need a road; only spots x=0,1 at y=4 touch it.
    The other spots are taken by 'D' decorations that need none. Grouping may
    shuffle the decorations but never move an R off the road."""
    th = _b(1, "th", 0, 0, 2, 2, th=True)
    roads = {(0, 2): 1, (0, 3): 1, (1, 3): 1}
    bs = [th, _b(10, "R", 0, 4, needs=True), _b(11, "D", 1, 4),
          _b(12, "R", 2, 4, needs=True), _b(13, "D", 3, 4)]
    # R at x=2 is not on the road: give it one so the city is legal.
    roads[(2, 3)] = 1
    city = Layout(REGION, bs, th, roads)
    assert check(city, city).status == "valid"
    out = group_same_type(city)
    assert check(out, city).status == "valid"
    for b in out.buildings:
        if b.cityentity_id == "R":
            assert any(c in roads for c in b.footprint.border_cells())


def test_sizes_never_mix_and_fixed_buildings_stay():
    th = _b(1, "th", 0, 0, 2, 2, th=True)
    bs = [th,
          _b(10, "A", 0, 4), _b(11, "B", 1, 4), _b(12, "A", 2, 4),
          _b(20, "big", 4, 4, 2, 2), _b(21, "big2", 6, 4, 2, 2),
          _b(30, "ch", 9, 4, chain="x"), _b(31, "A", 10, 4)]
    city = Layout(REGION, bs, th, {(2, 0): 1})
    out = group_same_type(city)
    size = {b.entity_id: (b.footprint.width, b.footprint.length) for b in city.buildings}
    for b in out.buildings:
        assert (b.footprint.width, b.footprint.length) == size[b.entity_id]
    pos = {b.entity_id: (b.footprint.x, b.footprint.y) for b in out.buildings}
    assert pos[1] == (0, 0) and pos[30] == (9, 4)


def test_building_still_in_players_spot_stays_put():
    city = _row_city()
    # The player's city has the B at x=1 exactly where the layout has it.
    moved = [replace(b, footprint=Footprint(b.footprint.x, b.footprint.y + 10, 1, 1))
             if b.entity_id != 11 and not b.is_townhall else b for b in city.buildings]
    ref = Layout(city.region, moved, city.townhall, dict(city.roads))
    out = group_same_type(city, ref)
    pos = {b.entity_id: (b.footprint.x, b.footprint.y) for b in out.buildings}
    assert pos[11] == (1, 4)
    assert grouping_score(out)["contact"] > grouping_score(city)["contact"]


def test_nothing_to_group_returns_the_same_layout():
    th = _b(1, "th", 0, 0, 2, 2, th=True)
    city = Layout(REGION, [th, _b(10, "A", 0, 4), _b(11, "A", 1, 4)], th, {})
    assert group_same_type(city) is city
