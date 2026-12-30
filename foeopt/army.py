"""Army bonuses of a loaded city, by army and by game mode.

Keep source bonuses separate from estimated totals. GBG and GE inherit
unmultiplied base stats. Quantum Incursions has its own army.
"""
from __future__ import annotations

from math import floor

from foeopt.great_buildings import is_great_building
from foeopt.playstyles import METRICS

# Castle System permanent combat rewards by level (0–20). Levels without
# an upgrade retain the previous rate. The appearance ID cannot give a level.
CASTLE_COMBAT = (0, 2, 4, 6, 9, 12, 15, 20, 20, 25, 25, 30, 30, 35, 40, 45, 50, 50, 55, 55, 60)

MODES = {"all": "", "battleground": "GBG ", "guild_expedition": "GE ", "guild_raids": "QI "}
CHANNELS = ("Red Attack", "Red Defense", "Blue Attack", "Blue Defense")
_CELLS = {f"{army} {tag}{side}": (mode, f"{army} {side}")
          for mode, tag in MODES.items() for army in ("Red", "Blue") for side in ("Attack", "Defense")}
# Red is the attacking army, Blue the defending one.
EFFECTS = {
    "military_boost": ("Red Attack", "Red Defense"),
    "fierce_resistance": ("Blue Attack", "Blue Defense"),
    "advanced_tactics": CHANNELS,
    "attack_boost": ("Red Attack",),
    "attacker_defense_boost": ("Red Defense",),
    "defender_attack_boost": ("Blue Attack",),
    "defense_boost": ("Blue Defense",),
}


def army(buildings: list[dict], projection: dict, monuments: dict, *, castle_level: int | None = None) -> dict:
    """`bonuses[mode][channel]` is [ordinary buildings, Great Buildings]."""
    if castle_level is not None and (type(castle_level) is not int or not 0 <= castle_level < len(CASTLE_COMBAT)):
        raise ValueError("Invalid Castle System level")
    castle_bonus = CASTLE_COMBAT[castle_level] if castle_level is not None else None
    bonuses = {mode: {c: [0, 0] for c in CHANNELS} for mode in MODES}
    multipliers = []
    rates = {mode: dict.fromkeys(CHANNELS, 0) for mode in MODES}
    for b in buildings:
        entity = str(b["entity_id"])
        if is_great_building(b["cityentity_id"], b.get("type", "")):
            for e in monuments.get(entity, {}).get("effects", ()):
                # An unfamiliar scope has no unit: great_buildings marks it partial.
                if e["value"] is None or e["type"] not in EFFECTS or e["unit"] != "percent":
                    continue
                if e["multiplier"]:
                    for channel in EFFECTS[e["type"]]:
                        rates[e["target"]][channel] += e["value"]
                    multipliers.append(dict(entity=entity, type=e["type"], mode=e["target"], value=e["value"]))
                    continue
                for channel in EFFECTS[e["type"]]:
                    bonuses[e["target"]][channel][1] += e["value"]
            continue
        values = projection["buildings"].get(entity, {}).get("stats", [[]])[-1]
        for i, n in zip(values[::2], values[1::2]):
            if METRICS[i] in _CELLS:
                mode, channel = _CELLS[METRICS[i]]
                bonuses[mode][channel][0] += n

    # Combine the rates before scaling. The already boosted base total must
    # never enter the calculation for another mode.
    totals = {}
    for mode in MODES:
        scopes = ("all", mode) if mode in ("battleground", "guild_expedition") else (mode,)
        totals[mode] = {}
        for channel in CHANNELS:
            amount = sum(sum(bonuses[m][channel]) for m in scopes)
            if "all" in scopes and castle_bonus is not None:
                amount += castle_bonus
            percent = sum(rates[m][channel] for m in scopes)
            totals[mode][channel] = floor(amount * (100 + percent) / 100)
    return dict(bonuses=bonuses, multipliers=multipliers, totals=totals, castle_bonus=castle_bonus)
