"""Direct population in a synthetic city. Never depend on a live catalogue."""
import pytest

from foeopt import loader

pytest.importorskip("flask")
from webapp.app import create_app  # noqa: E402


@pytest.fixture
def client():
    return create_app(db_path=":memory:").test_client()


@pytest.fixture
def definitions(monkeypatch):
    def entry(kind, **values):
        return dict(width=2, length=2, type=kind, population_v1=values)

    defs = {"H_Test": entry("main_building", AllAge=0),
            "R_Test1": entry("residential", IronAge=40, ModernEra=75),
            "P_Test": entry("production", AllAge=-10),
            "X_Test": entry("greatbuilding", AllAge=999),
            "W_Test": entry("generic_building")}
    monkeypatch.setattr(loader, "_bundled_catalog", lambda: defs)
    return defs


@pytest.fixture
def city(definitions):
    def row(i, cid):
        return dict(id=i, cityentity_id=cid, type=definitions[cid]["type"], x=2*i, era="IronAge")

    return dict(cityData={"hall": row(1, "H_Test"), "producer": row(2, "R_Test1"),
                          "consumer": row(3, "P_Test"),
                          "stock": dict(row(4, "R_Test1"), isInInventory=True),
                          "outside": dict(row(2, "R_Test1"), y=100, era="ModernEra")},
                currentEra="ModernEra", mapData=[dict(width=20, length=12)],
                storedBuildings=[{"metaId": "R_Test1"}], mapBuildings=[])


def load(client, city):
    resp = client.post("/api/load", json=city)
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()


def preview(client, loaded, **edits):
    resp = client.post("/api/edits/preview", json=dict(city_id=loaded["city_id"], edits=edits))
    assert resp.status_code == 200, resp.get_json()
    report = resp.get_json()["report"]["population"]
    assert report["before"] == loaded["population"]
    return report


@pytest.mark.parametrize("remove,delta,after", [([2], -40, -10), ([3], 10, 40),
                                                ([2, 3], -30, 0), ([], 0, 30)])
def test_placed_only_and_signed_removals(client, city, remove, delta, after):
    loaded = load(client, city)
    p = preview(client, loaded, remove=remove)
    assert p["before"] == dict(provided=40, required=10, free=30, unknown=[], total=3)
    assert (p["delta"], p["after"]["free"], p["shortfall"]) == (delta, after, max(0, -after))


def test_era_per_copy_and_automatic_upgrade(client, city, definitions):
    add = [dict(cityentity_id="R_Test1", count=2)]
    p = preview(client, load(client, city), add=add)
    assert (p["delta"], p["after"]["free"]) == (150, 180)
    definitions["R_Test1"]["components"] = {"AllAge": {"flags": {"flags": 4}}}
    assert load(client, city)["population"]["free"] == 65
    del city["currentEra"]
    assert load(client, city)["population"]["free"] is None


def test_unknowns_do_not_hide_known_changes_or_turn_into_zero(client, city):
    city["cityData"]["producer"]["era"] = "FutureEra"
    loaded = load(client, city)
    assert loaded["population"]["unknown"] == ["2"]
    p = preview(client, loaded, remove=[3])
    assert p["delta"] == 10 and p["after"]["free"] is None and p["shortfall"] is None
    p = preview(client, loaded, remove=[2])
    assert p["delta"] is None and p["after"]["free"] == -10 and p["shortfall"] == 10


def test_custom_and_untrusted_effects_stay_unknown(client, city):
    city["helper_data"] = {"CityEntities": {"W_Test": dict(width=2, length=2,
                                                              population_v1={"AllAge": 600})}}
    p = preview(client, load(client, city), add=[dict(width=1, length=1), dict(cityentity_id="W_Test")])
    assert len(p["after"]["unknown"]) == 2
    assert p["delta"] is None and p["after"]["free"] is None


@pytest.mark.parametrize("change,expected", [({}, 30), ({"value": 0}, -10),
                                              ({"targetedFeature": "guild_raids"}, None),
                                              ({"type": "happiness"}, -10), ({"value": True}, None)])
def test_great_building_uses_only_complete_direct_bonuses(client, city, change, expected):
    bonus = dict(type="population", value=40, amount=-1, bonusCategory={"value": "passiveBonus"})
    gb = city["cityData"]["producer"]
    gb.update(cityentity_id="X_Test", type="greatbuilding", level=12, bonuses=[{**bonus, **change}])
    loaded = load(client, city)
    assert loaded["population"]["free"] == expected
    assert client.post("/api/edits/preview", json=dict(city_id=loaded["city_id"],
                                                       edits={"remove": [2]})).status_code == 400
    del gb["level"]
    assert load(client, city)["population"]["free"] is None


def test_repeated_previews_reuse_only_the_same_upload_and_catalog(client, city, definitions, monkeypatch):
    calls = []
    original = loader.index_sources

    def track(data):
        calls.append(1)
        return original(data)

    monkeypatch.setattr(loader, "index_sources", track)
    loaded = load(client, city)
    preview(client, loaded, remove=[3])
    preview(client, loaded, remove=[2])
    assert len(calls) == 1
    city["cityData"]["producer"]["era"] = "ModernEra"
    fresh = load(client, city)
    assert fresh["city_id"] == loaded["city_id"]
    assert preview(client, fresh, remove=[3])["after"]["free"] == 75
    changed = {**definitions, "R_Test1": dict(definitions["R_Test1"], population_v1={"ModernEra": 80})}
    monkeypatch.setattr(loader, "_bundled_catalog", lambda: changed)
    resp = client.post("/api/edits/preview", json=dict(city_id=fresh["city_id"], edits={"remove": [3]}))
    assert resp.get_json()["report"]["population"]["after"]["free"] == 80
    assert len(calls) == 3


def test_selected_layout_owns_its_balance_and_subsequent_edits(client, city):
    rows = city["cityData"]
    del rows["stock"], rows["outside"]
    rows["monument"] = dict(id=8, cityentity_id="X_Test", type="greatbuilding", x=8, level=15,
                            bonuses=[dict(type="population", value=5,
                                          bonusCategory={"value": "passiveBonus"})])
    city["mapBuildings"] = [dict(metaId="H_Test", x=2), dict(metaId="X_Test", x=4),
                            dict(metaId="R_Test1", x=6, era="ModernEra"),
                            dict(metaId="P_Test", x=8), dict(metaId="P_Test", x=10, custom=True)]
    assert client.post("/api/load", json=city).status_code == 409
    game = client.post("/api/load?start_from=city", json=city).get_json()
    plan = client.post("/api/load?start_from=plan", json=city).get_json()
    assert game["population"]["free"] == 35
    assert plan["population"]["free"] == 60
    assert plan["great_buildings"] == game["great_buildings"]
    assert preview(client, plan, remove=[3])["after"]["free"] == 70
    assert preview(client, game, remove=[3])["after"]["free"] == 45


@pytest.mark.parametrize("has_population,expected", [(True, 30), (False, -10)])
def test_unrelated_unknown_bonus_does_not_hide_balance(client, city, has_population, expected):
    bonuses = [dict(type="new_bonus", value=50, bonusCategory={"value": "passiveBonus"})]
    if has_population:
        bonuses.append(dict(type="population", value=40, bonusCategory={"value": "passiveBonus"}))
    city["cityData"]["producer"].update(cityentity_id="X_Test", type="greatbuilding", level=12,
                                        bonuses=bonuses)
    loaded = load(client, city)
    assert loaded["great_buildings"]["2"]["partial"] is True
    assert loaded["population"]["free"] == expected


_POP = dict(type="population", value=40, bonusCategory={"value": "passiveBonus"})


@pytest.mark.parametrize("bonuses", [
    None, [], ["bad"], [_POP, {}], [_POP, {"type": " "}], [{"type": "population"}],
    [_POP, {"type": "population"}], [_POP, _POP], [_POP, dict(_POP, value=41)],
    [dict(_POP, amount=9)], [dict(_POP, value=5.0)], [dict(_POP, isBonusMultiplier=True)],
    [dict(_POP, targetedFeature="battleground")], [dict(_POP, bonusCategory={"value": "productionBonus"})],
])
def test_unknown_or_ambiguous_population_still_unverified(client, city, bonuses):
    city["cityData"]["producer"].update(cityentity_id="X_Test", type="greatbuilding", level=12,
                                        bonuses=bonuses)
    assert load(client, city)["population"]["free"] is None


def test_conflicting_placed_monuments_cannot_supply_population(client, city):
    gb = city["cityData"]["producer"]
    gb.update(cityentity_id="X_Test", type="greatbuilding", level=12, bonuses=[_POP])
    city["cityData"]["other"] = dict(gb, x=12, bonuses=[dict(_POP, value=45)])
    assert load(client, city)["population"]["free"] is None


def test_bulk_population_and_area_follow_every_copy(client, city):
    city["mapData"] = [dict(width=70, length=70)]
    loaded = load(client, city)
    p = preview(client, loaded, add=[dict(cityentity_id="R_Test1", count=999)])
    assert p["delta"] == 999 * 75 and p["after"]["free"] == 30 + 999 * 75


def test_copies_of_an_auto_upgrading_building_follow_the_player(client, city, definitions):
    definitions["R_Test1"]["components"] = {"AllAge": {"flags": {"flags": 4}}}
    eras = {b["entity_id"]: b["era"] for b in load(client, city)["buildings"]}
    assert eras == {1: "IronAge", 2: "ModernEra", 3: "IronAge"}
