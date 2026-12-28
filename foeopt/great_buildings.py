"""Read Great Building effects from the original upload, outside solver geometry.

Values are reported effects, never an effective city total. See docs/great-buildings.md
for the level-table comparison and the two distinct meanings of amount.
"""
from __future__ import annotations

import math

from foeopt.loader import _entity_coords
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


def _integer(value):
    return value if type(value) is int and 0 <= value <= 2**53 - 1 else None


def _number(value):
    return (type(value) in (int, float) and abs(value) <= 2**53 - 1 and math.isfinite(value))


def _effect(raw):
    if not isinstance(raw, dict) or not _number(raw.get("value")):
        return None
    kind = raw.get("type")
    if not isinstance(kind, str) or not kind.strip():
        return None
    category = raw.get("bonusCategory")
    category = category.get("value") if isinstance(category, dict) else None
    target = raw.get("targetedFeature")
    multiplier = raw.get("isBonusMultiplier", False)
    amount = raw.get("amount")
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
    return dict(type=kind, category=category, value=raw["value"], unit=unit,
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
        if not effect["unit"] or (effect["amount"] is None) != (effect["amount_unit"] is None):
            partial = True
    effects = [effect for effect in by_key.values() if effect is not None]
    return dict(level=_integer(entity.get("level")), max_level=_integer(entity.get("max_level")),
                effects=effects, partial=partial)


def index_sources(data: dict) -> dict:
    """Capture source entities before conversion. Map keys need not be instance IDs."""
    # Use the same format precedence as load_layout_from_dict.
    source = "entities" if "entities" in data else (
        "cityData" if "cityData" in data and "mapData" in data else "CityMapData")
    entities = data.get(source) or {}
    rows = entities.values() if isinstance(entities, dict) else entities
    result = {}
    for e in rows:
        cid = e.get("cityentity_id") or e.get("entityId") or ""
        if is_great_building(cid, e.get("type")) and not e.get("isInInventory") and e.get("type") != "street":
            # Match the loader's anchor so an unplaced copy cannot mask a placed one.
            xy = (e.get("x", 0), e.get("y", 0)) if source == "entities" else _entity_coords(e)
            key = (str(e.get("id")), cid, *xy)
            result[key] = (source, e if key not in result else {})
    return result


def placed(index: dict, layout: Layout) -> dict:
    """Only materialize effects for the actual on-grid instances."""
    if not index:
        return {}
    result = {}
    for b in layout.buildings:
        key = (str(b.entity_id), b.cityentity_id, b.footprint.x, b.footprint.y)
        if key in index:
            source, entity = index[key]
            # Even at different anchors, two placed rows cannot share an instance ID.
            result[key[0]] = {"source": source, **_record({} if key[0] in result else entity)}
    return result
