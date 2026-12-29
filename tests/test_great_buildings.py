"""Small synthetic exports. Keys deliberately differ from instance IDs."""
import copy

import pytest

from foeopt.loader import load_layout_from_dict
from foeopt.export_v3 import to_v3


def bonus(kind, value, **fields):
    return {"type": kind, "value": value, "bonusCategory": {"value": "passiveBonus"}, **fields}


def city():
    rows = {
        "hall": dict(id=1, type="main_building", cityentity_id="H_ProgressiveEra_Townhall"),
        "a": dict(id=9, type="greatbuilding", cityentity_id="X_Test", level=12, max_level=80,
                  x=7, bonuses=[bonus("population", 40, amount=-1)]),
        "b": dict(id=3, type="greatbuilding", cityentity_id="X_Test", level=21, x=10,
                  bonuses=[bonus("double_collection", 57, amount=9)]),
        "other": dict(id=10, type="production", cityentity_id="W_TestA10", level=4, x=13,
                      bonuses=[bonus("population", -10)]),
    }
    defs = {e["cityentity_id"]: {"type": e["type"], "width": 2, "length": 2}
            for e in rows.values() if e["id"] != 1}
    return dict(version=3, cityData=rows, mapData=[dict(width=20, length=12)],
                currentEra="ProgressiveEra", mapBuildings=[], helper_data={"CityEntities": defs})


@pytest.fixture
def client():
    pytest.importorskip("flask")
    from webapp.app import create_app
    return create_app(db_path=":memory:").test_client()


def read(client, doc):
    res = client.post("/api/load?start_from=city", json=doc)
    assert res.status_code == 200
    return res.get_json()["great_buildings"]


def test_import_matches_instances_and_reloads_when_only_levels_change(client):
    doc = city()
    doc["cityData"]["inventory"] = dict(doc["cityData"]["a"], id=15, isInInventory=True)
    doc["cityData"]["outside"] = dict(doc["cityData"]["a"], id=16, y=100)
    rows = read(client, doc)
    assert set(rows) == {"9", "3"}
    assert (rows["9"]["level"], rows["9"]["max_level"]) == (12, 80)
    assert rows["3"]["level"] == 21 and rows["3"]["max_level"] is None
    assert rows["9"]["effects"][0]["value"] == 40
    assert rows["9"]["effects"][0]["amount"] is None
    assert rows["3"]["effects"][0]["amount"] == 9
    assert rows["3"]["effects"][0]["value"] == 57
    doc["cityData"]["a"].update(level=13, bonuses=[bonus("population", 45)])
    new = read(client, doc)["9"]
    assert new["level"] == 13 and new["effects"][0]["value"] == 45


def test_export_retains_original_effects_and_identity_after_movement(client):
    doc = city()
    before = copy.deepcopy(doc["cityData"])
    layout = load_layout_from_dict(doc)
    result = {"buildings": {str(b.entity_id): [b.footprint.x, 3, 2, 2] for b in layout.buildings},
              "roads": []}
    exported = to_v3(doc, result, [], [])
    assert doc["cityData"] == exported["cityData"] == before
    assert [b["y"] for b in exported["mapBuildings"] if b["metaId"] == "X_Test"] == [3, 3]
    exported["helper_data"] = doc["helper_data"]
    assert read(client, exported) == read(client, doc)


@pytest.mark.parametrize("level", [None, -1, True, 2.5, "12"])
def test_missing_level_never_uses_max_level_or_hides_good_effects(client, level):
    doc = city()
    doc["cityData"]["a"]["level"] = level
    row = read(client, doc)["9"]
    assert row["level"] is None and row["max_level"] == 80
    assert row["effects"][0]["value"] == 40


@pytest.mark.parametrize("effects", [None, [], {}, ["bad"], [bonus("population", True)],
                                      [bonus("population", "40")], [bonus([], 2)]])
def test_bad_bonuses_do_not_block_loading_or_become_zero(client, effects):
    doc = city()
    doc["cityData"]["a"]["bonuses"] = effects
    row = read(client, doc)["9"]
    assert row["partial"] and row["effects"] == [] and row["level"] == 12


def test_modes_conditional_powers_secondary_values_and_duplicates(client):
    doc = city()
    mode = bonus("military_boost", 4, targetedFeature="battleground", isBonusMultiplier=True)
    doc["cityData"]["a"]["bonuses"] = [
        bonus("military_boost", 30, targetedFeature="all"), mode, mode,
        bonus("critical_hit_chance", 50, targetedFeature="all"),
        bonus("strategy_points", 0, bonusCategory={"value": "productionBonus"}),
        bonus("totem_drop", 24, amount=31), bonus("new_power", 7)]
    row = read(client, doc)["9"]
    direct, multi, crit, fp, relic, unknown = row["effects"]
    assert row["partial"]
    assert direct["target"] == "all" and not direct["multiplier"]
    assert multi["target"] == "battleground" and multi["multiplier"]
    assert crit["type"] == "critical_hit_chance" and crit["unit"] == "percent"
    assert fp["category"] == "productionBonus" and fp["value"] == 0
    assert relic["unit"] == "number" and relic["amount_unit"] == "percent"
    assert unknown["type"] == "new_power" and unknown["unit"] is None


def test_unknown_scope_invalid_flags_and_unlimited_amount(client):
    doc = city()
    doc["cityData"]["a"]["bonuses"] = [
        bonus("military_boost", 5, targetedFeature="future_mode"),
        bonus("attack_boost", 9, targetedFeature="all", isBonusMultiplier="false"),
        bonus("double_collection", 75), bonus("quest_boost", 100, amount=-1)]
    row = read(client, doc)["9"]
    assert row["partial"]
    future, incomplete, valid = row["effects"]
    assert future["unit"] is None and future["target"] == "future_mode"
    assert incomplete["amount"] is None and incomplete["amount_unit"] == "number"
    assert valid["amount"] is None and valid["unit"] == "percent"


def test_combined_upload_can_report_missing_effects_without_guessing(client):
    doc = city()
    defs = doc["helper_data"]["CityEntities"]
    defs["H_ProgressiveEra_Townhall"] = {"width": 6, "length": 7, "type": "main_building"}
    del doc["cityData"]["a"]["level"], doc["cityData"]["a"]["bonuses"]
    rows = read(client, dict(CityMapData=doc["cityData"], UnlockedAreas=doc["mapData"],
                             CityEntities=defs))
    assert rows["9"] == dict(source="CityMapData", level=None, max_level=80,
                             effects=[], partial=True)


@pytest.mark.parametrize("position", [{"y": 100}, {"coords": {"x": 7, "y": 100}}])
def test_unplaced_duplicate_does_not_hide_placed_source(client, position):
    doc = city()
    expected = read(client, doc)["9"]
    doc["cityData"]["outside"] = dict(doc["cityData"]["a"], level=99, **position)
    assert read(client, doc)["9"] == expected


@pytest.mark.parametrize("x", [7, 16])
def test_two_placed_sources_are_ambiguous_even_at_different_positions(client, x):
    doc = city()
    doc["cityData"]["duplicate"] = dict(doc["cityData"]["a"], x=x, level=99)
    row = read(client, doc)["9"]
    assert row["level"] is None and row["effects"] == [] and row["partial"]


def test_identical_bonus_is_shown_once_and_flagged(client):
    doc = city()
    doc["cityData"]["a"]["bonuses"] *= 2
    row = read(client, doc)["9"]
    assert row["partial"] and [e["value"] for e in row["effects"]] == [40]


def test_conflicting_bonuses_are_omitted_even_if_repeated(client):
    doc = city()
    doc["cityData"]["a"]["bonuses"] = [
        bonus("population", 40), bonus("happiness", 5), bonus("population", 55),
        bonus("population", 40), bonus("double_collection", 57, amount=9),
        bonus("double_collection", 57, amount=10)]
    row = read(client, doc)["9"]
    assert row["partial"] and [e["type"] for e in row["effects"]] == ["happiness"]


@pytest.mark.parametrize("kind,cid", [("greatbuilding", "OtherId"), ("residential", "X_Test")])
def test_great_buildings_are_never_stored(client, monkeypatch, kind, cid):
    import webapp.app as app
    from foeopt.export_v3 import ExportError

    def unexpected(*args, **kwargs):
        pytest.fail("invalid edit submitted to the optimizer")
    monkeypatch.setattr(app.JobManager, "submit", unexpected)
    doc = city()
    doc["cityData"]["a"].update(type=kind, cityentity_id=cid)
    doc["helper_data"]["CityEntities"][cid] = dict(width=2, length=2, type=kind)
    city_id = client.post("/api/load", json=doc).get_json()["city_id"]
    edits = {"remove": [9, 10]}
    for path in ("/api/edits/preview", "/api/optimize"):
        response = client.post(path, json={"city_id": city_id, "edits": edits})
        assert response.status_code == 400
        assert response.get_json()["protected_id"] == 9
    assert client.put(f"/api/cities/{city_id}/edits", json=edits).status_code == 400
    assert client.get(f"/api/cities/{city_id}").get_json()["edits"] is None
    # An old saved result or a direct request can bypass the editor entirely.
    layout = load_layout_from_dict(doc)
    with pytest.raises(ExportError, match="Great Building"):
        to_v3(doc, layout, [{"entity_id": 9}], [])
    result = {"buildings": {"1": [0, 0, 6, 7], "3": [10, 0, 2, 2], "10": [13, 0, 2, 2]},
              "roads": [], "to_store": [{"entity_id": 9}]}
    response = client.post("/api/export/v3", json={"city_id": city_id, "layout": result})
    assert response.status_code == 400
    assert "Great Building" in response.get_json()["error"]


def test_analysis_reuses_only_matching_upload_effects(client, monkeypatch):
    from foeopt import efficiency, great_buildings

    doc = city()
    doc["cityData"]["other"]["era"] = doc["currentEra"]
    metric = efficiency.METRICS.index("goods")
    row = ["W_TestA10", doc["currentEra"], 2, 2, False, False, [metric, 100]]
    monkeypatch.setattr(efficiency, "active", lambda: {"rows": [row], "version": "v", "boosts": {}})
    previous = None
    for boost in (10, 25):
        doc["cityData"]["a"]["bonuses"] = [bonus("goods_production_boost", boost)]
        cid = client.post("/api/load?start_from=city", json=doc).get_json()["city_id"]
        assert previous in (None, cid)
        previous = cid
        with monkeypatch.context() as patch:
            patch.setattr(great_buildings, "placed", lambda *args: pytest.fail("re-read the same upload"))
            scores = client.get(f"/api/cities/{cid}/efficiency").get_json()
            assert scores["buildings"]["10"]["stats"][4] == [metric, 100 + boost]
            daily = client.get(f"/api/cities/{cid}/production").get_json()
            assert daily["resources"][0]["total"] == 100 + boost
