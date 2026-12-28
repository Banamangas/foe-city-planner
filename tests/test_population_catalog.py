"""Small synthetic fixtures for the offline population data."""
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


@pytest.mark.parametrize("bad", [True, 1.5, "12", None, 2**53])
def test_bad_era_values_never_fall_back_to_common(bad):
    with pytest.raises(ValueError, match="population"):
        build([modern(AllAge=resources(5), IronAge=resources(bad))], {})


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
