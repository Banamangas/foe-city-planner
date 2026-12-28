"""Starting from the plan (`mapBuildings`) of a v3 file instead of the in-game city."""
import copy

import pytest

from foeopt.export_v3 import to_v3
from foeopt.loader import load_layout_from_dict
from foeopt.planned import ACTUAL_CITY, PlanError, check_plan, differs, is_plan, use_plan
from tests.test_export_v3 import _ms, _moved, _v3


def _planned():
    """The city with its Gargoyle (id 5) moved to (0, 13) in the plan."""
    src = _v3()
    return to_v3(src, _moved(load_layout_from_dict(src), 5, 0, 13))


def _entry(doc, meta):
    return next(b for b in doc["mapBuildings"] if b["metaId"] == meta)


def test_differs_ignores_order_and_missing_plans():
    src = _v3()
    assert not differs(src)
    src["mapBuildings"].reverse()
    assert not differs(src)
    assert not differs({**src, "mapBuildings": []})
    assert differs(_planned())
    assert not differs(use_plan(_planned()))        # already chosen


def test_use_plan_moves_owned_buildings_and_keeps_their_identity():
    doc = _planned()
    keep = copy.deepcopy(doc)
    city = use_plan(doc)
    assert doc == keep and is_plan(city) and city[ACTUAL_CITY] == doc["cityData"]
    spots = {b.entity_id: (b.footprint.x, b.footprint.y)
             for b in load_layout_from_dict(city).buildings}
    assert spots == {1: (0, 0), 2: (6, 3), 3: (12, 4), 4: (6, 9), 5: (0, 13)}
    assert city["cityData"]["2"]["level"] == 3
    check_plan(city)


def test_export_of_an_untouched_plan_gives_the_same_file():
    doc = _planned()
    city = use_plan(doc)
    out = to_v3(city, load_layout_from_dict(city))
    assert _ms(out["mapBuildings"]) == _ms(doc["mapBuildings"])
    assert {k: v for k, v in out.items() if k != "mapBuildings"} \
        == {k: v for k, v in doc.items() if k != "mapBuildings"}


def test_a_building_added_in_the_plan_gets_a_new_id_and_stays_custom():
    doc = _planned()
    doc["mapBuildings"].append({"metaId": "D_HighMiddleAge_Gargoyle", "x": 1, "y": 13,
                                "era": "HighMiddleAge", "custom": True})
    city = use_plan(doc)
    lay = load_layout_from_dict(city)
    new = [b for b in lay.buildings if b.cityentity_id.endswith("Gargoyle")]
    assert len(new) == 2 and max(b.entity_id for b in new) > max(
        e["id"] for e in doc["cityData"].values())
    assert _ms(to_v3(city, lay)["mapBuildings"]) == _ms(doc["mapBuildings"])


def test_storage_continues_the_plan():
    doc = _planned()
    garg = _entry(doc, "D_HighMiddleAge_Gargoyle")
    doc["storedBuildings"] = [{"metaId": "W_Other", "era": "IronAge", "custom": False}]
    doc["mapBuildings"].append({**garg, "x": 1, "custom": True})
    city = use_plan(doc)
    lay = load_layout_from_dict(city)
    ids = sorted(b.entity_id for b in lay.buildings if b.cityentity_id == garg["metaId"])
    lay.buildings = [b for b in lay.buildings if b.entity_id not in ids]
    out = to_v3(city, lay, [{"entity_id": i} for i in ids])
    # The owned one goes to storage at its in-game spot; the added one was never owned.
    assert out["storedBuildings"] == doc["storedBuildings"] + [
        {"metaId": garg["metaId"], "x": 19, "y": 13, "era": "HighMiddleAge", "custom": False}]
    assert out["cityData"] == doc["cityData"]


def test_adding_a_stored_building_takes_it_out_of_storage():
    doc = _planned()
    kind = "D_HighMiddleAge_Gargoyle"
    doc["storedBuildings"] = [{"metaId": kind, "era": "HighMiddleAge", "custom": False}] * 2
    city = use_plan(doc)
    lay = load_layout_from_dict(city)
    res = {"roads": [[x, y, lvl] for (x, y), lvl in lay.roads.items()],
           "buildings": {str(b.entity_id): [b.footprint.x, b.footprint.y] for b in lay.buildings}
           | {"900": [1, 13]}}
    out = to_v3(city, res, added=[{"entity_id": 900, "cityentity_id": kind}])
    assert len(out["storedBuildings"]) == 1


def _outside(doc):
    _entry(doc, "D_HighMiddleAge_Gargoyle")["x"] = 300


def _overlap(doc):
    _entry(doc, "D_HighMiddleAge_Gargoyle")["y"] = 0


def _no_hall(doc):
    doc["mapBuildings"] = [b for b in doc["mapBuildings"] if "Townhall" not in b["metaId"]]


def _malformed(doc):
    doc["mapBuildings"].append({"x": 1})


@pytest.mark.parametrize("spoil", [_outside, _overlap, _no_hall, _malformed])
def test_unfinished_plans_are_refused(spoil):
    doc = _planned()
    spoil(doc)
    assert differs(doc)
    with pytest.raises(PlanError):
        check_plan(use_plan(doc))


@pytest.fixture()
def client():
    pytest.importorskip("flask")
    from webapp.app import create_app
    app = create_app(db_path=":memory:")
    app.config.update(TESTING=True)
    return app.test_client()


def test_api_asks_only_when_the_layouts_differ(client):
    r = client.post("/api/load", json=_v3())
    assert r.status_code == 200 and r.get_json()["start_from"] == "city"
    doc = _planned()
    r = client.post("/api/load?name=a.json", json=doc)
    assert r.status_code == 409
    assert r.get_json()["layout_choice"] == {
        "city": {"buildings": 5, "roads": 24, "usable": True},
        "plan": {"buildings": 5, "roads": 24, "usable": True}}
    assert len(client.get("/api/cities").get_json()) == 1      # nothing stored yet
    assert client.post("/api/load?start_from=both", json=doc).status_code == 400


def test_api_loads_restores_and_exports_the_plan(client):
    doc = _planned()
    city = client.post("/api/load?start_from=city", json=doc).get_json()
    plan = client.post("/api/load?start_from=plan&name=a.json", json=doc).get_json()
    assert plan["start_from"] == "plan" and plan["city_id"] != city["city_id"]
    # Continue where you left off: the stored city is sent back.
    stored = client.get(f"/api/cities/{plan['city_id']}").get_json()["payload"]
    again = client.post("/api/load?start_from=city", json=stored).get_json()
    assert (again["city_id"], again["start_from"]) == (plan["city_id"], "plan")
    lay = {"roads": [[r["x"] // plan["map_view"]["cell"] + plan["map_view"]["origin"][0],
                      r["y"] // plan["map_view"]["cell"] + plan["map_view"]["origin"][1],
                      r["level"]] for r in plan["map_view"]["current_roads"]],
           "buildings": {"1": [0, 0], "2": [6, 3], "3": [12, 4], "4": [6, 9], "5": [0, 13]}}
    out = client.post("/api/export/v3", json={"city_id": plan["city_id"], "layout": lay})
    assert out.status_code == 200, out.get_json()
    assert out.get_json() == {**doc, "mapBuildings": out.get_json()["mapBuildings"]}
    assert _ms(out.get_json()["mapBuildings"]) == _ms(doc["mapBuildings"])


def test_api_reports_an_unfinished_plan(client):
    doc = _planned()
    _no_hall(doc)
    r = client.post("/api/load", json=doc)
    assert r.status_code == 409 and r.get_json()["layout_choice"]["plan"]["usable"] is False
    assert client.post("/api/load?start_from=plan", json=doc).status_code == 400
    assert client.post("/api/load?start_from=city", json=doc).status_code == 200
