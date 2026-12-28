"""Plan E API: /api/catalog, /api/edits/preview, /api/optimize with edits,
per-city edit persistence."""
import pytest

flask = pytest.importorskip("flask")
from webapp.app import create_app  # noqa: E402


@pytest.fixture()
def client():
    app = create_app(db_path=":memory:")
    app.config.update(TESTING=True)
    return app.test_client()


def _ent(i, cid, x, y, t="residential"):
    return {"id": i, "type": t, "x": x, "y": y, "cityentity_id": cid}


def _payload():
    lp = [{"chainId": "farm", "linkPositions": [
        {"topLeftPoint": {"x": 2}, "bottomRightPoint": {"x": 2, "y": 1}}]}]
    lp1 = [{"chainId": "farm", "linkPositions": [
        {"topLeftPoint": {"x": 1}, "bottomRightPoint": {"x": 1, "y": 1}}]}]
    cmd = {"th": _ent(1, "TH", 0, 0, "main_building"),
           "h": _ent(2, "HOUSE", 2, 0), "d": _ent(3, "DECO", 5, 0, "decoration"),
           "f": _ent(10, "FARM", 7, 0), "p1": _ent(11, "FIELD", 9, 0, "decoration")}
    for x in range(12):
        cmd[f"r{x}"] = _ent(100 + x, "ROAD", x, 2, "street")
    return {
        "CityMapData": cmd,
        "UnlockedAreas": [{"x": 0, "y": 0, "width": 12, "length": 8}],
        "CityEntities": {
            "TH": {"name": "Town Hall", "width": 2, "length": 2, "type": "main_building"},
            "HOUSE": {"name": "House", "width": 2, "length": 2, "type": "residential",
                      "requirements": {"street_connection_level": 1}},
            "DECO": {"name": "Deco", "width": 1, "length": 1, "type": "decoration"},
            "ROAD": {"name": "Road", "width": 1, "length": 1, "type": "street"},
            "FARM": {"name": "Farmhouse", "width": 2, "length": 2, "type": "residential",
                     "requirements": {"street_connection_level": 1}, "abilities": lp},
            "FIELD": {"name": "Farm field", "width": 1, "length": 2, "type": "decoration",
                      "abilities": lp1},
        },
    }


@pytest.fixture()
def city_id(client):
    r = client.post("/api/load", json=_payload())
    assert r.status_code == 200, r.get_json()
    return r.get_json()["city_id"]


@pytest.fixture()
def spy(monkeypatch):
    import webapp.app as app_mod
    calls = []

    def fake_submit(self, layout, **kwargs):
        calls.append((layout, kwargs))
        return "fake-job"
    monkeypatch.setattr(app_mod.JobManager, "submit", fake_submit)
    return calls


def test_load_summary_has_chain_fields(client):
    body = client.post("/api/load", json=_payload()).get_json()
    by = {b["entity_id"]: b for b in body["buildings"]}
    assert by[10]["is_chain_head"] is True and by[10]["chain_id"] == "farm"
    assert by[11]["is_chain_head"] is False
    assert body["edits"] is None
    assert all("id" in b for b in body["map_view"]["buildings"])


def test_catalog_search_city_and_bundled(client, city_id):
    rows = client.get(f"/api/catalog?q=farm&city_id={city_id}").get_json()["results"]
    ids = [r["id"] for r in rows]
    assert "FARM" in ids and "FIELD" in ids
    farm = next(r for r in rows if r["id"] == "FARM")
    assert farm == {"id": "FARM", "name": "Farmhouse", "type": "residential", "width": 2,
                    "length": 2, "needs_road": True, "road_level": 1, "chain_id": "farm",
                    "is_chain_head": True, "stored": 0}
    roads = client.get(f"/api/catalog?q=road&city_id={city_id}").get_json()["results"]
    assert "ROAD" not in [r["id"] for r in roads]                   # streets hidden
    big = client.get("/api/catalog?q=a").get_json()["results"]      # bundled catalog only
    assert 0 < len(big) <= 30
    assert all(r["type"] not in ("street", "main_building", "off_grid") for r in big)
    assert client.get("/api/catalog?q=").get_json()["results"] == []
    assert client.get("/api/catalog?q=x&city_id=nope").status_code == 404


def test_unedited_optimize_unchanged(client, city_id, spy):
    r1 = client.post("/api/optimize", json={"city_id": city_id, "time_box": 5})
    r2 = client.post("/api/optimize", json={"city_id": city_id, "time_box": 5,
                                            "edits": {"remove": [], "add": []}})
    assert r1.status_code == r2.status_code == 200
    (l1, k1), (l2, k2) = spy
    assert k1 == k2 and "edit_info" not in k1
    assert set(r1.get_json()) == {"job_id", "options"}
    assert [b.entity_id for b in l1.buildings] == [b.entity_id for b in l2.buildings]


def test_optimize_with_edits(client, city_id, spy):
    edits = {"remove": [3], "add": [{"cityentity_id": "HOUSE", "count": 1},
                                    {"width": 1, "length": 1, "name": "Statue"}]}
    r = client.post("/api/optimize", json={"city_id": city_id, "time_box": 5, "edits": edits})
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert body["edits"] == edits
    rep = body["report"]
    assert [s["entity_id"] for s in rep["to_store"]] == [3]
    assert rep["seed"]["possible"] is True
    (layout, kw), = spy
    ids = {b.entity_id for b in layout.buildings}
    assert 3 not in ids and len(ids) == 5 + 2 - 1
    assert kw["edit_info"]["to_store"][0]["entity_id"] == 3
    assert {a["name"] for a in kw["edit_info"]["added"]} == {"House", "Statue"}
    # the same options as an unedited request
    client.post("/api/optimize", json={"city_id": city_id, "time_box": 5})
    assert {k: v for k, v in kw.items() if k != "edit_info"} == spy[1][1]


def test_optimize_edit_errors(client, city_id, spy):
    def post(edits):
        return client.post("/api/optimize", json={"city_id": city_id, "edits": edits})
    r = post({"remove": [12345]})
    assert r.status_code == 400 and r.get_json()["unknown_ids"] == [12345]
    assert post({"remove": [1]}).status_code == 400                     # Town Hall
    r = post({"add": [{"cityentity_id": "NOPE"}]})
    assert r.status_code == 400 and r.get_json()["unknown_entity"] == "NOPE"
    r = post({"add": [{"width": 20, "length": 20}]})
    assert r.status_code == 400 and "do not fit" in r.get_json()["error"]
    assert r.get_json()["space"]["overflow"] > 0
    assert post("remove everything").status_code == 400
    assert spy == []


def test_add_patch_link_to(client, city_id, spy):
    # one farm: automatic link
    r = client.post("/api/edits/preview", json={
        "city_id": city_id, "edits": {"add": [{"cityentity_id": "FIELD"}]}})
    assert r.status_code == 200
    assert r.get_json()["report"]["added"][0]["link_to"] == 10
    # two farms: link_to required, candidates listed
    r = client.post("/api/edits/preview", json={
        "city_id": city_id, "edits": {"add": [{"cityentity_id": "FARM"},
                                              {"cityentity_id": "FIELD"}]}})
    assert r.status_code == 400
    body = r.get_json()
    assert body["link_to_required"] is True
    assert 10 in {c["entity_id"] for c in body["candidates"]}


def test_preview_reports_chain_reattach(client, city_id):
    # farm 10 + field 11: removing the main stores the field
    r = client.post("/api/edits/preview", json={"city_id": city_id,
                                                "edits": {"remove": [10]}})
    rep = r.get_json()["report"]
    assert {s["entity_id"] for s in rep["to_store"]} == {10, 11}
    assert rep["cascades"][0]["relink_candidates"] == []


def test_edits_persist_with_city(client, city_id):
    edits = {"remove": [3], "add": []}
    assert client.put(f"/api/cities/{city_id}/edits", json=edits).status_code == 200
    assert client.get(f"/api/cities/{city_id}").get_json()["edits"] == edits
    again = client.post("/api/load", json=_payload()).get_json()   # re-upload keeps them
    assert again["edits"] == edits
    assert client.put("/api/cities/nope/edits", json=edits).status_code == 404


def _loose_city(client):
    p = _payload()
    p["CityMapData"]["p1"]["y"] = 4     # the field leaves the farm's link slot
    r = client.post("/api/load", json=p)
    assert r.status_code == 200
    return r.get_json()["city_id"]


def test_preview_relinks_loose_pieces_by_default(client):
    cid = _loose_city(client)
    rep = client.post("/api/edits/preview", json={"city_id": cid}).get_json()["report"]
    assert [r["entity_id"] for r in rep["relinked"]] == [11]
    assert rep["relinked"][0]["main"] == 10
    off = client.post("/api/edits/preview",
                      json={"city_id": cid, "relink_chains": False}).get_json()["report"]
    assert off["relinked"] == []


def test_optimize_without_edits_relinks_loose_pieces(client, spy):
    cid = _loose_city(client)
    r = client.post("/api/optimize", json={"city_id": cid, "time_box": 5})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["report"]["relinked"][0]["entity_id"] == 11
    r2 = client.post("/api/optimize", json={"city_id": cid, "time_box": 5,
                                            "relink_chains": False})
    assert set(r2.get_json()) == {"job_id", "options"}


def test_catalog_refresh_replaces_cached_definitions(client, city_id, monkeypatch):
    from foeopt import loader

    path = f"/api/catalog?q=unique_refresh&city_id={city_id}"
    assert client.get(path).get_json()["results"] == []
    updated = {**loader._bundled_catalog(),
               "unique_refresh": {"name": "New", "type": "residential", "width": 1, "length": 1}}
    monkeypatch.setattr(loader, "_bundled_catalog", lambda: updated)
    assert [r["id"] for r in client.get(path).get_json()["results"]] == ["unique_refresh"]


def test_catalog_reuses_payload_until_the_same_city_is_reloaded(client, monkeypatch):
    from tests.test_export_v3 import _v3
    from webapp.cache import CityCache

    data = _v3()
    saved = {"metaId": "W_MultiAge_GR25A2"}
    data["storedBuildings"] = [saved]
    cid = client.post("/api/load", json=data).get_json()["city_id"]
    calls = []
    original = CityCache.get_city

    def counted(self, key):
        calls.append(key)
        return original(self, key)

    monkeypatch.setattr(CityCache, "get_city", counted)
    url = f"/api/catalog?city_id={cid}&q=GR25A2"
    assert client.get(url).get_json()["results"][0]["stored"] == 1
    assert client.get(url + "&lang=fr").get_json()["results"][0]["stored"] == 1
    assert len(calls) <= 1
    data["storedBuildings"].append(saved)
    assert client.post("/api/load", json=data).get_json()["city_id"] == cid
    assert client.get(url).get_json()["results"][0]["stored"] == 2


def test_catalog_reuse_does_not_bleed_into_another_city(client, city_id):
    url = f"/api/catalog?city_id={city_id}&q=house"
    assert "HOUSE" in {r["id"] for r in client.get(url).get_json()["results"]}
    other = _payload()
    other["CityEntities"]["HOUSE"]["name"] = "Special dwelling"
    cid = client.post("/api/load", json=other).get_json()["city_id"]
    for key, name in [(city_id, "House"), (cid, "Special dwelling"), (city_id, "House")]:
        rows = client.get(f"/api/catalog?city_id={key}&q=house").get_json()["results"]
        assert next(row for row in rows if row["id"] == "HOUSE")["name"] == name


@pytest.mark.parametrize("edits", [
    [], {"remove": "2"}, {"remove": [2.4]}, {"remove": [True]}, {"add": {}},
    {"add": [{"cityentity_id": ["HOUSE"]}]}, {"relink": [2]}, {"relink": {"2": 3}},
    {"remove": [3], "add": [{"width": 1, "length": 1, "count": True}]},
    {"add": [{"cityentity_id": "DECO", "count": 1.5}]}, {"addition": [2]},
])
def test_bad_edits_never_queue_or_overwrite(client, city_id, spy, edits):
    saved = {"remove": [3]}
    url = f"/api/cities/{city_id}/edits"
    assert client.put(url, json=saved).status_code == 200
    for route in ("/api/edits/preview", "/api/optimize"):
        response = client.post(route, json={"city_id": city_id, "edits": edits})
        assert response.status_code == 400 and response.get_json()["error"]
    assert client.put(url, json=edits).status_code == 400
    assert client.get(f"/api/cities/{city_id}").get_json()["edits"] == saved
    assert not spy


def test_preview_revision(client, city_id, spy):
    from foeopt import loader
    body = {"city_id": city_id, "edits": {"remove": [3]}}
    def preview():
        return client.post("/api/edits/preview", json=body).get_json()["report"]["preview_id"]

    token = preview()
    for change in ({"edits": {"remove": [2]}}, {"relink_chains": False}, {"edits": {}}):
        res = client.post("/api/optimize", json={**body, **change, "preview_id": token})
        assert res.status_code == 409 and res.get_json()["stale_preview"]
    client.post("/api/load", json=_payload())
    assert client.post("/api/optimize", json={**body, "preview_id": token}).status_code == 409
    assert client.put(f"/api/cities/{city_id}/edits", json=body["edits"],
                      headers={"X-Preview-Id": token}).status_code == 409
    token = preview()
    loader._bundled_catalog.cache_clear()
    assert client.post("/api/optimize", json={**body, "preview_id": token}).status_code == 409
    assert not spy
    assert client.post("/api/optimize", json={**body, "preview_id": preview()}).status_code == 200
    assert len(spy) == 1


def test_a_plan_that_does_not_fit_is_kept_but_never_runs(client, city_id, spy):
    draft = {"remove": [], "add": [{"width": 20, "length": 20, "count": 1}]}
    assert client.put(f"/api/cities/{city_id}/edits", json=draft).status_code == 200
    assert client.get(f"/api/cities/{city_id}").get_json()["edits"] == draft
    assert client.post("/api/optimize", json={"city_id": city_id, "edits": draft}).status_code == 400
    assert not spy


def test_the_copy_limit_is_machine_readable(client, city_id):
    r = client.post("/api/edits/preview", json={"city_id": city_id, "edits": {
        "add": [{"cityentity_id": "DECO", "count": 1000}]}})
    assert r.status_code == 400 and r.get_json()["max_count"] == 999


def test_save_reuses_only_an_exact_successful_preview(client, city_id, spy, monkeypatch):
    import webapp.app as app_mod
    from unittest.mock import Mock

    edited = {"remove": [10]}
    body = {"city_id": city_id, "edits": edited}
    apply = Mock(wraps=app_mod.apply_edits)
    monkeypatch.setattr(app_mod, "apply_edits", apply)
    token = client.post("/api/edits/preview", json=body).get_json()["report"]["preview_id"]
    url = f"/api/cities/{city_id}/edits"
    headers = {"X-Preview-Id": token}
    assert client.put(url, json=edited, headers=headers).status_code == 200
    assert apply.call_count == 1
    assert client.post("/api/optimize", json={**body, "preview_id": token}).status_code == 200
    assert apply.call_count == 2
    assert spy[0][1]["edit_info"]["edits"] == edited
    assert client.put(url, json={"remove": [2]}, headers=headers).status_code == 409
    assert client.put(url, json={"remove": [1]}).status_code == 400
    assert client.get(f"/api/cities/{city_id}").get_json()["edits"] == edited
    client.post("/api/load", json=_payload())
    assert client.put(url, json=edited, headers=headers).status_code == 409


def test_preview_invalidated_by_catalog_change_before_save(client, city_id):
    from foeopt import loader

    edits = {"remove": [3]}
    body = {"city_id": city_id, "edits": edits}
    token = client.post("/api/edits/preview", json=body).get_json()["report"]["preview_id"]
    loader._bundled_catalog.cache_clear()
    assert client.put(f"/api/cities/{city_id}/edits", json=edits,
                      headers={"X-Preview-Id": token}).status_code == 409


def test_population_counts_actual_cascade_once(client, monkeypatch):
    from foeopt import loader
    data = _payload()
    effects = {"TH": 0, "HOUSE": 0, "DECO": 0, "FARM": 50, "FIELD": -5}
    catalog = {cid: dict(data["CityEntities"][cid], population_v1={"AllAge": n})
               for cid, n in effects.items()}
    monkeypatch.setattr(loader, "_bundled_catalog", lambda: catalog)
    loaded = client.post("/api/load", json=data).get_json()
    r = client.post("/api/edits/preview", json={"city_id": loaded["city_id"], "edits": {"remove": [10]}})
    report = r.get_json()["report"]
    assert {b["entity_id"] for b in report["to_store"]} == {10, 11}
    assert report["population"]["delta"] == -45
    assert report["population"]["after"]["free"] == 0


def test_bulk_rules_shared_by_preview_save_reload_and_run(client, spy):
    payload = _payload()
    payload["UnlockedAreas"][0].update(width=50, length=50)
    response = client.post("/api/load", json=payload).get_json()
    city = response["city_id"]
    assert response["max_add_count"] == 999
    url = f"/api/cities/{city}/edits"
    draft = {"add": [{"cityentity_id": "DECO", "count": "499"},
                     {"cityentity_id": "DECO", "count": 500}]}
    body = {"city_id": city, "edits": draft}
    rep = client.post("/api/edits/preview", json=body).get_json()["report"]
    assert len(rep["added"]) == 999
    assert client.put(url, json=draft, headers={"X-Preview-Id": rep["preview_id"]}).status_code == 200
    assert client.post("/api/load", json=payload).get_json()["edits"] == draft
    for extra in [1, True, 0, "0.5", 1.5, ""]:
        bad = {"add": draft["add"] + [{"cityentity_id": "DECO", "count": extra}]}
        for path in ["/api/edits/preview", "/api/optimize"]:
            assert client.post(path, json=dict(body, edits=bad)).status_code == 400
        assert client.put(url, json=bad).status_code == 400
    assert not spy
    assert client.get(f"/api/cities/{city}").get_json()["edits"] == draft
    assert client.post("/api/optimize", json=body).status_code == 200
    assert spy[0][1]["edit_info"]["added"] == rep["added"]


def test_copies_carry_their_era_and_chain_main(client):
    payload = _payload()
    cities = payload["CityMapData"]
    cities["d"]["era"] = "IronAge"
    cities["p2"] = _ent(12, "FIELD", 11, 5, "decoration")   # not linked to the farm
    rows = {b["entity_id"]: b for b in client.post("/api/load", json=payload).get_json()["buildings"]}
    assert rows[3]["era"] == "IronAge" and rows[2]["era"] is None
    assert [rows[i]["chain_main"] for i in (3, 10, 11, 12)] == [None, 10, 10, None]
