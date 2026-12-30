"""Room capacity comes from the full building ID, never a player's bonuses."""
import json
from pathlib import Path

import pytest

from foeopt.catalog import Catalog
from foeopt.catalog_build import build, manifest, sanity
from tests.test_great_buildings import city


def host(*rooms):
    return dict(id="W_TestA10", width=2, length=2, components={
        "AllAge": {"ally": {"rooms": list(rooms)}}})


def test_all_rooms_in_order_with_duplicate_roles_and_missing_restrictions():
    military = {"allyType": "military"}
    science = {"allyType": "science", "rarity": {"value": "rare"}}
    catalog = build([host(military, military, science, {"allyType": "future", "rarity": {}}, {})], {})
    rooms = Catalog(catalog).ally_rooms("W_TestA10", "IronAge")
    assert rooms == [{"role": "military", "rarity": "any"}] * 2 + [
        {"role": "science", "rarity": "rare"}, {"role": "future", "rarity": None},
        {"role": None, "rarity": "any"}]
    assert manifest(catalog, "test")["ally_rooms_v1"] == 5
    assert Catalog(catalog).ally_rooms("W_TestA1", "IronAge") is None
    rebuilt = build([], catalog)
    assert "ally_rooms_v1" not in rebuilt["W_TestA10"]
    assert "unexpected loss of Ally rooms" in sanity(rebuilt, catalog)
    assert Catalog(catalog).ally_rooms("W_TestA10", None) == rooms


@pytest.mark.parametrize("rooms", [None, [], {}, "science", [None], [1, {}]])
def test_invalid_rooms_keep_geometry_without_inventing_hosts(rooms):
    raw = host()
    raw["components"]["AllAge"]["ally"]["rooms"] = rooms
    catalog = Catalog(build([raw], {}))
    assert catalog.size(raw["id"]) == (2, 2)
    assert catalog.ally_rooms(raw["id"], "IronAge") is None


def test_era_specific_rooms_never_leak_to_other_ages():
    raw = host({"allyType": "science"})
    raw["components"]["IronAge"] = raw["components"].pop("AllAge")
    catalog = Catalog(build([raw], {}))
    assert catalog.ally_rooms(raw["id"], "IronAge")[0]["role"] == "science"
    assert catalog.ally_rooms(raw["id"], None) is None
    assert catalog.ally_rooms(raw["id"], "BronzeAge") is None


def test_room_assignment_uses_placed_instances_and_offline_catalog_only(monkeypatch):
    pytest.importorskip("flask")
    from webapp.app import create_app
    from foeopt import loader

    doc = city()
    doc["helper_data"]["CityEntities"]["H_ProgressiveEra_Townhall"] = dict(width=6, length=7)
    raw = host({"allyType": "military"})
    doc["helper_data"]["CityEntities"]["W_TestA10"].update(host({"allyType": "science"}))
    rows = doc["cityData"]
    rows["second"] = dict(rows["other"], id=11, x=16)
    rows["stored"] = dict(rows["other"], id=12, isInInventory=True)
    rows["a"]["bonuses"] = [{"type": "science_ally_boost", "value": 4,
                              "bonusCategory": {"value": "passiveBonus"}}]
    bundle = build([raw], {})
    monkeypatch.setattr(loader, "_bundled_catalog", lambda: bundle)
    client = create_app(db_path=":memory:").test_client()

    def load():
        response = client.post("/api/load?start_from=city", json=doc).get_json()
        assert "buildings" in response, response
        return {b["entity_id"]: b["ally_rooms"] for b in response["buildings"] if "ally_rooms" in b}

    assert load() == {i: [{"role": "military", "rarity": "any"}] for i in (10, 11)}
    rows["second"]["id"] = 10
    assert load() == {}
    rows["second"]["id"] = 11
    bundle["W_TestA10"]["width"] = 3
    assert load() == {}
    bundle.clear()
    assert load() == {}


def test_room_coverage_is_required_for_publication():
    workflow = (Path(__file__).parents[1] / ".github/workflows/catalog.yml").read_text()
    assert '"$prev_rooms" -gt 0' in workflow
    assert ".ally_rooms_v1 > 0" in workflow


def test_invalid_catalog_room_data_fails_closed():
    catalog = build([host({"allyType": "science"})], {})
    catalog["W_TestA10"]["ally_rooms_v1"]["AllAge"][0]["role"] = []
    assert Catalog(catalog).ally_rooms("W_TestA10", None) is None
    assert "invalid Ally rooms: W_TestA10" in sanity(catalog, {})


@pytest.mark.parametrize("count", [None, False, 0, 2])
def test_packaging_refuses_stale_room_count(tmp_path, monkeypatch, count):
    from foeopt import catalog_store
    from foeopt.catalog_build import canonical_bytes
    from scripts.bundle_offline import bundle

    catalog = build([host({"allyType": "military"})], {})
    catalog["W_TestA10"].update(components={"AllAge": {"flags": {"flags": 4}}},
                               cycles_v1={"AllAge": 86400}, population_v1={"AllAge": 0})
    meta = manifest(catalog, "v")
    meta["ally_rooms_v1"] = count
    path = tmp_path / "catalog.json"
    path.write_bytes(canonical_bytes(catalog))
    (tmp_path / "catalog-manifest.json").write_text(json.dumps(meta))
    monkeypatch.setattr(catalog_store, "check_for_update", lambda: "current")
    monkeypatch.setattr(catalog_store, "active_catalog_path", lambda: path)
    with pytest.raises(ValueError, match="before packaging Ally rooms"):
        bundle(tmp_path / "output")


def test_conflicting_common_and_specific_rooms_are_not_added_or_guessed():
    raw = host({"allyType": "military"})
    raw["components"]["IronAge"] = {"ally": {"rooms": [{"allyType": "science"}]}}
    catalog = Catalog(build([raw], {}))
    assert catalog.ally_rooms(raw["id"], "IronAge") is None
    assert catalog.ally_rooms(raw["id"], None) is None
    assert catalog.ally_rooms(raw["id"], "BronzeAge") == [{"role": "military", "rarity": "any"}]
