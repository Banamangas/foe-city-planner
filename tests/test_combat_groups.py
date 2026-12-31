"""The game defines the icon grouping. Equal numbers alone say nothing."""
import pytest

from foeopt.army import army
from foeopt.catalog_build import build, manifest, sanity
from foeopt.playstyles import METRICS
from foeopt.production import overview
from tests.test_production import PLAYER, b, stats


def boost(kind, value=50, mode="battleground"):
    return dict(type=kind, targetedFeature=mode, value=value)


def catalog(*boosts, **components):
    components["AllAge"] = {"boosts": {"boosts": list(boosts)}}
    return build([dict(id="W_Test", width=2, length=3, components=components)], {})


def detail(cat, row):
    buildings = [b("1", "W_Test")]
    projection = {"era": PLAYER, "buildings": {"1": row}}
    before = army(buildings, projection, {})
    result = overview(buildings, projection, {"boosts": {}}, {}, catalog=cat)
    assert army(buildings, projection, {}) == before
    item = result["buildings"]["1"]
    assert item["stats"] == row["stats"][-1]
    return item.get("combat_groups")


BLUE = {"Blue GBG Attack": 50, "Blue GBG Defense": 50}
PAIR = boost("att_def_boost_defender")


def test_combined_vs_two_equal_independent_bonuses():
    row = stats(**BLUE)
    assert detail(catalog(PAIR), row) == [
        ["fierce_resistance", "battleground", 50, [METRICS.index(k) for k in BLUE]]]
    assert not detail(catalog(boost("att_boost_defender"), boost("def_boost_defender")), row)
    assert not detail(catalog(boost("att_def_boost_defender_multiplier")), row)
    assert not detail(catalog(boost("att_def_boost_defender", mode="unknown")), row)


def test_overlapping_combined_and_single_bonuses_use_their_own_values_and_era():
    cat = catalog(PAIR, **{PLAYER: {"boosts": {"boosts": [
        boost("att_def_boost_attacker_defender", 33), boost("att_boost_defender", 5)]}}})
    values = {"Red GBG Attack": 33, "Red GBG Defense": 33, "Blue GBG Attack": 88, "Blue GBG Defense": 83}
    groups = detail(cat, stats(**values))
    assert [(kind, n, len(indices)) for kind, _, n, indices in groups] == [
        ("fierce_resistance", 50, 2), ("advanced_tactics", 33, 4), ("defender_attack_boost", 5, 1)]
    assert not detail(cat, stats(era="IronAge", **values))


@pytest.mark.parametrize("bad", [None, {}, {"AllAge": [[[], "all", 4]]}, {"AllAge": [["military_boost", "all", True]]}])
def test_old_malformed_or_out_of_sync_metadata_keeps_individual_stats(bad):
    assert not detail({"W_Test": {"combat_v1": bad}}, stats(**BLUE))
    assert not detail(catalog(PAIR), stats(**{**BLUE, "Blue GBG Defense": 51}))
    assert not detail(catalog(PAIR), stats(**{"Blue GBG Attack": 50}))


def test_era_single_can_overlap_an_all_age_pair():
    cat = catalog(PAIR, **{PLAYER: {"boosts": {"boosts": [boost("def_boost_defender", 2)]}}})
    groups = detail(cat, stats(**{**BLUE, "Blue GBG Defense": 52}))
    assert [row[2] for row in groups] == [50, 2]


def test_link_bonuses_require_a_connected_piece():
    cat = catalog(**{PLAYER: {"chain": {"config": {"__class__": "ChainLinkConfig",
        "bonuses": [{"level": 1, "boosts": [PAIR]}]}}}})
    assert detail(cat, stats(group="head", **BLUE))
    assert not detail(cat, stats(**BLUE))


def test_refresh_drops_retired_boosts_and_detects_loss():
    cat = catalog(PAIR)
    assert manifest(cat, "v1")["combat_v1"] == 1
    retired = build([], cat)
    assert "combat_v1" not in retired["W_Test"]
    assert any("combat" in message for message in sanity(retired, cat))
