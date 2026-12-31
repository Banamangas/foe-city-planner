import json
import time
import io
import pytest

flask = pytest.importorskip("flask")
from webapp.app import create_app


@pytest.fixture()
def client():
    app = create_app(db_path=":memory:")
    app.config.update(TESTING=True)
    return app.test_client()


def _slim_payload():
    return {
        "CityMapData": {},
        "UnlockedAreas": [{"x": 0, "y": 0, "width": 4, "length": 4}],
        "CityEntities": {},
    }


def _combined_payload():
    return {
        "CityMapData": {
            "th1": {"id": 1, "type": "main_building", "x": 0, "y": 0,
                    "cityentity_id": "R_MultiAge_CityHall", "name": "Town Hall"}
        },
        "UnlockedAreas": [{"x": 0, "y": 0, "width": 6, "length": 6}],
        "CityEntities": {
            "R_MultiAge_CityHall": {"id": "R_MultiAge_CityHall", "width": 7, "length": 7,
                                    "name": "Town Hall", "requirements": {}}
        },
    }


def test_api_load_with_json_body(client):
    r = client.post("/api/load", json=_combined_payload())
    assert r.status_code == 200
    body = r.get_json()
    assert "city_id" in body
    assert isinstance(body["buildings"], list)
    assert any(b["is_townhall"] for b in body["buildings"])
    assert "region_cells" in body
    assert "road_estimate" in body
    assert "map_view" in body
    assert isinstance(body["stats"]["roads"], int)
    assert body["checks"]["unconnected"] == body["stats"]["unconnected"]
    assert isinstance(body["checks"]["loose_chain_pieces"], list)


def test_api_load_bad_json_returns_400(client):
    r = client.post("/api/load", data=b"not json", content_type="application/json")
    assert r.status_code == 400
    assert r.is_json
    assert "error" in r.get_json()


def test_api_load_dedup_by_hash(client):
    payload = _combined_payload()
    r1 = client.post("/api/load", json=payload)
    r2 = client.post("/api/load", json=payload)
    assert r1.get_json()["city_id"] == r2.get_json()["city_id"]


def test_api_optimize_returns_job_id(client):
    r_load = client.post("/api/load", json=_combined_payload())
    city_id = r_load.get_json()["city_id"]
    r = client.post("/api/optimize", json={"city_id": city_id, "time_box": 1.0})
    assert r.status_code == 200
    assert "job_id" in r.get_json()


def test_api_optimize_without_load_returns_400(client):
    r = client.post("/api/optimize", json={"city_id": "nonexistent", "time_box": 1.0})
    assert r.status_code == 400
    assert "error" in r.get_json()


def test_api_optimize_defaults_to_validated_worker_config(client, monkeypatch):
    """/api/optimize's defaults must match this session's validated config
    (tasks/lessons.md 2026-07-19/20 + 2026-07-20/21): workers=6/probe_workers=2
    (not 16 total CP-SAT threads, which reproducibly regresses the walk via
    contention) and concurrent_levels=4 (a reproducible, no-downside speed
    win) -- not silently left at the old, untested workers=4/probe_workers=4
    defaults."""
    import webapp.app as app_mod
    captured = []
    def spy_submit(self, layout, **kwargs):
        captured.append(kwargs)
        return "fake-job-id"
    monkeypatch.setattr(app_mod.JobManager, "submit", spy_submit)
    _fake_machine(monkeypatch, workers=6, probe_workers=2)

    r_load = client.post("/api/load", json=_combined_payload())
    city_id = r_load.get_json()["city_id"]
    r = client.post("/api/optimize", json={"city_id": city_id, "time_box": 1.0})
    assert r.status_code == 200
    assert captured, "JobManager.submit was never called"
    assert captured[0]["workers"] == 6
    assert captured[0]["probe_workers"] == 2
    assert captured[0]["concurrent_levels"] == 4


def _fake_machine(monkeypatch, **info):
    import foeopt.machine as machine
    def fake(all_cores=False):
        base = {"workers": 3, "probe_workers": 2, "threads": 6, "logical_cpus": 8,
                "reduced": True, "warn": False, "rebase_first": 20.0}
        if all_cores:
            base.update(workers=4, threads=8)
        return dict(base, **info)
    monkeypatch.setattr(machine, "machine_info", fake)


def test_api_options_reports_the_machine(client):
    r = client.get("/api/options")
    assert r.get_json()["machine"]["workers"] >= 1


def test_api_optimize_sizes_workers_to_the_machine(client, monkeypatch):
    import webapp.app as app_mod
    _fake_machine(monkeypatch)
    captured = []
    def spy_submit(self, layout, **kwargs):
        captured.append(kwargs)
        return "fake-job-id"
    monkeypatch.setattr(app_mod.JobManager, "submit", spy_submit)
    city_id = client.post("/api/load", json=_combined_payload()).get_json()["city_id"]
    r = client.post("/api/optimize", json={"city_id": city_id, "time_box": 1.0})
    assert r.status_code == 200
    assert (captured[0]["workers"], captured[0]["probe_workers"]) == (3, 2)


def test_api_optimize_explicit_workers_beat_the_machine(client, monkeypatch):
    import webapp.app as app_mod
    _fake_machine(monkeypatch)
    captured = []
    def spy_submit(self, layout, **kwargs):
        captured.append(kwargs)
        return "fake-job-id"
    monkeypatch.setattr(app_mod.JobManager, "submit", spy_submit)
    city_id = client.post("/api/load", json=_combined_payload()).get_json()["city_id"]
    r = client.post("/api/optimize", json={"city_id": city_id, "time_box": 1.0,
                                           "workers": 5})
    assert r.status_code == 200
    assert (captured[0]["workers"], captured[0]["probe_workers"]) == (5, 2)


def test_api_optimize_worker_config_still_overridable(client, monkeypatch):
    """Explicit request params must still override the new defaults."""
    import webapp.app as app_mod
    captured = []
    def spy_submit(self, layout, **kwargs):
        captured.append(kwargs)
        return "fake-job-id"
    monkeypatch.setattr(app_mod.JobManager, "submit", spy_submit)

    r_load = client.post("/api/load", json=_combined_payload())
    city_id = r_load.get_json()["city_id"]
    r = client.post("/api/optimize", json={
        "city_id": city_id, "time_box": 1.0,
        "workers": 8, "probe_workers": 1, "concurrent_levels": 1,
    })
    assert r.status_code == 200
    assert captured[0]["workers"] == 8
    assert captured[0]["probe_workers"] == 1
    assert captured[0]["concurrent_levels"] == 1


def test_api_stop_unknown_job(client):
    r = client.post("/api/stop/nonexistent")
    assert r.status_code == 404


def test_api_cities_list(client):
    client.post("/api/load", json=_combined_payload())
    r = client.get("/api/cities")
    assert r.status_code == 200
    cities = r.get_json()
    assert len(cities) >= 1
    assert "id" in cities[0]


def test_api_cities_get(client):
    r_load = client.post("/api/load", json=_combined_payload())
    city_id = r_load.get_json()["city_id"]
    r = client.get(f"/api/cities/{city_id}")
    assert r.status_code == 200
    body = r.get_json()
    assert body["id"] == city_id
    assert "buildings" in body
    assert "region_cells" in body


def test_api_cities_get_not_found(client):
    r = client.get("/api/cities/nonexistent")
    assert r.status_code == 404


def test_api_cities_export(client):
    r_load = client.post("/api/load", json=_combined_payload())
    city_id = r_load.get_json()["city_id"]
    r = client.get(f"/api/cities/{city_id}/export")
    assert r.status_code == 200
    assert r.mimetype == "application/json"
    data = json.loads(r.data)
    assert "CityMapData" in data or "entities" in data


def test_api_layouts_crud(client):
    r_load = client.post("/api/load", json=_combined_payload())
    city_id = r_load.get_json()["city_id"]
    layout_data = {"k": 92, "achieved": 79, "roads": [[0, 1]], "buildings": {"1": [0, 0, 2, 2]}}
    r_save = client.post("/api/layouts", json={
        "city_id": city_id, "k": 92, "achieved": 79,
        "layout_json": layout_data, "roads_count": 79,
    })
    assert r_save.status_code == 200
    layout_id = r_save.get_json()["id"]

    r_get = client.get(f"/api/layouts/{layout_id}")
    assert r_get.status_code == 200
    assert r_get.get_json()["k"] == 92

    r_list = client.get("/api/layouts")
    assert r_list.status_code == 200
    assert len(r_list.get_json()) >= 1

    r_del = client.delete(f"/api/layouts/{layout_id}")
    assert r_del.status_code == 200
    assert client.get(f"/api/layouts/{layout_id}").status_code == 404


def test_api_load_raw_fallback(client):
    payload = json.dumps(_combined_payload()).encode()
    r = client.post("/api/load/raw", data={"city": (io.BytesIO(payload), "city.json")},
                    content_type="multipart/form-data")
    assert r.status_code == 200
    body = r.get_json()
    assert "city_id" in body
    assert len(body["buildings"]) > 0


def test_old_routes_still_served(client):
    r = client.get("/")
    assert r.status_code == 200


def test_api_load_includes_the_instance_screen(client):
    """A city load must carry the screen so the UI can warn BEFORE a run.
    FR24 cost 13 core-hours across 1182 probes before this existed."""
    r = client.post("/api/load", json=_combined_payload())
    assert r.status_code == 200
    screen = r.get_json().get("screen")
    assert screen is not None, "load response must include the instance screen"
    for key in ("verdict", "reason", "road_pressure", "consumers", "slack"):
        assert key in screen
    assert screen["verdict"] in ("LIKELY", "UNCERTAIN", "UNLIKELY", "INFEASIBLE")
    assert screen["reason"], "the verdict must explain itself to the user"


def test_api_options_serves_the_best_known_preset(client):
    """The record-holding configuration must be one click away, not folklore."""
    presets = client.get("/api/options").get_json()["presets"]
    assert "best" in presets
    best = presets["best"]
    assert best["pattern_family"] == "nonuniform"
    assert best["quality_index_band"] == "3,4"
    names = {s["name"] for s in client.get("/api/options").get_json()["options"]}
    for key in best:
        assert key in names, f"preset sets unknown option {key!r}"


def test_best_preset_values_are_all_accepted_by_the_parser(client):
    """A preset that the option parser would reject is worse than none."""
    from webapp.params import BEST_PRESET, parse_options
    parsed = parse_options(dict(BEST_PRESET))
    assert parsed["pattern_family"] == "nonuniform"
    assert parsed["quality_index_band"] == "3,4"


def test_runner_translates_ui_strings_to_search_arguments():
    """The UI sends 'off'/'3,4'/'12-18'; RoadsFirstSearch wants None/tuples."""
    from webapp.runner import _parse_range, _parse_pitches
    assert _parse_range("off") is None
    assert _parse_range("") is None
    assert _parse_range("3,4") == (3, 4)
    assert _parse_pitches("off") is None
    assert _parse_pitches("12-18") == (12, 13, 14, 15, 16, 17, 18)


def test_best_preset_probe_limit_cannot_overrun_a_short_time_box():
    """The k-walk checks its deadline only AFTER a probe returns, so a
    probe_limit at or above the time box makes the run overrun its promise --
    measured 2.43x at a 120s box with probe_limit=300. The preset must stay well
    under a typical user budget."""
    from webapp.params import BEST_PRESET, DEFAULTS
    limit = BEST_PRESET.get("probe_limit", DEFAULTS["probe_limit"])
    assert limit <= 60.0, (
        f"BEST_PRESET probe_limit={limit}s overruns short boxes; measured "
        "10/20/40s all reach identical quality at 1.01x the box")


def test_best_preset_seed_polish_cannot_overrun_the_time_box():
    """_apply_seed_polish runs after the walk and loops sequentially over seeds
    with no deadline check, so it is bounded by its own parameter rather than the
    remaining budget. Measured at a 120s box: seed_polish=12 took 281s (2.34x)
    and bought one road over seed_polish=0 at 127s (1.06x)."""
    from webapp.params import BEST_PRESET, DEFAULTS
    sp = BEST_PRESET.get("seed_polish", DEFAULTS["seed_polish"])
    limit = BEST_PRESET.get("probe_limit", DEFAULTS["probe_limit"])
    # worst case added time is sp * probe_limit, on top of the whole time box
    assert sp * limit <= 60.0, (
        f"BEST_PRESET seed_polish={sp} at probe_limit={limit}s can add "
        f"{sp * limit:.0f}s beyond the box")


def test_api_optimize_keep_unconnected_filters_to_road_buildings(client, monkeypatch):
    """Ids removed by the edits, decorations and unknown ids are dropped; a
    road-needing building of the city is kept off the road."""
    import webapp.app as app_mod
    from tests.test_api_edits import _payload
    captured = []

    def spy_submit(self, layout, **kwargs):
        captured.append(kwargs)
        return "fake-job-id"
    monkeypatch.setattr(app_mod.JobManager, "submit", spy_submit)
    city_id = client.post("/api/load", json=_payload()).get_json()["city_id"]

    r = client.post("/api/optimize", json={"city_id": city_id, "time_box": 1.0})
    assert r.status_code == 200 and captured[-1]["off_road"] == frozenset()

    r = client.post("/api/optimize", json={"city_id": city_id, "time_box": 1.0,
                                           "edits": {"remove": [2]},
                                           "keep_unconnected": [2, 3]})
    assert r.status_code == 200, r.get_json()
    assert captured[-1]["off_road"] == frozenset()

    r = client.post("/api/optimize", json={"city_id": city_id, "time_box": 1.0,
                                           "keep_unconnected": [2, 3, 999]})
    assert r.status_code == 200, r.get_json()
    assert captured[-1]["off_road"] == frozenset({2})

    r = client.post("/api/optimize", json={"city_id": city_id, "time_box": 1.0,
                                           "keep_unconnected": "2"})
    assert r.status_code == 400


def _v3_with_unknowns():
    from tests.test_loader_v3 import _city
    data = _city()
    for i, cid, x in ((7, "W_Zzz_A", 8), (8, "W_Zzz_A", 10), (9, "W_Zzz_B", 12)):
        data["cityData"][str(i)] = {"id": i, "cityentity_id": cid,
                                    "type": "generic_building", "x": x, "y": 9}
    return data


_CUSTOM = {"W_Zzz_A": {"width": 2, "length": 3, "road": 1},
           "W_Zzz_B": {"width": 1, "length": 1, "road": 0}}


def test_unknown_buildings_are_a_422_with_counts(client):
    r = client.post("/api/load", json=_v3_with_unknowns())
    assert r.status_code == 422
    assert r.get_json()["unknown_buildings"] == [
        {"cityentity_id": "W_Zzz_A", "count": 2}, {"cityentity_id": "W_Zzz_B", "count": 1}]


def test_custom_buildings_resolve_and_survive_reload(client):
    body = {**_v3_with_unknowns(), "custom_buildings": _CUSTOM}
    r = client.post("/api/load", json=body)
    assert r.status_code == 200, r.get_json()
    j = r.get_json()
    a = [b for b in j["buildings"] if b["cityentity_id"] == "W_Zzz_A"]
    assert len(a) == 2 and {(b["width"], b["length"]) for b in a} == {(2, 3)}
    # the cached payload keeps the definitions: a plain re-read resolves them
    assert client.get(f"/api/cities/{j['city_id']}/export").status_code == 200


def test_custom_buildings_via_raw_upload(client):
    r = client.post("/api/load/raw", data={
        "city": (io.BytesIO(json.dumps(_v3_with_unknowns()).encode()), "c.json"),
        "custom_buildings": json.dumps(_CUSTOM)}, content_type="multipart/form-data")
    assert r.status_code == 200, r.get_json()
    r = client.post("/api/load/raw", data={
        "city": (io.BytesIO(json.dumps(_v3_with_unknowns()).encode()), "c.json")},
        content_type="multipart/form-data")
    assert r.status_code == 422


@pytest.mark.parametrize("bad", [
    {"width": 0, "length": 2, "road": 0}, {"width": 21, "length": 2, "road": 0},
    {"width": 2, "length": 2, "road": 3}, {"width": "2", "length": 2, "road": 0}])
def test_bad_custom_building_is_a_400(client, bad):
    body = {**_v3_with_unknowns(), "custom_buildings": {**_CUSTOM, "W_Zzz_A": bad}}
    assert client.post("/api/load", json=body).status_code == 400


def test_custom_building_for_an_absent_id_is_a_400(client):
    body = {**_v3_with_unknowns(), "custom_buildings": {**_CUSTOM, "W_Nope": _CUSTOM["W_Zzz_B"]}}
    assert client.post("/api/load", json=body).status_code == 400


def test_v3_with_custom_buildings_exports(client):
    from foeopt.loader import load_layout_from_dict
    from tests.test_export_v3 import _v3
    from webapp.runner import layout_to_dict
    src = _v3()
    for i, cid, x in ((7, "W_Zzz_A", 8), (8, "W_Zzz_B", 10)):
        ent = {"id": i, "cityentity_id": cid, "type": "generic_building",
               "x": x, "y": 11, "era": "IronAge"}
        src["cityData"][str(i)] = ent
        src["mapBuildings"].append({"metaId": cid, "x": x, "y": 11,
                                    "era": "IronAge", "custom": False})
    r = client.post("/api/load", json={**src, "custom_buildings": _CUSTOM})
    assert r.status_code == 200, r.get_json()
    cid = r.get_json()["city_id"]
    payload = client.get(f"/api/cities/{cid}").get_json()["payload"]
    lay = layout_to_dict(load_layout_from_dict(payload))
    r = client.post("/api/export/v3", json={"city_id": cid, "layout": lay})
    assert r.status_code == 200, r.data[:300]
    meta = {m["metaId"] for m in json.loads(r.data)["mapBuildings"]}
    assert {"W_Zzz_A", "W_Zzz_B"} <= meta


def test_partial_custom_buildings_list_only_the_remaining_unknowns(client):
    body = {**_v3_with_unknowns(), "custom_buildings": {"W_Zzz_A": _CUSTOM["W_Zzz_A"]}}
    r = client.post("/api/load", json=body)
    assert r.status_code == 422
    assert r.get_json()["unknown_buildings"] == [{"cityentity_id": "W_Zzz_B", "count": 1}]


# --- wizard additions: language, exportable flag, stored-first catalog ---

_FR_ID = "W_MultiAge_GR25A2"


def _real_names():
    from foeopt.catalog import Catalog
    from foeopt.loader import city_catalog_defs
    cat = Catalog(city_catalog_defs({}))
    return cat.name(_FR_ID, "en"), cat.name(_FR_ID, "fr")


def _name_of(resp_json, cid=_FR_ID):
    return next(b["name"] for b in resp_json["buildings"] if b["cityentity_id"] == cid)


def test_load_lang_fr_localizes_names(client):
    from tests.test_export_v3 import _v3
    en, fr = _real_names()
    assert en != fr
    got_en = client.post("/api/load?lang=en", json=_v3()).get_json()
    got_fr = client.post("/api/load?lang=fr", json=_v3()).get_json()
    assert _name_of(got_en) == en and _name_of(got_fr) == fr


def test_load_reports_exportable(client):
    from tests.test_export_v3 import _v3
    assert client.post("/api/load", json=_v3()).get_json()["exportable"] is True
    assert client.post("/api/load", json=_combined_payload()).get_json()["exportable"] is False


def test_catalog_stored_first(client):
    from tests.test_export_v3 import _v3
    src = _v3()
    src["storedBuildings"] = [{"metaId": _FR_ID, "x": 0, "y": 0}, {"metaId": _FR_ID}]
    cid = client.post("/api/load", json=src).get_json()["city_id"]
    rows = client.get(f"/api/catalog?q=&city_id={cid}").get_json()["results"]
    assert rows[0]["id"] == _FR_ID and rows[0]["stored"] == 2
    assert len(rows) > 1 and all(r["stored"] == 0 for r in rows[1:])
    assert all(r["stored"] == 0 for r in client.get("/api/catalog?q=a").get_json()["results"])


def test_catalog_lang_fr(client):
    en, fr = _real_names()
    rows = client.get("/api/catalog", query_string={"q": en.lower(), "lang": "en"}).get_json()["results"]
    assert [r["name"] for r in rows if r["id"] == _FR_ID] == [en]
    rows = client.get("/api/catalog", query_string={"q": fr.lower(), "lang": "fr"}).get_json()["results"]
    assert [r["name"] for r in rows if r["id"] == _FR_ID] == [fr]


def _spy(monkeypatch):
    import webapp.app as app_mod
    captured = []
    def spy_submit(self, layout, **kwargs):
        captured.append(kwargs)
        return "fake-job-id"
    monkeypatch.setattr(app_mod.JobManager, "submit", spy_submit)
    return captured


def test_api_optimize_small_machine_polishes_first(client, monkeypatch):
    _fake_machine(monkeypatch)
    captured = _spy(monkeypatch)
    city_id = client.post("/api/load", json=_combined_payload()).get_json()["city_id"]
    assert client.post("/api/optimize", json={"city_id": city_id, "time_box": 1.0}).status_code == 200
    assert captured[0]["rebase_first"] == 20.0


def test_api_optimize_explicit_rebase_first_wins(client, monkeypatch):
    _fake_machine(monkeypatch)
    captured = _spy(monkeypatch)
    city_id = client.post("/api/load", json=_combined_payload()).get_json()["city_id"]
    r = client.post("/api/optimize", json={"city_id": city_id, "time_box": 1.0,
                                           "rebase_first": 0})
    assert r.status_code == 200 and captured[0]["rebase_first"] == 0.0


def test_api_optimize_all_cores(client, monkeypatch):
    _fake_machine(monkeypatch)
    captured = _spy(monkeypatch)
    city_id = client.post("/api/load", json=_combined_payload()).get_json()["city_id"]
    r = client.post("/api/optimize", json={"city_id": city_id, "time_box": 1.0,
                                           "all_cores": True})
    assert r.status_code == 200 and captured[0]["workers"] == 4
    r = client.post("/api/optimize", json={"city_id": city_id, "all_cores": "yes"})
    assert r.status_code == 400


def test_castle_level_changes_only_army_and_is_not_saved(client, monkeypatch):
    from foeopt import efficiency

    city_id = client.post("/api/load", json=_combined_payload()).get_json()["city_id"]
    monkeypatch.setattr(efficiency, "active", lambda: {"boosts": {}})
    monkeypatch.setattr(efficiency, "project", lambda *args: {
        "metrics": [], "era": "IronAge", "buildings": {}})
    url = f"/api/cities/{city_id}/production"
    original = client.get(url).get_json()
    assert original["army"]["castle_bonus"] is None
    changed = client.get(url + "?castle_level=11").get_json()
    combat = changed.pop("army")
    assert combat["castle_bonus"] == 30
    assert combat["totals"]["all"]["Red Attack"] == 30
    assert combat["totals"]["guild_raids"]["Red Attack"] == 0
    assert client.get(url).get_json() == original
    assert changed == {k: v for k, v in original.items() if k != "army"}
    for level in ("-1", "21", "1.5", "false", ""):
        assert client.get(url + "?castle_level=" + level).status_code == 400


def _repack_body(client):
    from foeopt.loader import load_layout_from_dict
    from webapp.collector import layout_to_dict
    city = _combined_payload()
    city["UnlockedAreas"] = [{"x": 0, "y": 0, "width": 9, "length": 9}]     # the Town Hall fits
    city_id = client.post("/api/load", json=city).get_json()["city_id"]
    return {"city_id": city_id, "layout": layout_to_dict(load_layout_from_dict(city)), "seconds": 10}


def test_repack_rebuilds_the_layout_on_the_cached_city(client, monkeypatch):
    from webapp.collector import layout_to_dict
    from webapp.runner import JobBusy, JobManager
    calls = []
    monkeypatch.setattr(JobManager, "submit_repack",
                        lambda self, source, reference, **kw: calls.append((source, reference, kw)) or "j1")
    body = _repack_body(client)
    r = client.post("/api/repack", json={**body, "seed": 5})
    assert r.status_code == 200 and r.get_json() == {"job_id": "j1"}
    source, reference, kw = calls[0]
    assert layout_to_dict(source) == body["layout"]
    assert len(source.buildings) == len(reference.buildings)
    assert kw["seconds"] == 10 and kw["seed"] == 5 and kw["edit_info"] is None

    def busy(self, *a, **kw):
        raise JobBusy("j0")
    monkeypatch.setattr(JobManager, "submit_repack", busy)
    r = client.post("/api/repack", json=body)
    assert r.status_code == 409 and r.get_json()["active_job_id"] == "j0"


def test_repack_refuses_bad_requests(client):
    body = _repack_body(client)
    some = next(iter(body["layout"]["buildings"]))
    off_map = {**body["layout"], "buildings": {**body["layout"]["buildings"], some: [900, 900, 1, 1]}}
    for bad in ([], {}, {**body, "city_id": "nope"}, {**body, "seconds": 5}, {**body, "seconds": True},
                {**body, "seconds": 9999}, {**body, "seed": "x"}, {**body, "military": "x"},
                {**body, "keep_unconnected": ["1"]}, {**body, "edits": []}, {**body, "layout": None},
                {**body, "layout": off_map}):
        r = client.post("/api/repack", json=bad)
        assert r.status_code == 400 and r.get_json()["error"], bad


def test_map_recovers_catalog_type_without_changing_solver_building(client):
    data = _combined_payload()
    data["UnlockedAreas"][0].update(width=10, length=10)
    data["CityMapData"]["house"] = {"id": 2, "type": "generic_building",
                                    "cityentity_id": "W_House", "x": 8, "y": 0}
    data["CityEntities"]["W_House"] = {"width": 1, "length": 1, "type": "residential"}
    city = client.post("/api/load", json=data).get_json()
    assert next(b for b in city["map_view"]["buildings"] if b["id"] == 2)["type"] == "residential"
    assert next(b for b in city["buildings"] if b["entity_id"] == 2)["type"] == "generic_building"
