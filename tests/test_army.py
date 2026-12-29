"""Army bonuses by mode, with made-up buildings only."""
from foeopt.army import CHANNELS, army
from tests.test_production import PLAYER, b, effect, stats


def fx(kind, value, target="all", multiplier=False, unit="percent"):
    return {**effect(kind, value, "passiveBonus", multiplier), "target": target, "unit": unit}


def run(rows, *effects):
    out = army([b(i, f"W_{i}") for i in rows] + [b("g", "X_Test", "greatbuilding")],
               {"era": PLAYER, "buildings": rows}, {"g": dict(partial=False, effects=list(effects))})
    return {m: {c: v for c, v in cells.items() if any(v)} for m, cells in out["bonuses"].items()}, out["multipliers"]


def test_two_sources_add_up_and_modes_never_leak():
    rows = {"1": stats(**{"Red Attack": 10, "Red GBG Attack": 7}), "2": stats(**{"Red Attack": 5, "Blue GE Defense": 3}),
            "3": {"reason": "missingStats"}}
    bonuses, _ = run(rows, fx("military_boost", 100), fx("attack_boost", 4, "guild_raids"))
    assert bonuses == {"all": {"Red Attack": [15, 100], "Red Defense": [0, 100]},
                       "battleground": {"Red Attack": [7, 0]},
                       "guild_expedition": {"Blue Defense": [3, 0]},
                       "guild_raids": {"Red Attack": [0, 4]}}


def test_combined_effects_reach_every_channel_once():
    bonuses, _ = run({}, fx("advanced_tactics", 6), fx("fierce_resistance", 2), fx("defender_attack_boost", 1),
                     fx("defense_boost", 1), fx("attacker_defense_boost", 1))
    assert bonuses["all"] == dict(zip(CHANNELS, ([0, 6], [0, 7], [0, 9], [0, 9])))


def test_multipliers_and_unfamiliar_scopes_stay_out_of_the_sums():
    bonuses, listed = run({}, fx("military_boost", 8, "battleground", True), fx("military_boost", 9, "new_mode", unit=None))
    assert not any(bonuses.values())
    assert listed == [dict(entity="g", type="military_boost", mode="battleground", value=8)]


def test_effective_stats_apply_combined_multiplier_once_to_raw_base_and_mode():
    def calc(extra):
        rows = {"1": stats(**{"Red Attack": 10000, "Blue Defense": 200,
                              "Red GBG Attack": 5000, "Red GE Attack": 50,
                              "Red QI Attack": 100})}
        return army([b("1", "W_1"), b("g", "X_1", "greatbuilding")],
                    {"buildings": rows}, {"g": {"effects": extra}})

    effects = [fx("attack_boost", 5, "all", True),
               fx("military_boost", 10, "battleground", True),
               fx("defense_boost", 3, "guild_expedition", True),
               fx("attack_boost", 2, "guild_raids", True)]
    a = calc(effects)
    assert a["bonuses"]["battleground"]["Red Attack"] == [5000, 0]
    assert a["totals"]["all"]["Red Attack"] == 10500
    assert a["totals"]["battleground"]["Red Attack"] == 17250
    assert a["totals"]["guild_expedition"]["Red Attack"] == 10552
    assert a["totals"]["guild_expedition"]["Blue Defense"] == 206
    assert a["totals"]["battleground"]["Blue Defense"] == 200
    assert a["totals"]["guild_raids"]["Red Attack"] == 102
    assert calc([])["totals"]["battleground"]["Red Attack"] == 15000


def test_separate_multiplier_scopes_floor_the_final_result():
    out = army([b("g", "X_Test", "greatbuilding")], {"buildings": {}},
               {"g": {"effects": [fx("advanced_tactics", 101), fx("advanced_tactics", 17, "battleground"),
                                   fx("military_boost", 3, "battleground", True),
                                   fx("fierce_resistance", 5, "battleground", True),
                                   fx("attack_boost", 200, "other", True, unit=None)]}})
    assert out["totals"]["battleground"] == dict(zip(CHANNELS, [121, 121, 123, 123]))
    assert list(out["totals"]["guild_expedition"].values()) == [101] * 4
    assert not any(out["totals"]["guild_raids"].values())


def test_castle_applies_before_shared_and_mode_rates_and_never_to_qi():
    rows = {"1": stats(**{"Red Attack": 69, "Red GBG Attack": 24, "Blue Defense": 12,
                          "Blue GE Defense": 7, "Red QI Attack": 37})}
    effects = [fx("advanced_tactics", 1, "all", True), fx("military_boost", 3, "battleground", True)]
    def calculate(level):
        return army([b("1", "W_1"), b("g", "X_1", "greatbuilding")],
                    {"buildings": rows}, {"g": {"effects": effects}}, castle_level=level)

    original = calculate(None)
    assert original["totals"]["all"]["Red Attack"] == 69
    for level in [11, 12]:
        out = calculate(level)
        assert out["castle_bonus"] == 30
        assert out["bonuses"] == original["bonuses"]
        assert out["totals"]["all"]["Red Attack"] == 99  # 99.99
        assert out["totals"]["battleground"]["Red Attack"] == 127  # 123 × 1.04
        assert out["totals"]["guild_expedition"]["Blue Defense"] == 49
        assert out["totals"]["guild_raids"] == original["totals"]["guild_raids"]
    assert calculate(13)["castle_bonus"] == 35
    assert calculate(20)["castle_bonus"] == 60


def test_unknown_castle_is_not_zero_and_invalid_levels_are_rejected():
    import pytest
    assert army([], {}, {})["castle_bonus"] is None
    assert army([], {}, {}, castle_level=0)["castle_bonus"] == 0
    for level in [-1, 21, True, 1.5]:
        with pytest.raises(ValueError):
            army([], {}, {}, castle_level=level)
