"""One visit a day, including native cycles and goods of different ages."""
from copy import deepcopy

import pytest

from foeopt import catalog_build, efficiency
from foeopt.production import overview
from foeopt.production_scores import score_production
from tests.test_production import PLAYER, b, effect, run, stats
from tests.test_production_scores import values


def options(*times):
    return {"production": {"options": [{"time": n, "products": [{}]} for n in times]}}


def catalog(**components):
    return catalog_build.build([dict(id="W_1", width=1, length=1, components=components)], {})


def test_goods_detail_uses_the_same_rounded_collections_and_unboosted_great_buildings():
    rows = {"1": stats("ProgressiveEra", group="1", goods=1, prev_age_goods=1),
            "2": stats("IndustrialAge", group="1", next_age_goods=1),
            "3": stats(goods=2, next_age_goods=4, guild_goods=23, special_goods=6)}
    gb = {"g": dict(partial=False, effects=[effect("random_goods", 7), effect("previous_era_goods", 9)])}
    out, summary = run(rows, gb, {"W_3": {PLAYER: [0, 50, 0, 0]}}, great=[b("g", "X_GB")])
    detail = out["goods_by_era"]
    assert [(r["era"], r["base"], r["great"], r["total"]) for r in detail] == [
        ("PostModernEra", 4, 0, 6), ("ModernEra", 2, 7, 10),
        ("ProgressiveEra", 2, 9, 12), ("IndustrialAge", 1, 0, 2)]
    for key in ("goods_lower", "goods_current", "goods_next"):
        for field in ("base", "great", "total"):
            assert sum(r[field] for r in detail if r["key"] == key) == summary[key][field]


def test_unknown_ages_never_wrap_to_latest_and_legacy_boosts_stay_unknown():
    rows = {"1": stats("BronzeAge", prev_age_goods=1), "2": stats("FutureEra", goods=3)}
    out = overview([b(i, "W_" + i) for i in rows], {"era": PLAYER, "buildings": rows}, {}, {})
    assert [(r["key"], r["era"], r["total"]) for r in out["goods_by_era"]] == [
        ("goods_unverified", "FutureEra", None), ("goods_lower", None, None)]


@pytest.mark.parametrize("seconds,days", [(43200, 1), (86400, 1), (172800, 2), (604800, 7)])
def test_average_after_rounding_agrees_with_booster_loss_and_reference(seconds, days):
    data = {"boosts": {"W_2": {PLAYER: [0, 50, 0, 0]}}}
    cat = catalog(ModernEra=options(seconds))
    rows = {"1": stats(goods=1, medals=50, Population=40), "2": stats()}
    proj = {"era": PLAYER, "buildings": rows, "reference": [["W_1", PLAYER, *rows["1"]["stats"]]]}
    buildings = [b(i, "W_" + i) for i in rows]
    out = overview(buildings, proj, data, {}, catalog=cat)
    assert out["goods_by_era"][0]["total"] == 2 / days
    assert out["buildings"]["1"]["production"] == [
        ["goods_current", 1 / days, 2 / days], ["medals", 50 / days, 50 / days]]
    scored = score_production(buildings, deepcopy(proj), data, {}, catalog=cat)
    assert values(scored["buildings"]["1"]) == {"goods": 2 / days, "medals": 50 / days, "Population": 40}
    assert values(scored["buildings"]["2"], "indirect") == {"goods": 1 / days}
    assert values({"stats": scored["reference"][0]})["medals"] == 50 / days


def test_catalogue_resolves_choices_and_rejects_conflicting_cycles():
    cat = catalog(AllAge=options(86400), ModernEra=options(300, 86400), IronAge=options(172800))
    assert cat["W_1"]["cycles_v1"] == {"AllAge": 86400, "ModernEra": 86400, "IronAge": None}
    assert "cycles_v1" not in catalog_build.build([], cat)["W_1"]


@pytest.mark.parametrize("times", [(), (True,), (0,), (-3,), (None,), (4.5,), (300, 600), (86400, 86400)])
def test_unresolved_cycles_leave_the_estimate_visible_and_identified(times):
    proj = {"era": PLAYER, "buildings": {"1": stats(goods=3)}}
    out = overview([b("1", "W_1")], proj, {"boosts": {}}, {}, catalog=catalog(ModernEra=options(*times)))
    assert out["cycles_unknown"] == ["1"]
    assert out["goods_by_era"][0]["total"] == 3


def test_latest_age_goods_merge_and_round_only_once():
    era = efficiency.ERAS[-1]
    proj = {"era": era, "buildings": {"1": stats(era, goods=1, next_age_goods=1)}}
    out = overview([b("1", "W_1")], proj, {"boosts": {"W_1": {era: [0, 50, 0, 0]}}}, {})
    assert out["goods_by_era"] == [dict(key="goods_current", era=era, base=2, great=0, total=3)]


def test_long_chain_uses_head_cycle_and_scales_only_rewards():
    rows = {"2": stats(group="1", forge_points=1),
            "1": stats(group="1", forge_points=2, forgepoint_package=10, rogues=6, Population=40)}
    proj = {"era": PLAYER, "buildings": rows, "reference": [["W_1", PLAYER, *rows["1"]["stats"]]]}
    cat = catalog(AllAge=options(172800))
    data = {"boosts": {"W_1": {PLAYER: [50, 0, 0, 0]}}}
    buildings = [b(i, "W_" + i) for i in rows]
    out = overview(buildings, proj, data, {}, catalog=cat)
    assert out["resources"][0]["total"] == 2.5
    assert out["cycles_unknown"] == []
    scored = score_production(buildings, proj, data, {}, catalog=cat)
    assert sum(values(row)["forge_points"] for row in scored["buildings"].values()) == 2.5
    assert "indirect" not in scored["buildings"]["1"]
    for row in (scored["buildings"]["1"], {"stats": scored["reference"][0]}):
        amounts = values(row)
        assert (amounts["forgepoint_package"], amounts["rogues"], amounts["Population"]) == (5, 3, 40)


def test_lost_or_malformed_periods_are_rejected():
    cat = catalog(ModernEra=options(86400))
    assert catalog_build.manifest(cat, None)["cycles_v1"] == 1
    assert "unexpected loss of production cycles" in catalog_build.sanity(catalog(), cat)
    cat["W_1"]["cycles_v1"][PLAYER] = True
    assert "invalid production cycles: W_1" in catalog_build.sanity(cat, {})
