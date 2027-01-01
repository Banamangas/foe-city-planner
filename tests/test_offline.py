import gzip
import json

import pytest

from foeopt import catalog_build, catalog_store, efficiency
from scripts.bundle_offline import bundle, verify_chains
from scripts.statistics_quality import read_previous
from scripts.update_efficiency import build, previous_coverage
from tests.test_efficiency import item, sample, pages


def source():
    rows = sample()
    for row in rows:
        row["analysis"]["metrics"]["goods"] = 20
    return rows


@pytest.mark.parametrize("failure", ["goods", "partial", "era"])
def test_quality_gate_preserves_previous_release(tmp_path, failure):
    build(tmp_path, fetch=pages(source(), []))
    meta = tmp_path / efficiency.MANIFEST
    blob = tmp_path / efficiency.ASSET
    before = blob.read_bytes()
    old = json.loads(meta.read_bytes())
    # First update after a pre-quality release, even if source version is unchanged.
    del old["quality"]
    meta.write_text(json.dumps(old))
    prior = read_previous(meta)
    assert prior["quality"]["metrics"]["goods"]["count"] == 3
    bad = source()
    if failure == "era":
        # Retain row count and avoid tripping the old global count guard.
        bad[1]["era"] = bad[1]["analysis"]["era"] = "FutureEra"
    else:
        for row in bad[:2] if failure == "partial" else bad:
            del row["analysis"]["metrics"]["goods"]
    with pytest.raises(ValueError, match="Unsafe statistics"):
        build(tmp_path, previous=prior, fetch=pages(bad, []))
    assert blob.read_bytes() == before and json.loads(meta.read_bytes()) == old


FIVE_FP = {"status": "resolved", "selected_seconds": 86400, "durations_seconds": [300, 86400],
           "values": {"coins": 0, "supplies": 0, "medals": 0, "goods": 0, "forge_points": 5}}


def chain_source(eras=efficiency.ERAS, choices=True):
    rows = []
    for era in eras:
        head, link = item("W_Main", era), item("W_Patch", era)
        head["analysis"]["chain"] = {"role": "head", "id": "test"}
        link["analysis"]["chain"] = {"role": "link", "id": "test", "bonuses": {"forge_points": 5}}
        head["analysis"]["metrics"].update(coins=1, supplies=1, medals=1, goods=1)
        rows.extend([head, link])
        if choices:
            link["analysis"]["extra"]["FP boost"] = 2
            workshop = item("W_Workshop", era, 5)
            workshop["analysis"]["metrics"].update(coins=40, supplies=370, medals=9, goods=10)
            workshop["analysis"]["production_choice"] = FIVE_FP
            rows.append(workshop)
    fetch = pages(rows, [])
    return lambda path: {**fetch(path), "chain_bonus_version": 1,
                         "production_choice_version": int(choices)}


def test_upgrade_prefers_chain_data_and_keeps_compatible_cache(tmp_path, monkeypatch):
    cached, bundled = tmp_path / "cache", tmp_path / "app"
    monkeypatch.setattr(catalog_store, "cache_dir", lambda: cached)
    monkeypatch.setattr(efficiency, "BUNDLED", bundled)
    build(cached, fetch=pages(source(), []))
    assert not efficiency.active().get("chains")  # legacy-only source installation
    bundled.mkdir()
    (bundled / efficiency.ASSET).write_bytes(b"bad")
    assert efficiency.active()["version"] == "v1"
    build(bundled, fetch=chain_source())
    assert efficiency.active()["chains"]["W_Patch"]["role"] == "link"
    # A v1.1.2 cache has chains, but credits all six productions at once.
    old = chain_source(choices=False)
    build(cached, fetch=lambda path: {**old(path), "data_updated_at": "v9"})
    assert efficiency.active()["version"] == "v1"
    (bundled / efficiency.ASSET).write_bytes(b"bad")
    assert efficiency.active()["version"] == "v9"
    build(bundled, fetch=chain_source())
    newer = chain_source()
    build(cached, fetch=lambda path: {**newer(path), "data_updated_at": "v2"})
    assert efficiency.active()["version"] == "v2"


def test_bundle_offline_stages_both_or_neither(tmp_path, monkeypatch):
    src, dest = tmp_path / "source", tmp_path / "output"
    dest.mkdir()
    src.mkdir()
    cat = {cid: {"width": 1, "length": 1, "cycles_v1": {"AllAge": 86400},
                 "population_v1": {"IronAge": 0}, "components": {"AllAge": {
        "flags": {"flags": 4}, "chain": {"chainId": "test"}}}} for cid in ("W_Main", "W_Patch")}
    cat["W_Main"]["rewards_v1"] = {"AllAge": [0, 1, 10]}
    cat["W_Main"]["rolls_v1"] = {"AllAge": [[0.5, 0, 20]]}
    cat["W_Main"]["combat_v1"] = {"AllAge": [["fierce_resistance", "battleground", 15]]}
    cat["W_Main"]["ally_rooms_v1"] = {"AllAge": [{"role": "science", "rarity": "any"}]}
    (src / "catalog.json.gz").write_bytes(gzip.compress(catalog_build.canonical_bytes(cat)))
    monkeypatch.setattr(catalog_store, "_DATA", dest)
    (dest / "catalog.json").write_text("{}")
    monkeypatch.setattr(catalog_store, "_get", lambda url, timeout: (src / url.split("/")[-1]).read_bytes())
    meta = catalog_build.manifest(cat, "v2")
    (src / "catalog-manifest.json").write_text(json.dumps({**meta, "combat_v1": 2}))
    with pytest.raises(ValueError, match="before packaging combat bonuses"):
        bundle(dest)
    (src / "catalog-manifest.json").write_text(json.dumps({**meta, "rewards_v1": 2}))
    with pytest.raises(ValueError, match="before packaging production rewards"):
        bundle(dest)
    (src / "catalog-manifest.json").write_text(json.dumps({**meta, "rolls_v1": 2}))
    with pytest.raises(ValueError, match="before packaging random rewards"):
        bundle(dest)
    (src / "catalog-manifest.json").write_text(json.dumps(meta))
    build(src, fetch=pages(source(), []))
    with pytest.raises(ValueError, match="Building list"):
        bundle(dest)
    build(src, fetch=chain_source(choices=False))
    with pytest.raises(ValueError, match="24h productions"):
        bundle(dest)
    build(src, fetch=chain_source(["IronAge"]))
    with pytest.raises(ValueError, match="era coverage"):
        bundle(dest)
    build(src, fetch=chain_source())
    current = efficiency.decode((src / efficiency.ASSET).read_bytes())
    with pytest.raises(ValueError, match="chain members"):
        verify_chains({**cat, "W_Missing": cat["W_Patch"]}, current)
    manifest_path = src / efficiency.MANIFEST
    manifest = json.loads(manifest_path.read_bytes())
    manifest_path.write_text(json.dumps({**manifest, "chain_links": 2}))
    with pytest.raises(ValueError, match="manifest mismatch"):
        bundle(dest)
    manifest_path.write_text(json.dumps(manifest))
    good = (src / efficiency.ASSET).read_bytes()
    (src / efficiency.ASSET).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        bundle(dest)
    assert (dest / "catalog.json").read_text() == "{}"
    assert not (dest / efficiency.ASSET).exists()
    (src / efficiency.ASSET).write_bytes(good)
    summary = tmp_path / "summary"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    bundle(dest)
    assert f"Chain families · 1 | Pieces · 1 | Supported eras · {len(efficiency.ERAS)}" in summary.read_text()
    assert json.loads((dest / "catalog.json").read_bytes()) == cat
    assert (dest / efficiency.ASSET).read_bytes() == good


@pytest.mark.parametrize("missing", ["head", "bonus"])
def test_partial_chains_are_rejected(tmp_path, missing):
    build(tmp_path, fetch=chain_source())
    data = efficiency.decode((tmp_path / efficiency.ASSET).read_bytes())
    if missing == "head":
        del data["chains"]["W_Main"]
    else:
        del data["chains"]["W_Patch"]["bonuses"]["IronAge"]
    with pytest.raises(ValueError, match="Incomplete chain data"):
        efficiency.decode(gzip.compress(json.dumps(data).encode()))


@pytest.mark.parametrize("failure", ["missing_era", "missing_member", "legacy"])
def test_publication_checks_geometry_before_replacing_statistics(tmp_path, failure):
    cat = {cid: {"components": {"AllAge": {"chain": {"chainId": "test"}}}}
           for cid in ("W_Main", "W_Patch")}
    build(tmp_path, fetch=chain_source())
    paths = [tmp_path / name for name in (efficiency.ASSET, efficiency.MANIFEST)]
    original = [path.read_bytes() for path in paths]
    fetch = chain_source()
    if failure == "missing_era":
        fetch = chain_source(efficiency.ERAS[:-1])
    elif failure == "missing_member":
        cat["W_New"] = cat["W_Patch"]
    else:
        fetch = pages(source(), [])
    with pytest.raises(ValueError, match="[Cc]hain"):
        build(tmp_path, force=True, fetch=fetch, catalog=cat)
    assert [path.read_bytes() for path in paths] == original


def test_publication_accepts_full_coverage(tmp_path):
    cat = {cid: {"components": {"AllAge": {"chain": {"chainId": "test"}}}}
           for cid in ("W_Main", "W_Patch")}
    assert build(tmp_path, fetch=chain_source(), catalog=cat)
    manifest = json.loads((tmp_path / efficiency.MANIFEST).read_bytes())
    assert manifest["chain_version"] == manifest["chain_links"] == 1


def _stats(folder, cid="W_Workshop"):
    row = next(r for r in efficiency.decode((folder / efficiency.ASSET).read_bytes())["rows"]
               if r[0] == cid)
    return {efficiency.METRICS[i]: n for i, n in zip(row[6][::2], row[6][1::2])}


def test_one_daily_production_is_credited_and_nothing_else_changes(tmp_path):
    before, after = tmp_path / "before", tmp_path / "after"
    source = chain_source()

    def without(path):
        page = json.loads(json.dumps(source(path)))
        page.pop("production_choice_version")
        for row in page.get("buildings", []):
            row["analysis"].pop("production_choice", None)
        return page

    build(before, fetch=without)
    manifest = json.loads((before / efficiency.MANIFEST).read_bytes())
    # The source timestamp is the same. The new API version alone triggers it.
    assert build(after, manifest, fetch=source)
    # Only the choice is corrected: passive effects and population stay.
    assert _stats(after) == {"forge_points": 5, "Red Attack": 5, "Population": -3}
    assert _stats(before)["supplies"] == 370
    assert _stats(after, "W_Main") == _stats(before, "W_Main")
    manifest = json.loads((after / efficiency.MANIFEST).read_bytes())
    assert (manifest["choice_version"], manifest["choices"]) == (1, len(efficiency.ERAS))
    assert not build(after, manifest, fetch=source)
    # An API rollback, or one that loses the field, must not bring the error back.
    for bad in (without, lambda path: {**without(path), "production_choice_version": 1}):
        with pytest.raises(ValueError, match="24h production"):
            build(after, manifest, force=True, fetch=bad)


@pytest.mark.parametrize("change", [{"selected_seconds": 3600}, {"values": {}}])
def test_an_unusable_choice_stops_the_publication(tmp_path, change):
    rows = source()
    rows[0]["analysis"]["production_choice"] = {**FIVE_FP, **change}
    with pytest.raises(ValueError, match="Unusable production choice"):
        build(tmp_path, fetch=pages(rows, []))
    assert not (tmp_path / efficiency.ASSET).exists()


@pytest.mark.parametrize("failure", ["missing", "unresolved", "unknown", "swapped"])
def test_one_missing_daily_choice_preserves_both_files(tmp_path, failure):
    source = chain_source()
    build(tmp_path, fetch=source)
    paths = [tmp_path / name for name in (efficiency.ASSET, efficiency.MANIFEST)]
    original = [p.read_bytes() for p in paths]
    prior = json.loads(original[1])
    workshop = source("buildings?offset=2")["buildings"][0]["analysis"]
    del workshop["production_choice"]
    if failure in ("unresolved", "unknown"):
        workshop["production_choice"] = {"status": failure}
    elif failure == "swapped":
        source("buildings?offset=0")["buildings"][0]["analysis"]["production_choice"] = FIVE_FP
    with pytest.raises(ValueError, match="production"):
        build(tmp_path, previous=prior, force=True, fetch=source)
    assert [p.read_bytes() for p in paths] == original


def test_new_unresolved_choice_never_scores_combined_rewards(tmp_path):
    source = chain_source()
    row = source("buildings?offset=2")["buildings"][0]
    row["analysis"]["production_choice"] = {"status": "unresolved", "reason": "duplicate_time"}
    build(tmp_path, fetch=source)
    data = efficiency.decode((tmp_path / efficiency.ASSET).read_bytes())
    assert not any(r[:2] == ["W_Workshop", "BronzeAge"] for r in data["rows"])
    assert _stats(tmp_path)["forge_points"] == 5


@pytest.mark.parametrize("version", [2, -1, True, 1.0, "1", None])
def test_unsupported_choice_versions_cannot_override_bundle(tmp_path, monkeypatch, version):
    cached, bundled = tmp_path / "cache", tmp_path / "app"
    monkeypatch.setattr(catalog_store, "cache_dir", lambda: cached)
    monkeypatch.setattr(efficiency, "BUNDLED", bundled)
    build(bundled, fetch=chain_source())
    cached.mkdir()
    original = efficiency.decode((bundled / efficiency.ASSET).read_bytes())
    raw = gzip.compress(json.dumps({**original, "choice_version": version, "version": "bad"}).encode())
    (cached / efficiency.ASSET).write_bytes(raw)
    assert efficiency.active() == original
    with pytest.raises(ValueError):
        efficiency.decode(raw)
    monkeypatch.setattr(catalog_store, "_get", lambda *args: json.dumps(
        {"schema": 1, "choice_version": version}).encode())
    with pytest.raises(ValueError):
        efficiency.fetch_manifest()


def test_first_refresh_after_count_only_manifest_still_rejects_one_loss(tmp_path):
    source = chain_source()
    build(tmp_path, fetch=source)
    previous = json.loads((tmp_path / efficiency.MANIFEST).read_bytes())
    del previous["choice_coverage"]
    del source("buildings?offset=2")["buildings"][0]["analysis"]["production_choice"]
    with pytest.raises(ValueError, match="Incomplete 24h production"):
        build(tmp_path, previous=previous, force=True, fetch=source)


def test_verified_count_only_snapshot_has_a_migration_baseline():
    prior = {"choices": 759, "sha256": "aa37f62c5b152afe0957c0544375aa7eeb851cb9a868bbc41120f9a9dd379d4d"}
    masks = previous_coverage(prior)
    assert len(masks) == 33 and sum(mask.bit_count() for mask in masks.values()) == 759
    assert masks["W_MultiAge_Expedition16aBase"] & (1 << efficiency.ORDER["BronzeAge"])
    assert previous_coverage({**prior, "sha256": "unrelated"}) == {}
    assert previous_coverage({**prior, "choice_coverage": {"W_New": 1}}) == {"W_New": 1}


@pytest.mark.parametrize("version", [None, 1, 2])
def test_bundle_requires_supported_nonempty_population(tmp_path, monkeypatch, version):
    src, dest = tmp_path / "source", tmp_path / "dest"
    src.mkdir()
    dest.mkdir()
    cat = {"W_Test": {"width": 1, "length": 1, "components": {"AllAge": {"flags": {"flags": 4}}}}}
    if version == 2:
        cat["W_Test"]["population_v1"] = {"IronAge": 12}
    meta = catalog_build.manifest(cat, "v")
    if version is None:
        del meta["population_version"], meta["population_entries"]
    else:
        meta["population_version"] = version
    (src / "catalog.json").write_bytes(catalog_build.canonical_bytes(cat))
    (src / "catalog-manifest.json").write_text(json.dumps(meta))
    monkeypatch.setattr(catalog_store, "check_for_update", lambda: "current")
    monkeypatch.setattr(catalog_store, "active_catalog_path", lambda: src / "catalog.json")
    monkeypatch.setattr(efficiency, "fetch_manifest", lambda: {})
    with pytest.raises(ValueError, match="Run Building list on main before packaging population data"):
        bundle(dest)
    assert not list(dest.iterdir())


def test_first_publication_requires_boosts_and_preserves_existing_files(tmp_path):
    cat = {cid: {"components": {"AllAge": {"chain": {"chainId": "test"}}}}
           for cid in ("W_Main", "W_Patch")}
    build(tmp_path, fetch=chain_source())
    paths = [tmp_path / name for name in (efficiency.ASSET, efficiency.MANIFEST)]
    original = [path.read_bytes() for path in paths]
    fetch = chain_source()

    def without_boosts(path):
        result = fetch(path)
        for row in result.get("buildings", []):
            row["analysis"]["extra"].pop("FP boost", None)
        return result

    with pytest.raises(ValueError, match="boosts"):
        build(tmp_path, fetch=without_boosts, catalog=cat)
    assert [path.read_bytes() for path in paths] == original


@pytest.mark.parametrize("count", [None, True, 0, 2])
def test_packaging_refuses_stale_or_incorrect_cycle_count(tmp_path, monkeypatch, count):
    cat = {"W_Test": {"components": {"AllAge": {"flags": {"flags": 4}}},
                      "population_v1": {"IronAge": 0}, "cycles_v1": {"IronAge": 86400}}}
    meta = catalog_build.manifest(cat, "v")
    meta["cycles_v1"] = count
    path = tmp_path / "catalog.json"
    path.write_bytes(catalog_build.canonical_bytes(cat))
    (tmp_path / "catalog-manifest.json").write_text(json.dumps(meta))
    monkeypatch.setattr(catalog_store, "check_for_update", lambda: "current")
    monkeypatch.setattr(catalog_store, "active_catalog_path", lambda: path)
    with pytest.raises(ValueError, match="before packaging production cycles"):
        bundle(tmp_path / "output")
