"""One rounding decision per possible collection, shared across every view."""
from copy import deepcopy

import pytest

from foeopt.catalog_build import build, manifest, sanity
from foeopt.efficiency import ERAS
from foeopt.production import overview, rates
from foeopt.production_scores import score_production
from scripts.update_efficiency import collect_boosts, compact
from tests.test_efficiency import item
from tests.test_production import PLAYER, b, effect, stats
from tests.test_production_scores import values
from tests.test_reward_breakdown import catalog, production, reward, roll


def views(cat, row, rate=117, **others):
    rows = {"x": row, "z": stats(), **others}
    projection = dict(era=PLAYER, buildings=rows, reference=[["W_X", PLAYER, *row["stats"]]])
    buildings = [b(i, "W_" + i.upper()) for i in rows]
    data = {"boosts": {"W_Z": {PLAYER: [rate, rate, 0, 0]}}}
    city = overview(buildings, projection, data, {}, catalog=cat)
    scores = score_production(buildings, deepcopy(projection), data, {}, catalog=cat)
    return city, scores


@pytest.mark.parametrize("qty,prob,expected", [(8, .25, 4.25), (1, .75, 1.5), (600, .25, 325.5)])
def test_round_real_payout_then_average_for_both_views_and_booster_credit(qty, prob, expected):
    base = qty * prob
    cat = catalog(production(roll(qty, prob, onlyWhenMotivated=True)))
    out, scores = views(cat, stats(forge_points=base))
    assert out["resources"][0]["total"] == expected
    assert out["buildings"]["x"]["production"] == [["forge_points", base, expected]]
    assert values(scores["buildings"]["x"])["forge_points"] == expected
    assert values(scores["buildings"]["z"], "indirect")["forge_points"] == expected - base
    assert values({"stats": scores["reference"][0]})["forge_points"] == expected


def test_fixed_and_random_amounts_round_together_before_averaging_native_cycle():
    choice = roll(1, .25)
    choice["products"].append(dict(dropChance=.25, product=reward(3)))
    cat = catalog(production(reward(1), choice, seconds=172800))
    out, scores = views(cat, stats(forge_points=2), 50)
    # Payout 1, 2 or 4 becomes 2, 3 or 6. Half the time there is no extra FP.
    assert out["resources"][0]["total"] == 1.625
    assert values(scores["buildings"]["z"], "indirect")["forge_points"] == .625


def test_chain_details_and_score_split_the_same_rounded_amount_by_age():
    out, scores = views({}, stats("ProgressiveEra", group="x", goods=1, prev_age_goods=3),
                        20, y=stats("IndustrialAge", group="x", goods=1))
    # One reward of 1 stays 1. The four earlier goods give 5. Split 5 in a 3:1 ratio.
    assert out["resources"][0]["total"] == 6
    for entity, amount in (("x", 4.75), ("y", 1.25)):
        assert out["buildings"][entity]["production"][0][2] == amount
        assert values(scores["buildings"][entity])["prev_age_goods"] == amount


def test_old_or_stale_outcomes_keep_snapshot_estimate():
    cat = catalog(production(roll(8)))
    assert views({}, stats(forge_points=2))[0]["resources"][0]["total"] == 4
    assert views(cat, stats(forge_points=3))[0]["resources"][0]["total"] == 7
    assert manifest(cat, "v")["rolls_v1"] > 0
    retired = build([], cat)
    assert "rolls_v1" not in retired["W_X"]
    assert any("random" in message for message in sanity(retired, cat))
    cat["W_X"]["rolls_v1"] = {"AllAge": [[True, 0, 2]]}
    assert views(cat, stats(forge_points=2))[0]["resources"][0]["total"] == 4
    assert sanity(cat, {})


def test_eligible_base_excludes_packs_exempt_producers_and_great_buildings():
    buildings = [b("x", "W_X"), b("y", "L_AllAge_Expedition16"), b("g", "X_GB")]
    rows = {"x": stats(forge_points=10, forgepoint_package=2), "y": stats(forge_points=5)}
    great = {"g": dict(partial=False, effects=[effect("strategy_points", 50)])}
    data = {"boosts": {"W_X": {PLAYER: [20, 0, 0, 0]}}}
    out = overview(buildings, dict(era=PLAYER, buildings=rows), data, great)
    fp, packs = out["resources"]
    assert (fp["base"], fp["eligible_base"], fp["bonus"], fp["total"]) == (15, 10, 2, 67)
    assert packs["eligible_base"] == packs["bonus"] == 0


def test_seven_api_percentages_preserve_their_units_and_resource():
    source = item("W_X", PLAYER)
    source["analysis"]["extra"].update({
        "FP boost": 117, "Goods Boost": 80, "Guild Goods Production %": 15,
        "Special Goods Production %": 5, "Coin %": 250, "Supplies %": 40, "Medal Boost": 12,
    })
    boosts = {}
    collect_boosts(boosts, source)
    assert dict(rates(compact(source)[-1], {"boosts": boosts}, "W_X", PLAYER)) == {
        "fp": 117, "goods": 80, "guild_goods": 15, "special_goods": 5,
        "coins": 250, "supplies": 40, "medals": 12,
    }


def test_random_booster_counts_its_own_collection_once():
    cat = catalog(production(roll(8)))
    producer = stats(forge_points=2)
    rows = {"x": producer, "y": stats(forge_points=10)}
    data = {"boosts": {"W_X": {PLAYER: [117, 0, 0, 0]}}}
    projection = dict(era=PLAYER, buildings=rows, reference=[["W_X", PLAYER, *producer["stats"]]])
    scores = score_production([b("x", "W_X"), b("y", "W_Y")], projection, data, {}, catalog=cat)
    placed = scores["buildings"]["x"]
    assert values(placed, "indirect")["forge_points"] == 12
    assert values(placed)["forge_points"] == 4.25 + 12
    # Second copy boosts the first from 17 to 27 on a hit and the other producer from 22 to 33.
    assert values({"stats": scores["reference"][0]})["forge_points"] == 6.75 + 2.5 + 11


def test_latest_age_groups_goods_within_each_outcome_before_rounding():
    last = ERAS[-1]
    both = reward(1, "random_good_of_age")
    both["playerResources"]["resources"]["random_good_of_next_age"] = 1
    choice = dict(type="random", products=[
        dict(dropChance=.25, product=both), dict(dropChance=.75, product=reward(1, "random_good_of_age"))])
    cat = catalog(production(choice))
    rows = {"x": stats(last, goods=1, next_age_goods=.25)}
    data = {"boosts": {"W_X": {last: [0, 50, 0, 0]}}}
    city = overview([b("x", "W_X")], dict(era=last, buildings=rows), data, {}, catalog=cat)
    assert city["goods_by_era"] == [dict(key="goods_current", era=last, base=1.25, great=0, total=2.25)]


def test_confirmed_motivated_collections_at_117_fp_and_80_goods_percent():
    rows = {"x": stats(forge_points=15, goods=27), "y": stats(forge_points=6, goods=12)}
    city = overview([b("x", "W_X"), b("y", "W_Y")], dict(era=PLAYER, buildings=rows),
                    {"boosts": {"W_X": {PLAYER: [117, 80, 0, 0]}}}, {})
    assert city["buildings"]["x"]["production"] == [["forge_points", 15, 33], ["goods_current", 27, 49]]
    assert city["buildings"]["y"]["production"] == [["forge_points", 6, 13], ["goods_current", 12, 22]]


def test_confirmed_half_point_rounds_up_on_each_hit_before_averaging():
    # Bar à ramen level 2 paid 326 FP at +117%. Model the same payout
    # in a synthetic 25% slot to check the order of rounding and averaging.
    fixed, fixed_scores = views(catalog(production(reward(150))), stats(forge_points=150))
    random, random_scores = views(catalog(production(roll(150, .25))), stats(forge_points=37.5))
    for city, scores, expected in ((fixed, fixed_scores, 326), (random, random_scores, 81.5)):
        assert city["resources"][0]["total"] == expected
        assert values(scores["buildings"]["x"])["forge_points"] == expected
        assert values({"stats": scores["reference"][0]})["forge_points"] == expected


def test_unreported_guild_option_leaves_the_other_probabilities_intact():
    choice = dict(type="random", products=[
        dict(dropChance=.30, product=reward(10, "random_good_of_age")),
        dict(dropChance=.50, product=reward(15, "random_good_of_age")),
        dict(dropChance=.20, product=dict(type="guildResources",
                                         guildResources={"resources": {"all_goods_of_age": 20}}))])
    city, _ = views(catalog(production(choice)), stats(goods=10.5), 50)
    # The snapshot only reports ordinary goods. A guild roll gives zero of those.
    assert city["buildings"]["x"]["production"] == [["goods_current", 10.5, 16]]
