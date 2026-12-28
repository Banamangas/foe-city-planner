"""Small synthetic fixtures for the offline population data."""
from pathlib import Path

import pytest

from foeopt.catalog import Catalog
from foeopt.catalog_build import build, manifest, sanity


def resources(n):
    return {"staticResources": {"resources": {"resources": {"population": n}}}}


def modern(**eras):
    return {"id": "W_Test_A1", "components": {
        "AllAge": {"placement": {"size": {"x": 2, "y": 2}}, **eras.pop("AllAge", {})},
        **eras}}


def legacy(**fields):
    return {"id": "R_MultiAge_Test2", "width": 2, "length": 3, **fields}


def effect(raw, era):
    return Catalog(build([raw], {})).population(raw["id"], era)


def test_signed_era_values_override_common_even_at_zero():
    raw = modern(AllAge=resources(1219), ArcticFuture=resources(13500),
                 IronAge=resources(-10), BronzeAge=resources(0), ModernEra={"production": {}})
    assert effect(raw, "ArcticFuture") == 13500
    assert effect(raw, "IronAge") == -10
    assert effect(raw, "BronzeAge") == 0
    assert effect(raw, "ModernEra") == 1219
    assert effect(raw, "FutureEra") is None
    assert effect(raw, None) is None


def test_unknown_is_distinct_from_explicit_zero():
    cat = Catalog(build([modern(IronAge=resources(0))], {}))
    assert cat.population("W_Test_A1", "IronAge") == 0
    assert cat.population("W_Test_A1", "ModernEra") is None
    assert cat.population("W_Test_A2", "IronAge") is None
    assert Catalog({"W_Test_A1": {}}).population("W_Test_A1", "IronAge") is None


def test_legacy_production_and_cost_are_signed_and_resale_is_not_counted():
    assert effect(legacy(staticResources={"resources": {"population": 40}}), None) == 40
    cost = {"resources": {"population": 12}}
    assert effect(legacy(requirements={"cost": cost}, resaleResources=cost), "BronzeAge") == -12
    raw = legacy(entity_levels=[{"era": "IronAge", "provided_population": 320},
                                {"era": "ModernEra", "required_population": 370}])
    assert effect(raw, "IronAge") == 320
    assert effect(raw, "ModernEra") == -370
    assert effect(raw, "BronzeAge") is None


@pytest.mark.parametrize("bad", [True, 5.0, 1.5, "12", None, 2**53])
def test_bad_era_values_never_fall_back_to_common(bad, caplog):
    raw = modern(AllAge=resources(5), IronAge=resources(bad), ModernEra=resources(4))
    cat = Catalog(build([raw, legacy(staticResources={"resources": {"population": 3}})], {}))
    assert cat.size(raw["id"]) == (2, 2)
    assert cat.population(raw["id"], "IronAge") is None
    assert cat.population(raw["id"], "ModernEra") is None
    assert cat.population(legacy()["id"], None) == 3
    assert raw["id"] in caplog.text


def test_old_geometry_can_survive_without_stale_population():
    old = build([modern(IronAge=resources(50))], {})
    new = build([], old)
    assert Catalog(new).size("W_Test_A1") == (2, 2)
    assert Catalog(new).population("W_Test_A1", "IronAge") is None
    assert Catalog(old).population("W_Test_A1", "IronAge") == 50
    assert any("population" in problem for problem in sanity(new, old))


def test_manifest_counts_known_values_and_catches_lost_coverage():
    old = build([modern(IronAge=resources(-12), BronzeAge=resources(0))], {})
    meta = manifest(old, "one")
    assert meta["population_version"] == 1
    assert meta["population_entries"] == 2
    new = build([modern(IronAge=resources(-12))], old)
    assert any("population" in problem for problem in sanity(new, old))


def test_great_building_cost_is_not_its_level_bonus():
    raw = legacy(id="X_Test", requirements={"cost": {"resources": {"population": 0}}})
    assert effect(raw, "IronAge") is None


def test_bad_data_not_a_valid_effect():
    broken = {"W_Test": {"population_v1": 5, "width": 1, "length": 1}}
    assert "invalid population: W_Test" in sanity(broken, {})
    assert effect(modern(IronAge=resources(15)), []) is None


def test_neutral_only_for_a_present_game_era_record():
    raw = modern(IronAge={"production": {"options": []}}, ModernEra={})
    raw["__class__"] = "GenericCityEntity"
    assert effect(raw, "IronAge") == 0
    assert effect(raw, "ModernEra") is None
    assert effect(raw, "FutureEra") is None
    assert effect(raw, None) is None
    old = legacy(entity_levels=[{"era": "IronAge", "__class__": "MilitaryEntityLevel"}])
    assert effect(old, "IronAge") == 0
    assert effect(old, "ModernEra") is None


def test_losing_signed_effects_to_apparent_neutrality_blocks_publication():
    raw = modern(IronAge=resources(300))
    raw["__class__"] = "GenericCityEntity"
    old = build([raw], {})
    raw["components"]["IronAge"] = {"production": {"options": []}}
    new = build([raw], old)
    assert Catalog(new).population(raw["id"], "IronAge") == 0
    assert any("population" in problem for problem in sanity(new, old))


def test_fixed_inactive_decoration_with_no_population_is_neutral():
    raw = modern(AllAge={"happiness": {"value": 20}})
    raw["__class__"] = "GenericCityEntity"
    assert effect(raw, "IronAge") == 0
    assert effect(modern(), "IronAge") is None


def test_only_the_two_confirmed_retired_sentinel_levels_are_neutral():
    ids = ["T_AllAge_SportBonus20" + level for level in "abc"]
    old = {cid: dict(width=1, length=1, type="tower") for cid in ids}
    cat = Catalog(build([], old))
    assert [cat.population(cid, "IronAge") for cid in ids] == [0, 0, None]
    assert all("population_v1" not in row for row in old.values())
    # If the legacy ID ever returns, its explicit data takes precedence.
    raw = dict(old[ids[0]], id=ids[0], staticResources={"resources": {"population": 3}})
    assert Catalog(build([raw], old)).population(ids[0], "IronAge") == 3


@pytest.mark.parametrize("era", ["SpaceAgeVenus", "SpaceAgeJupiterMoon", "SpaceAgeTitan",
                                  "StellarAgeDiscovery"])
def test_population_neutral_main_city_decorations_only(era):
    raw = legacy(id=f"D_{era}_Decoration1", __class__="CityEntityDecoration",
                 requirements={"cost": {"resources": {"money": 10}}})
    for grid in ("spaceColony", "settlement", "main"):
        raw["abilities"] = [{"allowedPlacements": [{"gridId": grid}]}]
        assert effect(raw, era) == (0 if grid == "main" else None)
    raw["requirements"]["cost"]["resources"] = {}
    assert effect(raw, era) is None
    active = modern()
    active.update(id="W_MultiAge_ONBOARD25A1Active", __class__="GenericCityEntity")
    assert effect(active, era) is None


@pytest.mark.parametrize("comp", [None, [], {"staticResources": None},
                                  {"staticResources": {"resources": []}},
                                  {"staticResources": {"resources": {"resources": []}}}])
def test_empty_game_objects_leave_other_eras_usable(comp):
    raw = modern(IronAge=comp, ModernEra=resources(40))
    raw["__class__"] = "GenericCityEntity"
    assert effect(raw, "IronAge") is None
    assert effect(raw, "ModernEra") == 40


def test_ambiguous_legacy_population_does_not_stop_build(caplog):
    bad = legacy(entity_levels=[{"era": "IronAge", "provided_population": n} for n in (30, 40)])
    good = modern(IronAge=resources(12))
    cat = Catalog(build([bad, good], {}))
    assert cat.size(bad["id"]) == (2, 3)
    assert cat.population(bad["id"], "IronAge") is None
    assert bad["id"] in caplog.text
    assert cat.population(good["id"], "IronAge") == 12


def test_workflow_uses_the_population_version():
    from foeopt.catalog_build import POPULATION_VERSION
    workflow = (Path(__file__).parents[1] / ".github/workflows/catalog.yml").read_text()
    assert f'"$prev_population" = "{POPULATION_VERSION}"' in workflow
    assert f".population_version == {POPULATION_VERSION} and .population_entries > 0" in workflow


def test_malformed_inner_object_isolated_even_with_common_population(caplog):
    bad = modern(AllAge=resources(7), IronAge={"staticResources": {"resources": 3}})
    assert effect(bad, "IronAge") is None
    assert bad["id"] in caplog.text


def test_bad_placement_record_does_not_make_a_decoration_neutral():
    raw = legacy(__class__="CityEntityDecoration", requirements={"cost": {"resources": {"money": 1}}},
                 abilities=[{"allowedPlacements": 7}])
    assert effect(raw, "IronAge") is None
