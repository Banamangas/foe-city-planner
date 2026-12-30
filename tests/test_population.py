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


@pytest.fixture
def submitted(monkeypatch):
    from webapp.runner import JobManager
    calls = []

    def submit(self, layout, **kwargs):
        calls.append(layout)
        return "test-job"

    monkeypatch.setattr(JobManager, "submit", submit)
    return calls


def test_deficit_draft_can_be_saved_but_never_submitted(client, city, submitted):
    cid = load(client, city)["city_id"]
    edits = {"remove": [2]}
    body = dict(city_id=cid, edits=edits)
    report = client.post("/api/edits/preview", json=body).get_json()["report"]
    assert report["population"]["shortfall"] == 10
    assert client.put(f"/api/cities/{cid}/edits", json=edits,
                      headers={"X-Preview-Id": report["preview_id"]}).status_code == 200
    for extra in ({}, {"preview_id": report["preview_id"]}, {"population": {"free": 4000}}):
        response = client.post("/api/optimize", json={**body, **extra})
        assert response.status_code == 400
        assert response.get_json()["population_shortfall"] == 10
    assert not submitted
    # Undo the removal, or store the consumer as well.
    for fix in ([], [2, 3]):
        assert client.post("/api/optimize", json=dict(city_id=cid, edits={"remove": fix})).status_code == 200
    assert len(submitted) == 2


def test_population_order_releases_workers_first(client, city):
    plan = preview(client, load(client, city), remove=[2, 3])
    assert plan["after"]["free"] == 0
    assert plan["order"] == [{"store": True, "id": "3", "delta": 10},
                             {"store": True, "id": "2", "delta": -40}]


@pytest.mark.parametrize("balance", [-1, 0, 1])
def test_boundary_with_repeated_consumers(client, city, definitions, submitted, balance):
    definitions["R_Test1"]["population_v1"]["IronAge"] = 40 + balance
    body = dict(city_id=load(client, city)["city_id"],
                edits={"add": [{"cityentity_id": "P_Test", "count": 3}]})
    r = client.post("/api/optimize", json=body)
    assert r.status_code == (400 if balance < 0 else 200)
    assert bool(submitted) == (balance >= 0)


def test_unknown_placeholder_cannot_cover_a_known_deficit(client, city, submitted):
    body = dict(city_id=load(client, city)["city_id"],
                edits={"remove": [2], "add": [{"width": 1, "length": 1}]})
    p = client.post("/api/edits/preview", json=body).get_json()["report"]["population"]
    assert p["after"]["free"] is None and p["shortfall"] is None
    r = client.post("/api/optimize", json=body)
    assert r.status_code == 400 and r.get_json()["population_unverified"]
    assert not submitted


def test_incomplete_neutral_rearrangement_remains_usable(client, city, submitted):
    del city["cityData"]["producer"]["era"]
    loaded = load(client, city)
    assert loaded["population"]["free"] is None
    assert client.post("/api/optimize", json={"city_id": loaded["city_id"]}).status_code == 200


def export_city(client, city):
    from webapp.runner import layout_to_dict
    del city["cityData"]["stock"], city["cityData"]["outside"]
    for level in (1, 2):
        loader._bundled_catalog()[f"S_Test_{level}"] = dict(
            type="street", width=level, length=level, requirements={"street_connection_level": level})
    cid = load(client, city)["city_id"]
    layout = layout_to_dict(loader.load_layout_from_dict(city))
    return cid, layout


def test_export_recounts_what_will_be_written_not_client_totals(client, city):
    cid, layout = export_city(client, city)
    layout.update(to_store=[{"entity_id": 2}], population={"free": 1000},
                  added=[{"entity_id": 99, "cityentity_id": "R_Test1"}])
    # A fictitious producer in the report has no place in the exported layout.
    def send():
        return client.post("/api/export/v3", json=dict(city_id=cid, layout=layout))
    assert send().status_code == 400
    layout["buildings"]["99"] = [12, 0, 2, 2]
    assert send().status_code == 200
    # Do not let fake dimensions turn a known consumer into an unknown row.
    layout["added"][0].update(cityentity_id="P_Test", width=1, length=1)
    assert send().get_json()["population_shortfall"] == 20


def test_saved_export_rechecks_current_upload_with_same_city_id(client, city):
    cid, layout = export_city(client, city)
    lid = client.post("/api/layouts", json={"city_id": cid, "k": 1, "achieved": 0,
                      "layout_json": layout, "roads_count": 0}).get_json()["id"]
    url = f"/api/layouts/{lid}/export.v3"
    assert client.get(url).status_code == 200
    city["cityData"]["producer"]["era"] = "IndustrialAge"
    # Same footprint and ID, different, verified population.
    loader._bundled_catalog()["R_Test1"]["population_v1"]["IndustrialAge"] = 9
    assert load(client, city)["city_id"] == cid
    refused = client.get(url)
    assert refused.status_code == 400
    assert refused.get_json()["population_shortfall"] == 1


def test_chain_storage_counts_dependents_and_does_not_guess_move_order(client, definitions, submitted):
    from tests.test_api_edits import _payload

    data = _payload()
    for cid, row in data["CityEntities"].items():
        value = {"HOUSE": -10, "FIELD": 40}.get(cid, 0)
        definitions[cid] = dict(row, population_v1={"AllAge": value})
    loaded = load(client, data)
    assert loaded["population"]["free"] == 30
    assert preview(client, loaded, remove=[10])["shortfall"] == 10
    body = dict(city_id=loaded["city_id"], edits={"remove": [10]})
    assert client.post("/api/optimize", json=body).status_code == 400
    assert not submitted
    plan = preview(client, loaded, remove=[2, 10])
    assert plan["after"]["free"] == 0
    assert plan["order"] is None


@pytest.mark.parametrize("balance", [-1, 0])
def test_max_batch_population_boundary(client, city, definitions, submitted, balance):
    definitions["R_Test1"]["population_v1"]["IronAge"] = 10000 + balance
    city["mapData"] = [dict(width=80, length=80)]
    body = dict(city_id=load(client, city)["city_id"],
                edits={"add": [{"cityentity_id": "P_Test", "count": 999}]})
    r = client.post("/api/optimize", json=body)
    if balance < 0:
        assert r.status_code == 400 and r.get_json()["population_shortfall"] == 1
        assert not submitted
    else:
        assert r.status_code == 200 and len(submitted) == 1


def test_negative_upload_can_be_corrected_but_not_submitted_unchanged(client, city, submitted):
    del city["cityData"]["producer"]
    cid = load(client, city)["city_id"]
    r = client.post("/api/optimize", json=dict(city_id=cid))
    assert r.status_code == 400 and r.get_json()["population_shortfall"] == 10
    assert not submitted
    r = client.post("/api/optimize", json=dict(city_id=cid, edits={"remove": [3]}))
    assert r.status_code == 200 and len(submitted) == 1


def test_great_building_supports_consumers_but_cannot_be_stored(client, city, submitted):
    gb = city["cityData"]["producer"]
    gb.update(cityentity_id="X_Test", type="greatbuilding", level=12, bonuses=[
        dict(type="population", value=40, amount=-1, bonusCategory={"value": "passiveBonus"})])
    cid = load(client, city)["city_id"]
    body = dict(city_id=cid, edits={"add": [{"cityentity_id": "P_Test", "count": 3}]})
    assert client.post("/api/optimize", json=body).status_code == 200
    body["edits"]["remove"] = [2]
    r = client.post("/api/optimize", json=body)
    assert r.status_code == 400 and r.get_json()["protected_id"] == 2
    assert len(submitted) == 1


def test_repack_recounts_population_before_starting(client, city, monkeypatch):
    from webapp.runner import JobManager
    monkeypatch.setattr(JobManager, "submit_repack", lambda *a, **k: "unexpected")
    cid, layout = export_city(client, city)
    del layout["buildings"]["2"]
    body = dict(city_id=cid, layout=layout, edits={"remove": [2]}, keep_unconnected=[3])
    response = client.post("/api/repack", json=body)
    assert response.status_code == 400
    assert response.get_json()["population_shortfall"] == 10


def incomplete(client, city):
    city["cityData"]["producer"]["era"] = "FutureEra"
    return load(client, city)


def confirm(client, loaded, free=None, effects=None, **extra):
    return client.post("/api/cities/" + loaded["city_id"] + "/population", json={
        "revision": loaded["population_inputs"]["revision"], "free": free, "effects": effects or {}, **extra})


def test_confirmed_balance_replaces_partial_total_and_allows_exact_zero(client, city, submitted):
    loaded = incomplete(client, city)
    update = confirm(client, loaded, 20).get_json()
    assert update["population"]["free"] == 20
    assert update["population"]["unknown"] == ["2"]
    assert update["population_inputs"]["confirmed_at"].endswith("Z")
    loaded.update(update)
    add = [{"cityentity_id": "P_Test", "count": 2}]
    plan = preview(client, loaded, add=add)
    assert (plan["delta"], plan["after"]["free"], plan["shortfall"]) == (-20, 0, 0)
    body = {"city_id": loaded["city_id"], "edits": {"add": add}}
    assert client.post("/api/optimize", json=body).status_code == 200
    add[0]["count"] = 3
    assert client.post("/api/optimize", json=body).get_json()["population_shortfall"] == 10
    assert len(submitted) == 1


def test_anchor_does_not_invent_effects_on_unknown_changes(client, city, submitted):
    loaded = incomplete(client, city)
    loaded.update(confirm(client, loaded, 0).get_json())
    for edits in ({"remove": [2]}, {"add": [{"width": 1, "length": 1}]}):
        plan = preview(client, loaded, **edits)
        assert plan["delta"] is None and plan["needs_proof"] and plan["order"] is None
        r = client.post("/api/optimize", json={"city_id": loaded["city_id"], "edits": edits})
        assert r.status_code == 400
    assert not submitted


def test_signed_missing_effects_recompute_the_original_and_removals(client, city):
    loaded = incomplete(client, city)
    assert confirm(client, loaded, 20, {"2": 40}).status_code == 400
    loaded.update(confirm(client, loaded, effects={"2": 40}).get_json())
    assert loaded["population"]["free"] == 30
    p = preview(client, loaded, remove=[2, 3])
    assert p["delta"] == -30 and p["after"]["free"] == 0
    assert [m["id"] for m in p["order"]] == ["3", "2"]
    loaded.update(confirm(client, loaded, effects={"2": -3}).get_json())
    assert loaded["population"]["free"] == -13
    loaded.update(confirm(client, loaded, effects={"2": 0}).get_json())
    assert loaded["population"]["free"] == -10
    loaded.update(confirm(client, loaded).get_json())
    assert loaded["population"]["free"] is None and not loaded["population_inputs"]["confirmed_at"]


@pytest.mark.parametrize("bad", [True, 1.5, "12", 2**31, -(2**31), [], {}])
def test_bad_manual_values_are_refused(client, city, bad):
    loaded = incomplete(client, city)
    assert confirm(client, loaded, bad).status_code == 400
    assert confirm(client, loaded, effects={"2": bad}).status_code == 400


def test_only_unambiguous_missing_placed_effects_can_be_filled(client, city):
    loaded = incomplete(client, city)
    for key in ("1", "3", "4", "999"):
        assert confirm(client, loaded, effects={key: 30}).status_code == 400
    assert confirm(client, loaded, 30, source="trusted").status_code == 400
    city["cityData"]["duplicate"] = dict(city["cityData"]["producer"], x=10)
    loaded = load(client, city)
    assert confirm(client, loaded, effects={"2": 40}).status_code == 400


def test_population_change_invalidates_preview_and_older_forms(client, city, submitted):
    loaded = incomplete(client, city)
    body = dict(city_id=loaded["city_id"], edits={"remove": [3]})
    token = client.post("/api/edits/preview", json=body).get_json()["report"]["preview_id"]
    assert confirm(client, loaded, 0).status_code == 200
    assert confirm(client, loaded, 123).status_code == 409
    assert client.post("/api/optimize", json={**body, "preview_id": token}).status_code == 409
    assert client.put(f"/api/cities/{loaded['city_id']}/edits", json=body["edits"],
                      headers={"X-Preview-Id": token}).status_code == 409
    assert not submitted


def test_exact_restore_and_changed_upload_or_catalog(client, city, definitions, monkeypatch):
    loaded = incomplete(client, city)
    assert confirm(client, loaded, 3).status_code == 200
    restored = load(client, city)
    assert restored["population"]["free"] == 3
    assert confirm(client, loaded, 10).status_code == 409
    city["cityData"]["producer"]["era"] = "VirtualFuture"
    fresh = load(client, city)
    assert fresh["city_id"] == loaded["city_id"] and fresh["population"]["free"] is None
    assert confirm(client, restored, 1).status_code == 409
    assert confirm(client, fresh, 20).status_code == 200
    changed = {**definitions, "P_Test": dict(definitions["P_Test"], population_v1={"AllAge": -11})}
    monkeypatch.setattr(loader, "_bundled_catalog", lambda: changed)
    assert load(client, city)["population"]["free"] is None


def test_missing_great_building_correction_never_allows_storage(client, city):
    city["cityData"]["producer"].update(cityentity_id="X_Test", type="greatbuilding", level=12, bonuses=[])
    loaded = load(client, city)
    loaded.update(confirm(client, loaded, effects={"2": 40}).get_json())
    assert preview(client, loaded, remove=[3])["after"]["free"] == 40
    refused = client.post("/api/edits/preview", json=dict(city_id=loaded["city_id"], edits={"remove": [2]}))
    assert refused.status_code == 400
    city["cityData"]["producer"]["level"] = 13
    assert load(client, city)["population"]["free"] is None


def test_export_and_repack_honor_corrected_deficit(client, city, monkeypatch):
    city["cityData"]["producer"]["era"] = "FutureEra"
    cid, layout = export_city(client, city)
    loaded = load(client, city)
    assert confirm(client, loaded, effects={"2": 9}).status_code == 200
    lid = client.post("/api/layouts", json={"city_id": cid, "layout_json": layout}).get_json()["id"]
    body = dict(city_id=cid, layout=layout, population={"free": 4000})
    for resp in (client.get(f"/api/layouts/{lid}/export.v3"), client.post("/api/export/v3", json=body),
                 client.post("/api/repack", json=body)):
        assert resp.get_json()["population_shortfall"] == 1


def test_mixed_inputs_charge_the_corrected_copy_only_when_stored(client, city):
    del city["cityData"]["consumer"]["era"]
    city["cityData"]["consumer"]["cityentity_id"] = "W_Test"
    loaded = incomplete(client, city)
    loaded.update(confirm(client, loaded, free=10, effects={"3": -5}).get_json())
    assert loaded["population"]["unknown"] == ["2"]
    assert preview(client, loaded, remove=[3])["after"]["free"] == 15
    assert preview(client, loaded, remove=[2])["needs_proof"]


def test_manual_inputs_survive_desktop_reopen_without_changing_export(tmp_path, city):
    path = str(tmp_path / "saved.db")
    first = create_app(db_path=path).test_client()
    loaded = incomplete(first, city)
    cid = loaded["city_id"]
    assert confirm(first, loaded, 20).status_code == 200
    second = create_app(db_path=path).test_client()
    stored = second.get("/api/cities/" + cid).get_json()
    assert "population_inputs" not in stored
    assert stored["payload"] == city
    restored = load(second, stored["payload"])
    assert restored["population"]["free"] == 20
    assert restored["population_inputs"]["confirmed_at"]
    assert second.get("/api/cities/" + cid + "/export").get_json() == city


def test_complete_city_and_client_supplied_values_cannot_replace_known_effects(client, city):
    city["population_inputs"] = {"free": 999, "effects": {"3": 123}}
    loaded = load(client, city)
    assert "population_inputs" not in loaded and loaded["population"]["free"] == 30
    token = client.post("/api/edits/preview", json={"city_id": loaded["city_id"]}).get_json()["report"]["preview_id"]
    r = client.post("/api/cities/" + loaded["city_id"] + "/population",
                    json={"revision": token, "free": 999, "effects": {}})
    assert r.status_code == 400


def test_custom_population_per_copy_and_unknown_are_distinct(client, city, submitted):
    loaded = load(client, city)
    blank = dict(width=1, length=1)
    assert preview(client, loaded, add=[blank])["delta"] is None
    assert preview(client, loaded, add=[dict(blank, custom_population=0)])["delta"] == 0
    additions = [dict(blank, count=2, custom_population=-20), dict(blank, custom_population=10)]
    p = preview(client, loaded, add=additions)
    assert p["delta"] == -30 and p["after"]["free"] == 0
    assert [step["delta"] for step in p["order"]] == [10, -20, -20]
    body = dict(city_id=loaded["city_id"], edits={"add": additions})
    response = client.post("/api/optimize", json=body)
    assert response.status_code == 200
    assert [a["custom_population"] for a in response.get_json()["report"]["added"]] == [-20, -20, 10]
    additions[1]["custom_population"] = 9
    for route in ("optimize", "repack"):
        r = client.post("/api/" + route, json=body)
        assert r.status_code == 400 and r.get_json()["population_shortfall"] == 1
    assert len(submitted) == 1


@pytest.mark.parametrize("bad", [True, 1.5, "12", None, 2**31, -(2**31), [], {}])
def test_custom_population_is_strict(client, city, bad):
    body = dict(city_id=load(client, city)["city_id"],
                edits={"add": [dict(width=1, length=1, custom_population=bad)]})
    response = client.post("/api/edits/preview", json=body)
    assert response.status_code == 400 and "population" in response.get_json()["error"]


def test_custom_population_cannot_override_catalog_or_evade_limit(client, city, submitted):
    cid = load(client, city)["city_id"]
    for rows in ([dict(cityentity_id="P_Test", count=4, custom_population=100)],
                 [dict(width=1, length=1, count=500, custom_population=n) for n in (1, -1)]):
        r = client.post("/api/optimize", json=dict(city_id=cid, edits={"add": rows}))
        assert r.status_code == 400
        assert "population" in r.get_json()["error"] or r.get_json()["max_count"] == 999
    assert not submitted


def test_custom_population_with_confirmed_balance_and_restored_draft(client, city):
    loaded = incomplete(client, city)
    loaded.update(confirm(client, loaded, 20).get_json())
    edits = {"add": [dict(width=2, length=1, count=2, custom_population=-10)]}
    body = dict(city_id=loaded["city_id"], edits=edits)
    report = client.post("/api/edits/preview", json=body).get_json()["report"]
    assert report["population"]["after"]["free"] == 0
    url = f"/api/cities/{loaded['city_id']}/edits"
    headers = {"X-Preview-Id": report["preview_id"]}
    assert client.put(url, json=edits, headers=headers).status_code == 200
    edits["add"][0]["custom_population"] = -11
    r = client.post("/api/optimize", json=dict(body, preview_id=report["preview_id"]))
    assert r.status_code == 409
    edits["add"][0]["custom_population"] = -10
    restored = load(client, city)
    assert restored["edits"] == edits
    assert preview(client, restored, **restored["edits"])["delta"] == -20


def test_export_omits_custom_housing_and_rechecks_shortage(client, city):
    cid, layout = export_city(client, city)
    del layout["buildings"]["2"]
    layout["buildings"]["4"] = [12, 0, 1, 1]
    layout.update(to_store=[{"entity_id": 2}], added=[
        dict(entity_id=4, cityentity_id="custom", width=1, length=1, custom_population=40)])
    lid = client.post("/api/layouts", json={"city_id": cid, "k": 1, "achieved": 0,
                      "layout_json": layout, "roads_count": 0}).get_json()["id"]
    for response in (client.post("/api/export/v3", json=dict(city_id=cid, layout=layout)),
                     client.get(f"/api/layouts/{lid}/export.v3")):
        assert response.status_code == 400 and response.get_json()["population_shortfall"] == 10
    layout["added"][0]["cityentity_id"] = "P_Test"
    assert client.post("/api/export/v3", json=dict(city_id=cid, layout=layout)).get_json()["population_shortfall"] == 20


def test_custom_population_all_999_copies_are_counted(client, city, definitions):
    city["mapData"] = [dict(width=40, length=40)]
    definitions["R_Test1"]["population_v1"]["IronAge"] = 1009
    plan = preview(client, load(client, city), add=[
        dict(width=1, length=1, count=500, custom_population=-1),
        dict(width=1, length=1, count=499, custom_population=-1)])
    assert plan["delta"] == -999 and plan["after"]["free"] == 0
    assert len({move["id"] for move in plan["order"]}) == 999
