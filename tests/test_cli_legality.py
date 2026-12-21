"""A double-road consumer and a separate corridor of single-road houses."""
import json
import random
from dataclasses import replace
from types import SimpleNamespace

import pytest

from foeopt import cli, lns
from foeopt.legality import check
from foeopt.packer import PackResult
from scripts.bench_cli_legality import mixed_city


def test_roads_cli_keeps_double_tile(tmp_path, monkeypatch):
    city, _, _ = mixed_city()
    monkeypatch.setattr(cli, "load_layout", lambda *args: city)
    diff = tmp_path / "roads.json"
    assert cli.main(["roads", "mixed.json", "-o", str(tmp_path / "roads.html"),
                     "--diff", str(diff)]) == 0
    delta = json.loads(diff.read_text())
    roads = city.roads.copy()
    for c in delta["remove"]:
        del roads[c["x"], c["y"]]
    for c in delta["add"]:
        roads[c["x"], c["y"]] = c["level"]
    assert check(replace(city, roads=roads), city).ok


def test_roads_cli_cannot_invent_missing_double_tiles(tmp_path, monkeypatch):
    city, _, _ = mixed_city()
    monkeypatch.setattr(cli, "load_layout", lambda *args: replace(city, roads={}))
    out = tmp_path / "roads.html"
    assert cli.main(["roads", "mixed.json", "-o", str(out)]) != 0
    assert not out.exists()


def test_rebuild_keeps_both_networks_legal():
    city, run, houses = mixed_city()
    result = lns.rebuild_corridor(city, run, houses, random.Random(12))
    assert result is not None and check(result, city).ok
    assert len(result.roads) < len(city.roads)


def test_lns_uses_legal_source_when_polish_breaks_a_tile(monkeypatch):
    city, _, _ = mixed_city()
    broken = replace(city, roads={(2, 0): 2})
    monkeypatch.setattr(lns, "polish", lambda *a, **k: PackResult(broken, [], trials=3))
    result = lns.lns_polish(city, repack_budget=0, anneal_budget=0, lns_budget=0)
    assert check(result.base_layout, city).ok
    assert check(result.final.layout, city).ok
    assert result.final.trials == 3


@pytest.mark.parametrize("command", ["improve", "layout"])
def test_cli_cannot_report_success_for_invalid_complete_result(command, monkeypatch, tmp_path):
    city, _, _ = mixed_city()
    monkeypatch.setattr(cli, "load_layout", lambda *args: city)
    broken = replace(city, roads={(2, 0): 2})
    result = SimpleNamespace(layout=broken, unplaced=[], trials=1, moves_applied=1,
                             moves_evaluated=1)
    monkeypatch.setattr(cli, "optimize" if command == "improve" else "repack",
                        lambda *a, **k: result)
    out = tmp_path / "out.html"
    assert cli.main([command, "mixed.json", "-o", str(out)]) != 0
    assert not out.exists()


def test_layout_partial_comparison_is_still_available(monkeypatch, tmp_path):
    city, _, houses = mixed_city()
    partial = replace(city, buildings=city.buildings[:-1])
    monkeypatch.setattr(cli, "load_layout", lambda *args: city)
    monkeypatch.setattr(cli, "repack", lambda *a, **k: PackResult(partial, [houses[-1]]))
    out = tmp_path / "partial.html"
    assert cli.main(["layout", "mixed.json", "-o", str(out)]) == 1
    assert out.exists()


def test_unknown_legality_is_not_a_verified_export(tmp_path, monkeypatch):
    city, _, _ = mixed_city()
    monkeypatch.setattr(cli, "load_layout", lambda *args: replace(city, catalog_known=False))
    out = tmp_path / "out.html"
    assert cli.main(["roads", "mixed.json", "-o", str(out)]) == 1
    assert not out.exists()


def test_roads_cli_keeps_a_shorter_legal_input(tmp_path, monkeypatch):
    # The single shared tile at (1, 1) serves both buildings. Greedy routing
    # instead connects each one separately at (0, 0) and (0, 2).
    from foeopt.model import Footprint

    base, _, houses = mixed_city()
    hall = replace(base.townhall, footprint=Footprint(0, 1, 1, 1))
    users = [replace(b, footprint=Footprint(1, y, 1, 1))
             for b, y in zip(houses, (0, 2))]
    city = replace(base, buildings=[hall, *users], townhall=hall, roads={(1, 1): 1})
    assert check(city, city).ok
    monkeypatch.setattr(cli, "load_layout", lambda *args: city)
    diff = tmp_path / "roads.json"
    assert cli.main(["roads", "shared.json", "-o", str(tmp_path / "roads.html"),
                     "--diff", str(diff)]) == 0
    assert json.loads(diff.read_text()) == {"add": [], "remove": []}


def _needed_city(spare=True, military=True):
    from foeopt.model import Building, Footprint, Layout, Region

    def b(eid, x, y, level=1, th=False):
        return Building(eid, "B", "generic_building", Footprint(x, y, 1, 1),
                        needs_road=True, road_level=level, is_townhall=th,
                        set_id=None, chain_id=None, name="B")
    hall = b(1, 0, 0, th=True)
    roads = {(x, y): 2 for x in (1, 2) for y in (0, 1)}          # tile next to the TH
    if spare:
        roads.update({(x, y): 2 for x in (1, 2) for y in (2, 3)})  # spare branch
    house = b(2, 3, 0, level=2 if military else 1)
    region = Region(frozenset((x, y) for x in range(5) for y in range(4)))
    return Layout(region, [hall, house], hall, roads)


def test_spare_double_tile_is_released():
    from foeopt.legality import needed_two_lane_roads
    city = _needed_city()
    assert needed_two_lane_roads(city) == {(x, y): 2 for x in (1, 2) for y in (0, 1)}


def test_no_two_lane_building_needs_no_double_road():
    from foeopt.legality import needed_two_lane_roads
    assert needed_two_lane_roads(_needed_city(military=False)) == {}


def test_broken_input_keeps_every_double_road():
    from foeopt.legality import needed_two_lane_roads
    city = _needed_city()
    detached = replace(city, roads={c: l for c, l in city.roads.items() if c[1] >= 2})
    assert needed_two_lane_roads(detached) == detached.roads


def test_roads_cli_drops_unneeded_double_roads(tmp_path, monkeypatch):
    city = _needed_city(military=False)
    monkeypatch.setattr(cli, "load_layout", lambda *args: city)
    diff = tmp_path / "roads.json"
    assert cli.main(["roads", "c.json", "-o", str(tmp_path / "r.html"),
                     "--diff", str(diff)]) == 0
    delta = json.loads(diff.read_text())
    roads = city.roads.copy()
    for c in delta["remove"]:
        del roads[c["x"], c["y"]]
    for c in delta["add"]:
        roads[c["x"], c["y"]] = c["level"]
    assert len(roads) < len(city.roads)
    assert check(replace(city, roads=roads), city).ok
