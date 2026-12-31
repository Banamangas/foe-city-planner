"""Explain the existing daily base without changing the amount or its boosts."""
import pytest

from foeopt.catalog_build import build, manifest, sanity
from foeopt.production import overview
from tests.test_production import PLAYER, b, stats


def reward(n, key="strategy_points", **extra):
    return dict(type="resources", playerResources={"resources": {key: n}}, **extra)


def roll(n, p=.25, **extra):
    return dict(type="random", products=[dict(dropChance=p, product=reward(n))], **extra)


def production(*products, seconds=86400):
    return dict(production={"options": [dict(products=list(products), time=seconds)]})


def catalog(common, **specific):
    return build([dict(id="W_X", width=2, length=3, components=dict(AllAge=common, **specific))], {})


def run(cat, row, **extra):
    rows = {"x": row, **extra}
    return overview([b(k, "W_" + k.upper()) for k in rows], dict(era=PLAYER, buildings=rows),
                    {"boosts": {"W_X": {PLAYER: [50, 0, 0, 0]}}}, {}, catalog=cat)


def test_same_amount_can_be_random_fixed_or_require_motivation():
    cat = catalog(production(reward(5), roll(20)), **{PLAYER: production(
        reward(5, onlyWhenMotivated=True), roll(20, onlyWhenMotivated=True))})
    result = run(cat, stats(forge_points=20))
    assert result["base_breakdown"]["forge_points"] == {
        "fixed": 5, "random": 5, "motivated": 5, "motivated_random": 5}
    assert result["resources"][0]["total"] == 30


def test_native_period_24h_choice_goods_age_and_fp_pack():
    options = production(reward(1, "random_good_of_age"))["production"]["options"]
    options += [dict(time=3600, products=[reward(400, "random_good_of_age")])]
    cat = catalog(dict(production=dict(options=options)))
    assert run(cat, stats(era="IronAge", goods=1))["base_breakdown"] == {"goods_lower": {"fixed": 1}}
    pack = dict(type="genericReward", reward={"id": "medium_forgepoint_package"})
    cat = catalog(dict(**production(pack, seconds=172800), lookup={"rewards": {
        "medium_forgepoint_package": dict(type="forgepoint_package", amount=2)}}))
    assert run(cat, stats(forgepoint_package=10))["base_breakdown"] == {"forgepoint_package": {"fixed": 5}}


def test_only_connected_links_use_conditional_rewards_and_the_head_period():
    cat = catalog(dict(chain={"config": {"__class__": "ChainLinkConfig",
        "bonuses": [dict(level=1, productions=[reward(6)])]}}))
    cat["W_H"] = {"cycles_v1": {"AllAge": 172800}}
    result = run(cat, stats(forge_points=6, group="h"), h=stats())
    assert result["base_breakdown"] == {"forge_points": {"linked": 3}}
    assert run(cat, stats(forge_points=6))["base_breakdown"] == {"forge_points": {"unknown": 6}}


@pytest.mark.parametrize("p", [True, -1, 1.1, None, "0.5", float("nan")])
def test_bad_chance_cannot_create_guaranteed_production(p):
    cat = catalog(production(reward(2), roll(10, p)))
    assert run(cat, stats(forge_points=2))["base_breakdown"]["forge_points"] == {"unknown": 2}


def test_stale_data_is_unclassified_per_metric_and_old_catalogues_work():
    cat = catalog(production(reward(5), reward(10, "money")))
    assert run(cat, stats(forge_points=4, coins=10))["base_breakdown"] == {
        "forge_points": {"unknown": 4}, "coins": {"fixed": 10}}
    assert run({}, stats(forge_points=4))["base_breakdown"] == {"forge_points": {"unknown": 4}}
    assert manifest(cat, "v")["rewards_v1"] > 0
    retired = build([], cat)
    assert "rewards_v1" not in retired["W_X"]
    assert any("reward" in message for message in sanity(retired, cat))


def test_special_goods_follow_the_api_era_and_stale_links_stay_unknown():
    cat = catalog(production(reward(5, "random_special_good_up_to_age", onlyWhenMotivated=True)))
    assert run(cat, stats(next_age_goods=5))["base_breakdown"] == {"goods_next": {"motivated": 5}}
    assert run(cat, stats(era="ArcticFuture", special_goods=5))["base_breakdown"] == {
        "special_goods": {"motivated": 5}}
    cat["W_X"]["rewards_v1"] = {"AllAge": [0, 4, 5]}
    assert run(cat, stats(forge_points=5))["base_breakdown"] == {"forge_points": {"unknown": 5}}
