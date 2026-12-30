"""Read Great Building effects from the original upload, outside solver geometry.

Values are reported effects, never an effective city total. See docs/great-buildings.md
for the level-table comparison and the two distinct meanings of amount.
"""
from __future__ import annotations

import math

from foeopt.model import Layout


def is_great_building(cid: str, kind: str) -> bool:
    return kind == "greatbuilding" or (isinstance(cid, str) and cid.startswith("X_"))


# Units refer to the export's value, not the website's first column.
_NUMBERS = {
    "population", "happiness", "money", "supplies", "clan_goods", "clan_goods_extended",
    "random_goods", "previous_era_goods", "special_goods", "strategy_points", "medals",
    "penal_unit", "science_ally_boost", "military_ally_boost",
}
_COMBAT = {
    "advanced_tactics", "military_boost", "fierce_resistance", "attack_boost",
    "defense_boost", "attacker_defense_boost", "defender_attack_boost",
}
_PERCENTAGES = _COMBAT | {
    "critical_hit_chance", "all_units_critical_hit_chance", "contribution_boost",
    "contribution_boost_gold", "allies_quest_boost", "goods_production_boost",
    "special_goods_production_boost", "quest_boost", "helping_hands", "helping_hands_boosted",
}
# Multi-column effects, in (value, amount) order. -1 is an absent amount.
_PAIRED = {
    **dict.fromkeys(("algorithmic_core", "diplomatic_gifts", "double_collection",
                     "guild_raids_double_collection", "first_strike", "second_strike",
                     "money_boost", "supplies_boost", "plunder_repel", "spoils_of_war",
                     "spoils_of_war_enhanced"), ("percent", "number")),
    "aid_goods": ("number", "number"),
    "totem_drop": ("number", "percent"),
    "mysterious_shards": ("number", "percent"),
}
_TARGETS = {"all", "battleground", "guild_expedition", "guild_raids"}


_LIMITED = _PAIRED.keys() - {"money_boost", "supplies_boost"}
_CRITICAL = {"critical_hit_chance", "all_units_critical_hit_chance"}
_POWERS = _LIMITED | _CRITICAL | {"helping_hands", "helping_hands_boosted"}


def _integer(value):
    return value if type(value) is int and 0 <= value <= 2**53 - 1 else None


def _number(value):
    return (type(value) in (int, float) and abs(value) <= 2**53 - 1 and math.isfinite(value))


def _gap(cid, level, effect):
    """Offer one inspection-only field. Never infer that a power is active."""
    field = "value" if effect["value"] is None else "amount"
    kind = effect["type"]
    if kind in _LIMITED and level:
        from foeopt.gb_power_levels import POWER_LEVELS
        for end, amount, value in POWER_LEVELS.get((cid, kind), ()):
            if level <= end:
                if amount is not None and value is not None:
                    if field == "amount" and value == effect["value"]:
                        return {"field": field, "reference": amount}
                    if field == "value" and amount == effect["amount"]:
                        return {"field": field, "reference": value}
                break
    return {"field": field, "reference": None}


def _effect(raw):
    if not isinstance(raw, dict):
        return None
    kind = raw.get("type")
    if not isinstance(kind, str) or not kind.strip():
        return None
    category = raw.get("bonusCategory")
    category = category.get("value") if isinstance(category, dict) else None
    target = raw.get("targetedFeature")
    multiplier = raw.get("isBonusMultiplier", False)
    amount = raw.get("amount")
    value = raw.get("value")
    if value is not None and not _number(value):
        return None
    unit, amount_unit = _PAIRED.get(kind, (None, None))
    if kind in _NUMBERS:
        unit = "number"
    elif kind in _PERCENTAGES:
        unit = "percent"
    if (category not in ("passiveBonus", "productionBonus")
            or (target is not None and not isinstance(target, str))
            or type(multiplier) is not bool
            or (amount is not None and not _number(amount))):
        return None
    if ((target is not None and target not in _TARGETS)
            or (kind in _COMBAT and not target)
            or (multiplier and kind not in _COMBAT)):
        unit = None  # preserve an unfamiliar scope without assigning semantics
    if kind in _POWERS:
        scope = "all" if kind in _CRITICAL else None
        if (category != "passiveBonus" or target != scope or multiplier
                or (value is not None and (value < 0 or (unit == "percent" and value > 100)))
                or (amount not in (None, -1) and (not amount_unit or amount < 0
                    or (amount_unit == "percent" and amount > 100)))):
            unit = None
    if value is None and (kind not in _POWERS or not unit):
        return None
    return dict(type=kind, category=category, value=value, unit=unit,
                amount=None if amount == -1 else amount, amount_unit=amount_unit,
                target=target, multiplier=multiplier)


def _record(entity: dict) -> dict:
    raw = entity.get("bonuses")
    partial = not isinstance(raw, list) or not raw
    by_key = {}
    for entry in raw if isinstance(raw, list) else ():
        effect = _effect(entry)
        if effect is None:
            partial = True
            continue
        key = (effect["type"], effect["target"], effect["category"], effect["multiplier"])
        if key in by_key:
            partial = True
            if by_key[key] != effect:
                by_key[key] = None  # a later repeat cannot resolve a conflict
            continue
        by_key[key] = effect
        if (not effect["unit"] or effect["value"] is None
                or (effect["amount"] is None) != (effect["amount_unit"] is None)):
            partial = True
    effects = [effect for effect in by_key.values() if effect is not None]
    level = _integer(entity.get("level"))
    # Compare duplicates before consulting the table. Preserve both raw fields
    # and keep the import incomplete even when the missing field can be shown.
    for effect in effects if partial else ():
        kind = effect["type"]
        if not effect["unit"] or kind not in _POWERS:
            continue
        missing_value = effect["value"] is None
        missing_amount = kind in _LIMITED and effect["amount"] is None
        if missing_value != missing_amount:
            effect["gap"] = _gap(entity.get("cityentity_id"), level, effect)
    return dict(level=level, max_level=_integer(entity.get("max_level")),
                effects=effects, partial=partial)


def placed(index: dict, layout: Layout) -> dict:
    """Only materialize effects for the actual on-grid instances."""
    if not index:
        return {}
    result = {}
    for b in layout.buildings:
        key = (str(b.entity_id), b.cityentity_id, b.footprint.x, b.footprint.y)
        if is_great_building(b.cityentity_id, b.type) and key in index:
            source, entity = index[key]
            # Even at different anchors, two placed rows cannot share an instance ID.
            result[key[0]] = {"source": source, **_record({} if key[0] in result else entity)}
    return result
