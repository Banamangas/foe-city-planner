"""Public fixtures and generated numbers only."""
import gzip
import json

import pytest

from foeopt import efficiency as eff
from foeopt.catalog_build import build as catalog_build
from foeopt.playstyles import METRICS, PRESETS
from scripts.update_efficiency import build, compact
from tests.test_export_v3 import _v3
from webapp.app import create_app


def item(cid, era, points=12, w=6, h=4):
    keys = {"building_id": cid, "era": era}
    return {**keys, "analysis": {
        **keys, "dimensions": {"width": w, "height": h}, "needs_road": True,
        "limited": "No", "metrics": {"forge_points": points},
        "extra": {"Red Attack": 5, "Population": -3, "unused": "do not publish"},
        "labels": {"en": "also private"},
    }}


def sample():
    return [item("W_MultiAge_WILD21A8b", era, fp) for era, fp in
            (("IronAge", 10), ("ProgressiveEra", 20), ("ModernEra", 30))]


def pages(rows, calls, change=False):
    def fetch(path):
        calls.append(path)
        if path == "manifest":
            return {"data_updated_at": "v1", "record_counts": {"building_eras": len(rows)}}
        offset = int(path.split("offset=")[1])
        return {"data_updated_at": "v2" if change and offset else "v1", "total": len(rows),
                "count": 1, "offset": offset, "buildings": rows[offset:offset+1]}
    return fetch


def test_projection_and_unchanged_source(tmp_path):
    calls = []
    assert build(tmp_path, fetch=pages(sample(), calls))
    assert len(calls) == 4 and "view=analysis&include_raw=false" in calls[1]
    manifest = json.loads((tmp_path / eff.MANIFEST).read_bytes())
    calls.clear()
    assert not build(tmp_path, manifest, fetch=pages(sample(), calls))
    assert calls == ["manifest"]
    blob = (tmp_path / eff.ASSET).read_bytes()
    assert b"publish" not in gzip.decompress(blob) and b"private" not in gzip.decompress(blob)
    row = eff.decode(blob)["rows"][0]
    assert row[:6] == ["W_MultiAge_WILD21A8b", "IronAge", 6, 4, True, False]
    assert dict(zip(row[6][::2], row[6][1::2])) == {
        METRICS.index("forge_points"): 10, METRICS.index("Red Attack"): 5,
        METRICS.index("Population"): -3,
    }


@pytest.mark.parametrize("failure", ["changed", "duplicate", "nan", "empty", "no_combat"])
def test_failed_build_produces_no_release(tmp_path, failure):
    rows = sample()
    if failure == "duplicate":
        rows.append(rows[0])
    elif failure == "nan":
        rows[0]["analysis"]["metrics"]["forge_points"] = float("nan")
    elif failure == "empty":
        rows.clear()
    elif failure == "no_combat":
        for row in rows:
            row["analysis"]["extra"].clear()
    with pytest.raises(ValueError):
        build(tmp_path, fetch=pages(rows, [], change=failure == "changed"))
    assert not list(tmp_path.iterdir())


def test_cache_promotion_and_checksum(tmp_path, monkeypatch):
    source = tmp_path / "source"
    build(source, fetch=pages(sample(), []))
    monkeypatch.setattr(eff.store, "cache_dir", lambda: tmp_path / "user")
    monkeypatch.setattr(eff, "BUNDLED", tmp_path / "bundle")
    calls = []

    def get(url, timeout):
        assert url.startswith(eff.store.RELEASE_BASE)
        calls.append(url)
        return (source / url.rsplit("/", 1)[1]).read_bytes()

    monkeypatch.setattr(eff.store, "_get", get)
    assert eff.refresh() == "updated"
    assert eff.active()["version"] == "v1"
    assert eff.refresh() == "current"
    assert len(calls) == 3
    manifest = source / eff.MANIFEST
    manifest.write_text(json.dumps({**json.loads(manifest.read_bytes()), "sha256": "bad"}))
    with pytest.raises(ValueError, match="checksum"):
        eff.refresh()
    assert eff.active()["version"] == "v1"


def test_api_instance_age_exact_id_cutoff_and_missing_data(monkeypatch):
    monkeypatch.setenv("FOEOPT_NO_UPDATE", "1")
    client = create_app(db_path=":memory:").test_client()
    data = _v3()
    original = data["cityData"]["2"]
    data["cityData"]["1001"] = {**original, "id": 1001, "era": "ProgressiveEra", "level": 99}
    data["cityData"]["1002"] = {**original, "id": 1002, "era": None}
    city = client.post("/api/load?start_from=city", json=data).get_json()["city_id"]
    path = f"/api/cities/{city}/efficiency"
    monkeypatch.setattr(eff, "active", lambda: None)
    assert client.get(path).status_code == 503
    assert client.get("/api/cities/unknown/efficiency").status_code == 404
    rows = [compact(a) for a in sample()] + [
        compact(item("W_MultiAge_GR25A1", "BronzeAge", 999, 3, 3)),
        compact(item("M_ArcticFuture_Military2", "ArcticFuture", 88, 6, 3)),
        compact(item("D_HighMiddleAge_Gargoyle", "HighMiddleAge", 2, 1, 1)),
    ]
    monkeypatch.setattr(eff, "active", lambda: {"rows": rows, "version": "v1"})
    out = client.get(path).get_json()
    assert out["era"] == "ProgressiveEra"
    assert out["buildings"]["2"]["stats"][-1][1] == 10
    assert out["buildings"]["1001"]["stats"][-1][1] == 20
    assert out["buildings"]["1002"]["reason"] == "missingEra"
    assert out["buildings"]["1"]["reason"] == "protected"
    assert out["buildings"]["3"]["reason"] == "missingStats"
    assert out["buildings"]["4"]["stats"][-1][1] == 88
    assert sorted(x[-1][1] for x in out["reference"] if x[0] != 3) == [2, 20]
    assert len(out["presets"]) == 5 and len(out["metrics"]) == 48
    assert all(p["weights"].keys() <= set(METRICS) for p in PRESETS.values())


ALL_AGE, MULTI_AGE, ORDINARY = "W_AllAge_Expedition16", "W_MultiAge_WILD24B1", "W_MultiAge_WILD21A8b"


def definition(cid, **flags):
    """A raw game definition: flags per component, 32 = no instant finish."""
    comps = {era: {"flags": {"flags": n}} for era, n in flags.items()}
    comps.setdefault("AllAge", {})["placement"] = {"size": {"x": 6, "y": 4}}
    return {"id": cid, "name": cid, "type": "generic_building", "components": comps}


def score(cid, marked, defs, player="ColonialAge", eras=("IronAge", "ColonialAge", "StellarAgeDiscovery"),
          **kw):
    rows = [compact(item(cid, era, eff.ORDER[era] + 1)) for era in eras]
    city = {"payload": {"currentEra": player, "cityData": {"7": {"id": 7, "era": marked}}},
            "buildings": [{"entity_id": 7, "cityentity_id": cid, "is_townhall": False,
                           "type": "generic_building", "width": 6, "length": 4}]}
    out = eff.project(city, {"version": "v1", "rows": rows}, defs, **kw)["buildings"]["7"]
    if "stats" in out:
        assert out["stats"][-1][1] == eff.ORDER[out["era"]] + 1
    return out["era"], out.get("reason")


@pytest.mark.parametrize("cid", [ALL_AGE, MULTI_AGE])
@pytest.mark.parametrize("marked", ["IronAge", "ColonialAge", "StellarAgeDiscovery", "AgeAddedLater", None])
def test_automatic_upgrade_uses_the_players_era(cid, marked):
    defs = catalog_build([definition(cid, AllAge=36)], {})
    assert score(cid, marked, defs) == ("ColonialAge", None)


@pytest.mark.parametrize("cid", [ALL_AGE, ORDINARY])
def test_building_without_the_flag_keeps_its_own_era(cid):
    defs = catalog_build([definition(cid, AllAge=32)], {})
    assert score(cid, "IronAge", defs) == ("IronAge", None)
    assert score(cid, "StellarAgeDiscovery", defs) == ("StellarAgeDiscovery", None)
    assert score(cid, "AgeAddedLater", defs) == (None, "missingEra")


def test_automatic_upgrade_without_statistics_is_not_scored_at_another_era():
    defs = catalog_build([definition(MULTI_AGE, AllAge=4)], {})
    assert score(MULTI_AGE, "IronAge", defs, eras=("IronAge", "StellarAgeDiscovery")) == (
        "ColonialAge", "missingStats")


def test_era_flags_override_the_all_age_flags():
    off = catalog_build([definition(MULTI_AGE, AllAge=4, ColonialAge=32)], {})
    assert score(MULTI_AGE, "IronAge", off) == ("IronAge", None)
    assert score(MULTI_AGE, "IronAge", off, player="StellarAgeDiscovery") == ("StellarAgeDiscovery", None)
    on = catalog_build([definition(MULTI_AGE, AllAge=32, ColonialAge=4)], {})
    assert score(MULTI_AGE, "IronAge", on) == ("ColonialAge", None)
    assert score(MULTI_AGE, "IronAge", on, player="StellarAgeDiscovery") == ("IronAge", None)


def test_unknown_player_era_keeps_the_exported_era():
    defs = catalog_build([definition(MULTI_AGE, AllAge=4)], {})
    assert score(MULTI_AGE, "IronAge", defs, player=None) == ("IronAge", None)


def test_app_list_supplies_the_flag_an_uploaded_definition_lacks():
    app = catalog_build([definition(MULTI_AGE, AllAge=4)], {})
    own = {MULTI_AGE: {"width": 6, "length": 4}}
    assert score(MULTI_AGE, "IronAge", own) == ("IronAge", None)
    assert score(MULTI_AGE, "IronAge", own, app_catalog=app) == ("ColonialAge", None)


def test_statistics_without_any_known_era_never_replace_a_good_copy(tmp_path, monkeypatch):
    good, bad = tmp_path / "good", tmp_path / "bad"
    build(good, fetch=pages(sample(), []))
    with monkeypatch.context() as newer:
        newer.setitem(eff.ORDER, "AgeAddedLater", len(eff.ORDER))
        build(bad, fetch=pages([item("W_MultiAge_WILD21A8b", "AgeAddedLater", 40)], []))
    monkeypatch.setattr(eff.store, "cache_dir", lambda: good)
    monkeypatch.setattr(eff.store, "_get",
                        lambda url, timeout: (bad / url.rsplit("/", 1)[1]).read_bytes())
    before = (good / eff.ASSET).read_bytes()
    with pytest.raises(ValueError, match="era"):
        eff.refresh()
    assert (good / eff.ASSET).read_bytes() == before


def test_era_added_after_this_version_is_skipped(tmp_path, monkeypatch):
    source = tmp_path / "source"
    with monkeypatch.context() as newer:
        newer.setitem(eff.ORDER, "AgeAddedLater", len(eff.ORDER))
        build(source, fetch=pages([*sample(), item("W_MultiAge_WILD21A8b", "AgeAddedLater", 40)], []))
    monkeypatch.setattr(eff.store, "cache_dir", lambda: tmp_path / "user")
    monkeypatch.setattr(eff.store, "_get",
                        lambda url, timeout: (source / url.rsplit("/", 1)[1]).read_bytes())
    assert eff.refresh() == "updated"
    data = eff.active()
    assert len(data["rows"]) == 4
    city = {"payload": {"currentEra": "StellarAgeDiscovery"}, "buildings": []}
    defs = {"W_MultiAge_WILD21A8b": {"width": 6, "length": 4}}
    assert [r[-1][1] for r in eff.project(city, data, defs)["reference"]] == [30]


def test_unknown_era_does_not_leak_future_reference():
    city = {"payload": {}, "buildings": []}
    assert eff.project(city, {"version": "v1", "rows": [compact(sample()[0])]}, {})["reference"] == []


def test_catalog_excludes_protected_unplaceable_and_dimension_mismatch():
    rows = [compact(item(cid, "IronAge")) for cid in ("X_Great", "ByType", "H_Hall", "Street", "Wrong", "House")]
    defs = {row[0]: {"width": 6, "length": 4} for row in rows}
    defs["ByType"]["type"] = "greatbuilding"
    defs["Street"]["type"] = "street"
    defs["Wrong"]["length"] = 5
    city = {"payload": {"currentEra": "IronAge"}, "buildings": []}
    result = eff.project(city, {"version": "v1", "rows": rows}, defs)
    assert result["reference"] == [rows[-1][2:]]


@pytest.mark.parametrize("cid,kind", [("X_Great", "residential"), ("ByType", "greatbuilding")])
def test_city_protects_great_buildings_by_id_or_type(cid, kind):
    city = {"payload": {"currentEra": "IronAge", "cityData": {"a": {"id": 8, "era": "IronAge"}}},
            "buildings": [{"entity_id": 8, "cityentity_id": cid, "type": kind, "is_townhall": False}]}
    result = eff.project(city, {"version": "v1", "rows": []}, {})
    assert result["buildings"]["8"]["reason"] == "protected"


def test_bad_cache_falls_back_to_bundle(tmp_path, monkeypatch):
    build(tmp_path, fetch=pages(sample(), []))
    cached = tmp_path / "cache"
    cached.mkdir()
    (cached / eff.ASSET).write_bytes(b"bad")
    monkeypatch.setattr(eff.store, "cache_dir", lambda: cached)
    monkeypatch.setattr(eff, "BUNDLED", tmp_path)
    assert eff.active()["version"] == "v1"


def test_chain_snapshot_and_city_connections(tmp_path):
    from foeopt.loader import load_layout_from_dict
    from foeopt.catalog import Catalog
    from webapp.app import _buildings_summary

    src = _v3()
    head, link = "W_Test_Main", "W_Test_Path"
    defs = {}
    for cid, role in [(head, "head"), (link, "link")]:
        defs[cid] = {"width": 2, "length": 2, "type": "residential",
                     "components": {"AllAge": {"chain": {"chainId": "flowers", "linkPositions": [
                         {"topLeftPoint": {"x": 2}, "bottomRightPoint": {"x": 3, "y": 1}}
                     ]}}}}
        if role == "head":
            defs[cid]["requirements"] = {"street_connection_level": 1}
    src["helper_data"] = {"CityEntities": defs}
    src["cityData"] = {"1": src["cityData"]["1"]}
    for sid, cid, x in [(2, head, 6), (3, link, 8), (4, link, 10), (5, link, 14)]:
        src["cityData"][str(sid)] = {"id": sid, "cityentity_id": cid, "x": x,
                                     "era": "IronAge", "type": "residential"}
    city = {"payload": src, "buildings": _buildings_summary(load_layout_from_dict(src), Catalog(defs))}
    a, b = item(head, "IronAge", w=2, h=2), item(link, "IronAge", points=0, w=2, h=2)
    a["analysis"]["chain"] = {"id": "flowers", "role": "head"}
    b["analysis"].update(chain={"id": "flowers", "role": "link", "bonuses": {
        "forge_points": 28, "next_age_goods": 50, "Red Attack": 3}}, needs_road=False)
    # Same ID, different bonus. The main and first link keep their Iron Age values.
    later = item(link, "SpaceAgeTitan", points=0, w=2, h=2)
    later["analysis"].update(chain={"id": "flowers", "role": "link", "bonuses": {
        "forge_points": 42, "next_age_goods": 70, "Red Attack": 8}}, needs_road=False)
    src["currentEra"] = src["cityData"]["4"]["era"] = "SpaceAgeTitan"
    fetch = pages([a, b, later], [])

    def api(path):
        return {**fetch(path), "chain_bonus_version": 1}
    assert build(tmp_path, fetch=api)
    data = eff.decode((tmp_path / eff.ASSET).read_bytes())
    original = json.dumps(data)
    result = eff.project(city, data, defs)
    assert len(result["reference"]) == 1
    rows = result["buildings"]
    assert rows["5"]["reason"] == "chainLoose"
    assert [rows[s]["group"] for s in ("2", "3", "4")] == ["2"] * 3
    assert rows["2"]["stats"][-1][1] == 12
    for sid, era, points, goods, attack in [
            ("3", "IronAge", 28, 50, 8), ("4", "SpaceAgeTitan", 42, 70, 13)]:
        assert rows[sid]["era"] == era
        v = rows[sid]["stats"][-1]
        assert dict(zip(v[::2], v[1::2])) == {
            METRICS.index("forge_points"): points, METRICS.index("next_age_goods"): goods,
            METRICS.index("Red Attack"): attack, METRICS.index("Population"): -3}
    assert json.dumps(data) == original
    legacy = {**data, "chains": {}}
    assert eff.project(city, legacy, defs)["buildings"]["3"]["reason"] == "chainUnknown"
    data["chains"][link]["bonuses"]["IronAge"] = [999, 55]
    with pytest.raises(ValueError, match="chain bonus"):
        eff.decode(gzip.compress(json.dumps(data).encode()))
    b["analysis"]["chain"]["bonuses"] = {}
    with pytest.raises(ValueError, match="chain bonus"):
        build(tmp_path, fetch=api)
    assert json.dumps(eff.decode((tmp_path / eff.ASSET).read_bytes())) == original
