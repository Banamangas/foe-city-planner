"""Daily production: hand-calculated cities, made-up buildings only."""
import json

import pytest

from foeopt import efficiency as eff
from foeopt.playstyles import METRICS
from foeopt.production import boosted, goods_bucket, overview
from scripts.update_efficiency import build
from tests.test_efficiency import pages, sample

PLAYER = "ModernEra"


def b(i, cid, kind="generic_building", **over):
    return dict(entity_id=i, cityentity_id=cid, type=kind, is_townhall=False, **over)


def stats(era=PLAYER, group=None, **values):
    row = dict(era=era, stats=[1, 1, False, False, [x for k, n in values.items()
                                                  for x in (METRICS.index(k.replace("_pct", " %")), n)]])
    return {**row, "group": group} if group else row


def effect(kind, value, category="productionBonus", multiplier=False):
    return dict(type=kind, value=value, category=category, multiplier=multiplier)


def run(rows, monuments=None, boosts=None, chains=None, great=()):
    buildings = [b(i, f"W_{i}") for i in rows] + list(great)
    data = {"boosts": boosts or {}, "chains": chains or {}}
    out = overview(buildings, {"era": PLAYER, "buildings": rows}, data, monuments or {})
    return out, {r["key"]: r for r in out["resources"]}


def test_ordinary_and_great_boosts_add_up_and_never_reach_great_buildings():
    great = [b("g", "X_Test", "greatbuilding")]
    monuments = {"g": dict(partial=False, effects=[
        effect("goods_production_boost", 20, "passiveBonus"), effect("random_goods", 50),
        effect("strategy_points", 100), effect("money_boost", 300, "passiveBonus", True)])}
    out, r = run({"1": stats(forge_points=100, goods=40), "2": stats(forge_points=15)},
                 monuments, {"W_2": {PLAYER: [10, 5, 0, 0]}}, great=great)
    # 100 -> 110 and 15 -> 16.5, shown as 17. The Great Building's 100 stays 100.
    assert (r["forge_points"]["base"], r["forge_points"]["percent"]) == (115, 10)
    assert (r["forge_points"]["bonus"], r["forge_points"]["total"]) == (12, 227)
    assert (r["goods_current"]["percent"], r["goods_current"]["total"]) == (25, 100)
    assert out["sources"] == {"fp": [["2", 10]], "goods": [["2", 5], ["g", 20]]}
    assert out["unknown"] == []


def test_existing_percentages_boost_coins_once():
    _, r = run({"1": stats(coins=1000, Coin_pct=50), "2": stats(coins=200)})
    assert (r["coins"]["base"], r["coins"]["total"]) == (1200, 1800)


def test_packs_and_excluded_buildings_are_not_boosted():
    rows = {"1": stats(forge_points=10, forgepoint_package=4)}
    data = {"boosts": {"L_AllAge_EasterBonus1": {PLAYER: [100, 0, 0, 0]}}, "chains": {}}
    out = overview([b("1", "L_AllAge_EasterBonus1")], {"era": PLAYER, "buildings": rows}, data, {})
    assert [(r["key"], r["total"]) for r in out["resources"]] == [
        ("forge_points", 10), ("forgepoint_package", 4)]


def test_a_linked_piece_adds_its_conditional_boost_only_when_connected():
    chains = {"W_2": {"boosts": {PLAYER: [7, 0, 0, 0]}}}
    linked = {"1": stats(group="1", forge_points=100), "2": stats(group="1", forge_points=0)}
    assert run(linked, chains=chains)[1]["forge_points"]["total"] == 107
    loose = {"1": stats(forge_points=100), "2": {"era": PLAYER, "reason": "chainLoose"}}
    out, r = run(loose, chains=chains)
    assert r["forge_points"]["total"] == 100 and out["unknown"] == ["2"]


def test_unknown_values_are_listed_and_old_statistics_never_mean_no_boost():
    great = [b("g", "X_Test", "greatbuilding"), b("h", "X_Other", "greatbuilding")]
    monuments = {"g": dict(partial=False, effects=[effect("clan_goods_extended", 9)])}
    out, r = run({"1": stats(forge_points=1), "2": {"reason": "missingStats"}}, monuments, great=great)
    assert out["unknown"] == ["2", "g", "h"] and "guild_goods" not in r
    old = overview([b("1", "W_1")], {"era": PLAYER, "buildings": {"1": stats(forge_points=5, coins=5)}}, {}, {})
    assert [(r["key"], r["percent"], r["total"]) for r in old["resources"]] == [
        ("forge_points", None, None), ("coins", 0, 5)]


@pytest.mark.parametrize("era,offset,bucket", [
    ("ProgressiveEra", 0, "lower"), ("ProgressiveEra", 1, "current"), ("ModernEra", 0, "current"),
    ("ModernEra", 1, "next"), ("ModernEra", -1, "lower"), ("IndustrialAge", 0, "lower"),
    ("IndustrialAge", 1, "lower"), ("PostModernEra", 1, "unverified"), (None, 0, "unverified")])
def test_goods_are_named_from_the_players_age(era, offset, bucket):
    assert goods_bucket(era, offset, "ModernEra") == "goods_" + bucket


def test_goods_at_both_ends_of_the_era_list():
    assert goods_bucket("BronzeAge", -1, "ModernEra") == "goods_lower"
    # Nothing is newer than the last era: its "next era" goods are its own.
    assert goods_bucket(eff.ERAS[-1], 1, eff.ERAS[-1]) == "goods_current"
    assert goods_bucket(eff.ERAS[-1], 0, eff.ERAS[-2]) == "goods_next"
    assert goods_bucket(eff.ERAS[-1], 1, eff.ERAS[-2]) == "goods_next"
    assert goods_bucket(eff.ERAS[-2], 1, eff.ERAS[-1]) == "goods_current"
    assert goods_bucket("ModernEra", 0, None) == "goods_unverified"


def test_goods_buckets_add_up_to_the_detail():
    _, r = run({"1": stats("ProgressiveEra", goods=1, next_age_goods=2, prev_age_goods=4),
                "2": stats(goods=8, next_age_goods=16, prev_age_goods=32)})
    assert {k: v["total"] for k, v in r.items()} == {
        "goods_lower": 1 + 4 + 32, "goods_current": 2 + 8, "goods_next": 16}


def test_each_piece_of_a_chain_keeps_its_own_age():
    _, r = run({"1": stats("ProgressiveEra", group="1", next_age_goods=5), "2": stats(group="1", next_age_goods=7)},
               boosts={"W_2": {PLAYER: [0, 100, 0, 0]}})
    assert {k: v["total"] for k, v in r.items()} == {"goods_current": 10, "goods_next": 14}


def test_whole_collections_round_and_averages_do_not():
    assert boosted(15, 10) == 17 and boosted(2.5, 10) == 2.75 and boosted(100, 0) == 100


def _boosted_source():
    rows = sample()
    rows[2]["analysis"]["extra"].update({"FP boost": 2, "Goods Boost": 1})
    return rows


def test_boosts_are_published_beside_the_unchanged_rows(tmp_path):
    plain, new = tmp_path / "plain", tmp_path / "new"
    build(plain, fetch=pages(sample(), []))
    prior = json.loads((plain / eff.MANIFEST).read_bytes())
    build(new, fetch=pages(_boosted_source(), []))
    data = eff.decode((new / eff.ASSET).read_bytes())
    assert data["boosts"] == {"W_MultiAge_WILD21A8b": {"ModernEra": [2, 1, 0, 0]}}
    assert data["metrics"] == list(METRICS)   # installed apps check this list
    assert data["rows"] == eff.decode((plain / eff.ASSET).read_bytes())["rows"]
    # A snapshot from before the boosts is rebuilt although the source is unchanged.
    del prior["boosts"]
    assert build(new, prior, fetch=pages(_boosted_source(), []))
    manifest = json.loads((new / eff.MANIFEST).read_bytes())
    assert manifest["boosts"] == 1
    assert not build(new, manifest, fetch=pages(_boosted_source(), []))
    with pytest.raises(ValueError, match="boosts"):
        build(new, manifest, force=True, fetch=pages(sample(), []))


@pytest.mark.parametrize("bad", [[], {"W": []}, {"W": {"ModernEra": [1]}}, {"W": {"ModernEra": [1, 2, 3, "4"]}}])
def test_malformed_boosts_are_refused(tmp_path, bad):
    build(tmp_path, fetch=pages(sample(), []))
    data = eff.decode((tmp_path / eff.ASSET).read_bytes())
    with pytest.raises(ValueError, match="boosts"):
        eff._validate(json.dumps({**data, "boosts": bad}).encode())


def test_details_per_building_match_the_totals():
    out, r = run({"1": stats(forge_points=15, Population=30), "2": stats(forge_points=5)},
                 boosts={"W_2": {PLAYER: [10, 0, 0, 0]}})
    one, two = out["buildings"]["1"], out["buildings"]["2"]
    assert one["production"] == [["forge_points", 15, 17]] and "gives" not in one
    assert one["stats"] == [METRICS.index("forge_points"), 15, METRICS.index("Population"), 30]
    assert two["gives"] == [["fp", 10]]
    assert r["forge_points"]["total"] == 17 + two["production"][0][2]
    # Two linked pieces make one collection of 3, half each.
    linked, r = run({"1": stats(group="1", forge_points=1), "2": stats(group="1", forge_points=1)},
                    boosts={"W_1": {PLAYER: [50, 0, 0, 0]}})
    assert [linked["buildings"][i]["production"] for i in "12"] == [[["forge_points", 1, 1.5]]] * 2
    assert r["forge_points"]["total"] == 3


def test_one_collection_per_chain_even_if_a_piece_appears_first():
    rows = {"2": stats(group="1", forge_points=1), "1": stats(group="1", forge_points=1),
            "3": stats(forge_points=1)}
    _, r = run(rows, boosts={"W_1": {PLAYER: [50, 0, 0, 0]}})
    # The chain gives 3 and the independent building gives 2.
    assert r["forge_points"]["total"] == 5


def test_chain_goods_round_by_reward_age_before_the_display_buckets():
    rows = {"1": stats("ProgressiveEra", group="1", goods=1, prev_age_goods=1),
            "2": stats("IndustrialAge", group="1", next_age_goods=1)}
    _, r = run(rows, boosts={"W_1": {"ProgressiveEra": [0, 50, 0, 0]}})
    # Two Progressive goods give 3, one Industrial good gives 2.
    assert r["goods_lower"]["total"] == 5


def test_lower_goods_from_different_ages_are_distinct_collections():
    _, r = run({"1": stats("IndustrialAge", goods=1, next_age_goods=1)},
               boosts={"W_1": {"IndustrialAge": [0, 50, 0, 0]}})
    assert r["goods_lower"]["total"] == 4


def test_goods_from_two_chain_pieces_of_the_same_reward_age_round_once():
    rows = {"1": stats(group="1", goods=1), "2": stats("ProgressiveEra", group="1", next_age_goods=1)}
    _, r = run(rows, boosts={"W_1": {PLAYER: [0, 50, 0, 0]}})
    assert r["goods_current"]["total"] == 3


@pytest.mark.parametrize("bad", [False, {}, [], ""])
def test_malformed_falsy_boost_is_not_zero(tmp_path, bad):
    rows = _boosted_source()
    rows[0]["analysis"]["extra"]["FP boost"] = bad
    with pytest.raises(ValueError, match="boost"):
        build(tmp_path, fetch=pages(rows, []))


def test_empty_boost_table_loaded_from_disk_never_means_zero(tmp_path):
    build(tmp_path, fetch=pages(sample(), []))
    data = eff.decode((tmp_path / eff.ASSET).read_bytes())
    projection = {"era": PLAYER, "buildings": {"1": stats(forge_points=10)}}
    output = overview([b("1", "W_1")], projection, data, {})
    assert output["resources"][0]["total"] is None


def test_latest_age_goods_in_details_match_the_collection():
    last = eff.ERAS[-1]
    result = overview([b("1", "W_1")], {"era": last, "buildings": {
        "1": stats(last, goods=1, next_age_goods=1)}},
        {"boosts": {"W_1": {last: [0, 50, 0, 0]}}}, {})
    assert result["resources"][0]["total"] == 3
    assert result["buildings"]["1"]["production"] == [["goods_current", 2, 3]]


def test_conditional_references_do_not_change_production_or_army_totals():
    from foeopt.army import army
    from foeopt.great_buildings import _record

    great = [b("g", "X_OceanicFuture_Landmark3", "greatbuilding")]
    fp = dict(type="strategy_points", value=15, bonusCategory={"value": "productionBonus"})
    passive = {"value": "passiveBonus"}
    powers = [dict(type="double_collection", value=65, bonusCategory=passive),
              dict(type="critical_hit_chance", targetedFeature="all", value=40, bonusCategory=passive)]
    src = dict(cityentity_id="X_OceanicFuture_Landmark3", level=100)
    base = _record(dict(src, bonuses=[fp]))
    mixed = _record(dict(src, bonuses=[fp, *powers]))
    assert mixed["effects"][1]["gap"]["reference"] == 13
    before, _ = run({"1": stats(forge_points=100)}, {"g": base}, great=great)
    after, _ = run({"1": stats(forge_points=100)}, {"g": mixed}, great=great)
    assert before["resources"] == after["resources"]
    assert army(great, {}, {"g": base}) == army(great, {}, {"g": mixed})


def test_inspection_uses_collection_eligibility_even_when_rounding_hides_the_gain():
    rows = {
        "1": stats(forge_points=1, goods=4, prev_age_goods=5, forgepoint_package=3),
        "2": stats(group="3", forge_points=1),
        "3": stats(group="3", forge_points=1),
        "4": stats(forgepoint_package=1, coins=15),
        "5": stats(Supplies_pct=20),
    }
    buildings = [b(i, "L_AllAge_EasterBonus1" if i == "3" else "W_" + i) for i in rows]
    projection = {"era": PLAYER, "buildings": rows}
    data = {"boosts": {"W_1": {PLAYER: [5, 15, 0, 0]}}}
    out = overview(buildings, projection, data, {})
    details = out["buildings"]
    assert ["forge_points", 1, 1] in details["1"]["production"]
    assert details["1"]["receives"] == ["fp", "goods"]
    for i in ("2", "3", "4", "5"):
        assert "receives" not in details[i]
    assert details["2"]["boost_exempt"] and details["3"]["boost_exempt"]
    assert "boost_exempt" not in details["4"]
    old = overview(buildings, projection, {}, {})
    assert "receives" not in old["buildings"]["1"]
