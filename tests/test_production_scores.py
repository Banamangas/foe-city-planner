"""Production credits on the original city, using synthetic collections."""
from copy import deepcopy

import pytest

from foeopt.playstyles import METRICS
from foeopt.production_scores import score_production
from tests.test_production import PLAYER, b, effect, stats


def score(rows, boosts=None, monuments=None, reference=(), chains=None, ids=None):
    ids = ids or {}
    buildings = [b(i, ids.get(i, f"W_{i}")) for i in rows] + [b(i, "X_GB") for i in monuments or {}]
    data = {"chains": chains or {}}
    if boosts is not None:
        data["boosts"] = {cid: {PLAYER: values} for cid, values in boosts.items()}
    projection = {"era": PLAYER, "buildings": deepcopy(rows),
                  "reference": [[cid, row["era"], *row["stats"]] for cid, row in reference]}
    return score_production(buildings, projection, data, monuments or {})


def values(row, field=None):
    pairs = row.get(field, []) if field else row["stats"][4]
    return {METRICS[i]: n for i, n in zip(pairs[::2], pairs[1::2])}


def test_pure_booster_credits_only_eligible_output():
    rows = {"1": stats(forge_points=100), "2": stats(), "3": stats(forge_points=50, forgepoint_package=10)}
    gb = {"g": dict(partial=False, effects=[effect("strategy_points", 40)])}
    out = score(rows, {"W_2": [20, 0, 0, 0]}, gb, ids={"3": "L_AllAge_Expedition16"})
    city = out["buildings"]
    assert values(city["1"]) == {"forge_points": 120}
    assert values(city["2"]) == values(city["2"], "indirect") == {"forge_points": 20}
    assert values(city["3"]) == {"forge_points": 50, "forgepoint_package": 10}
    assert out["boostPeaks"] == {"forge_points": 20}


def test_mixed_producer_and_catalog_addition_count_self_once_and_round_by_collection():
    mixed = stats(forge_points=15, Population=-2)
    rows = {"1": stats(forge_points=5), "2": mixed, "3": stats(forge_points=5)}
    boost = {"W_2": [10, 0, 0, 0]}
    out = score(rows, boost, reference=[("W_2", mixed)])
    # 17 on itself, 1 on each other producer. Adding a further copy
    # gives 18 on itself, +1 on the placed copy, no change on the two 5s.
    assert values(out["buildings"]["2"]) == {"forge_points": 19, "Population": -2}
    assert values(out["buildings"]["2"], "indirect") == {"forge_points": 2}
    assert values({"stats": out["reference"][0]})["forge_points"] == 19
    assert values(mixed)["forge_points"] == 15


def test_goods_use_reward_era_and_great_boost_only_affects_ordinary_collections():
    gb = {"g": dict(partial=False, effects=[effect("goods_production_boost", 20, "passiveBonus"),
                                            effect("random_goods", 50)])}
    rows = {"1": stats("ProgressiveEra", goods=10, next_age_goods=20), "2": stats(goods=10)}
    out = score(rows, {"W_2": [0, 10, 0, 0]}, gb)
    assert values(out["buildings"]["1"]) == {"prev_age_goods": 13, "goods": 26}
    assert values(out["buildings"]["2"], "indirect") == {"prev_age_goods": 1, "goods": 2}
    assert values(out["buildings"]["2"]) == {"prev_age_goods": 1, "goods": 15}


def test_chain_credits_one_collection_and_one_rate_change_on_other_buildings():
    rows = {"1": stats(group="1", forge_points=1), "2": stats(group="1", forge_points=1),
            "3": stats(forge_points=1)}
    chain = {"W_2": {"boosts": {PLAYER: [25, 0, 0, 0]}}}
    city = score(rows, {"W_1": [25, 0, 0, 0]}, chains=chain)["buildings"]
    assert sum(values(city[i])["forge_points"] for i in ("1", "2")) == 4
    assert sum(values(city[i], "indirect")["forge_points"] for i in ("1", "2")) == 1
    assert values(city["3"]) == {"forge_points": 2}


def test_partial_and_legacy_data_keep_base_and_mark_missing_boosts():
    rows = {"1": stats(forge_points=2, coins=10, Coin_pct=20), "2": {"reason": "missingEra"}}
    out = score(rows)
    assert out["partialProduction"] and out["missingBoosts"]
    assert values(out["buildings"]["1"]) == {"forge_points": 2, "coins": 12, "Coin %": 20}
    assert out["buildings"]["2"] == rows["2"]


@pytest.mark.parametrize("name,boost", [("guild_goods", [0, 0, 50, 0]), ("special_goods", [0, 0, 0, 50]),
                                       ("medals", "Medal Boost"), ("coins", "Coin %"), ("supplies", "Supplies %")])
def test_fractional_rewards(name, boost):
    raw = isinstance(boost, str)
    rows = {"1": stats(**{name: 2.5}), "2": stats(**({boost: 50} if raw else {}))}
    city = score(rows, {} if raw else {"W_2": boost})["buildings"]
    assert values(city["1"])[name] == 3.75
    assert values(city["2"], "indirect")[name] == 1.25


def test_catalog_addition_applies_own_rate_and_credits_the_original_producer_once():
    rows = {"1": stats(forge_points=100)}
    candidate = stats(forge_points=20)
    out = score(rows, {"W_1": [10, 0, 0, 0], "W_2": [20, 0, 0, 0]},
                reference=[("W_2", candidate), ("L_AllAge_Expedition16", candidate)])
    assert [values({"stats": r})["forge_points"] for r in out["reference"]] == [26 + 20, 20]
    assert out["boostPeaks"] == {"forge_points": 20}
    assert values(out["buildings"]["1"]) == {"forge_points": 110}


def test_unknown_goods_age_does_not_hide_known_boosted_fp():
    rows = {"1": stats("FutureEra", goods=12, forge_points=20), "2": stats()}
    out = score(rows, {"W_2": [50, 0, 0, 0]})
    assert out["partialProduction"]
    assert values(out["buildings"]["1"]) == {"forge_points": 30, "goods": 12}
