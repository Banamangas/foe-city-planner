from foeopt.model import Building, Footprint, Layout, Region
from webapp.collector import LayoutCollector


def _b(eid, x, y, w, l, needs, th=False):
    return Building(eid, f"c{eid}", "main_building" if th else "g",
                    Footprint(x, y, w, l), needs, 1, th, None, None, f"b{eid}")


REGION = Region(frozenset((x, y) for x in range(12) for y in range(12)))


def _city(n_roads: int, house_x: int = 6) -> Layout:
    """TH at (0,0); a house at (house_x, 0); a straight road from the TH to the
    house, padded with extra (legal, wasteful) cells so the count is n_roads."""
    th = _b(1, 0, 0, 2, 2, False, th=True)
    house = _b(2, house_x, 0, 2, 2, True)
    roads = {(x, 0): 1 for x in range(2, house_x)}
    y = 1
    while len(roads) < n_roads:
        roads[(2, y)] = 1          # a dead-end spur down from the lane
        y += 1
    return Layout(REGION, [th, house], th, roads)


REF = _city(4)


def _collector(cap=30):
    return LayoutCollector(REF, military="connect", off_road=frozenset(), cap=cap)


def test_illegal_layout_is_refused():
    c = _collector()
    bad = _city(4)
    bad.buildings = [bad.buildings[0]]     # inventory violation: house missing
    assert c.offer(bad, 4, 4) is None
    assert c.entries() == [] and c.count == 0


def test_same_layout_twice_is_stored_once():
    c = _collector()
    e = c.offer(_city(4), 4, 4)
    assert e is not None and e["legality"]["status"] == "valid"
    assert isinstance(e["stats"]["roads"], int)
    assert e["k"] == 4 and e["achieved"] == 4 and "roads" in e and "buildings" in e
    assert c.offer(_city(4), 4, 4) is None
    assert len(c.entries()) == 1 and c.count == 1


def test_cap_keeps_lowest_road_counts():
    c = _collector(cap=2)
    for n, hx in ((5, 7), (3, 5), (4, 6)):          # 5, 3, 4 roads
        assert c.offer(_city(n, house_x=hx), n, n) is not None
    assert [len(e["roads"]) for e in c.entries()] == [3, 4]
    assert c.offer(_city(6, house_x=8), 6, 6) is None
    assert c.offer(_city(4), 4, 4) is None          # duplicate of the kept 4
    assert c.offer(_city(4, house_x=4), 4, 4) is None   # ties the worst: refused
    assert c.count == 3


def test_entries_sorted_by_roads_then_biggest_free_area():
    c = _collector()
    c.offer(_city(6), 6, 6)
    c.offer(_city(4), 4, 4)
    c.offer(_city(6, house_x=8), 6, 6)
    es = c.entries()
    assert [len(e["roads"]) for e in es] == [4, 6, 6]
    # Same roads: the bigger free rectangle comes first, whatever was found first.
    areas = [w * h for w, h in (e["stats"]["free_rect"] for e in es[1:])]
    assert areas == sorted(areas, reverse=True)


def test_packed_layout_enters_a_full_store_and_stays():
    c = _collector(cap=2)
    for hx in (6, 5):
        assert c.offer(_city(4, house_x=hx), 4, 4) is not None
    tie = _city(4, house_x=4)
    assert c.offer(tie, 4, 4) is None                    # an ordinary tie is refused
    packed = c.offer(tie, 4, 4, packed=True)
    assert packed["packed"] is True and len(c.entries()) == 2
    assert c.offer(_city(3, house_x=5), 3, 3) is not None    # evicts the other one
    assert packed["id"] in {e["id"] for e in c.entries()}


def test_collector_entries_carry_edit_info():
    c = LayoutCollector(REF, military="connect", off_road=frozenset(),
                        extra={"to_store": [1], "added": []})
    entry = c.offer(_city(4), 4, 4)
    assert entry["to_store"] == [1] and entry["added"] == []
    plain = _collector().offer(_city(4), 4, 4)
    assert "to_store" not in plain and "added" not in plain


def test_entry_counts_moved_buildings():
    from webapp.collector import moved_count
    c = _collector()
    same = c.offer(_city(4), 4, 4)
    assert same["moved"] == 0
    moved = _city(3, house_x=5)                    # the house shifts one square
    assert moved_count(moved, REF) == 1
    assert c.offer(moved, 3, 3)["moved"] == 1


def test_would_keep_matches_offer_on_road_count():
    c = _collector(cap=1)
    assert c.would_keep(_city(5))
    c.offer(_city(5), 5, 5)
    assert not c.would_keep(_city(5)) and not c.would_keep(_city(6))
    assert c.would_keep(_city(4))


def test_lane_levels_are_part_of_layout_identity():
    from dataclasses import replace
    layout = _city(4)
    for x in (2, 3):
        layout.roads[x, 1] = 1
    lane = dict(layout.roads)
    lane.update({(x, y): 2 for x in (2, 3) for y in (0, 1)})
    c = _collector()
    assert c.offer(layout, 6, 6) is not None
    assert c.offer(replace(layout, roads=lane), 6, 6) is not None
    assert c.count == 2


def test_bad_tile_and_wrong_count_cannot_hide_a_later_valid_offer():
    c = _collector()
    bad = _city(4)
    bad.roads[2, 0] = 2
    assert c.offer(bad, 4, 4) is None
    assert c.offer(_city(4), 4, 3) is None
    assert c.offer(_city(4), 4, 4) is not None


def test_packed_alternatives_never_evict_the_only_road_winner():
    c = _collector(cap=2)
    c.offer(_city(3, house_x=5), 3, 3)
    c.offer(_city(4, house_x=5), 4, 4, packed=True)
    c.offer(_city(4, house_x=6), 4, 4, packed=True)
    assert [e["achieved"] for e in c.entries()] == [3, 4]
