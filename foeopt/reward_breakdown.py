"""Explain the selected collection. The statistics snapshot owns the amounts."""
from enum import IntEnum

from foeopt.playstyles import METRICS


# Stable indices in the slim catalogue. A random *kind* of good can still
# have a fixed quantity. Only a weighted choice makes the quantity random.
class Kind(IntEnum):
    FIXED = 0
    RANDOM = 1
    MOTIVATED = 2
    MOTIVATED_RANDOM = 3
    LINKED = 4


_KIND_NAMES = tuple(kind.name.lower() for kind in Kind)

# Mirror ERAS_SPECIAL_TO_NEXT in the API parser. It excludes EarlyMiddleAge.
_SPECIAL_TO_NEXT = {
    "BronzeAge", "IronAge", "HighMiddleAge", "LateMiddleAge", "ColonialAge",
    "IndustrialAge", "ProgressiveEra", "ModernEra", "PostModernEra",
    "ContemporaryEra", "TomorrowEra", "FutureEra",
}
_SPECIAL = METRICS.index("special_goods")
_NEXT = METRICS.index("next_age_goods")
_RESOURCES = {
    "money": "coins", "supplies": "supplies", "medals": "medals",
    "strategy_points": "forge_points", "forgepoint_package": "forgepoint_package",
    "random_special_good_up_to_age": "special_goods", "each_special_goods_up_to_age": "special_goods",
    **{prefix + age: key for prefix in ("all_goods_of_", "random_good_of_")
       for age, key in (("age", "goods"), ("previous_age", "prev_age_goods"), ("next_age", "next_age_goods"))},
}
_PACKS = {"small_forgepoint_package": 2, "medium_forgepoint_package": 5, "large_forgepoint_package": 10}
_INDICES = {METRICS.index(k) for k in (*_RESOURCES.values(), "guild_goods")}


def _number(n):
    return type(n) in (float, int) and 0 < n <= 1e15


def _amounts(product, rewards):
    kind = product.get("type")
    if kind == "resources":
        for key, n in product["playerResources"]["resources"].items():
            if key in _RESOURCES:
                yield _RESOURCES[key], n
    elif kind == "guildResources":
        goods = product["guildResources"]["resources"].get("all_goods_of_age")
        if goods is not None:
            yield "guild_goods", goods
    elif kind == "genericReward":
        key = product["reward"]["id"]
        reward = rewards.get(key, {})
        if reward.get("type") == "forgepoint_package" and key in _PACKS:
            if not _number(reward["amount"]):
                raise ValueError
            yield "forgepoint_package", _PACKS[key] * reward["amount"]


def _products(products, rewards, *, linked=False):
    for product in products:
        motivated = product.get("onlyWhenMotivated", False)
        if type(motivated) is not bool:
            raise ValueError
        if product.get("type") == "random":
            if linked:
                raise ValueError  # no verified random chain link format
            for choice in product["products"]:
                chance, child = choice["dropChance"], choice["product"]
                if not _number(chance) or chance > 1 or child.get("type") == "random":
                    raise ValueError
                needs = child.get("onlyWhenMotivated", False)
                if type(needs) is not bool:
                    raise ValueError
                for key, n in _amounts(child, rewards):
                    if not _number(n):
                        raise ValueError
                    yield METRICS.index(key), Kind.MOTIVATED_RANDOM if motivated or needs else Kind.RANDOM, n * chance
        else:
            if linked and motivated:
                raise ValueError
            source = Kind.LINKED if linked else Kind.MOTIVATED if motivated else Kind.FIXED
            for key, n in _amounts(product, rewards):
                if not _number(n):
                    raise ValueError
                yield METRICS.index(key), source, n


def _compact(products, rewards, linked=False):
    values = []
    for index, kind, n in _products(products, rewards, linked=linked):
        values.extend((index, int(kind), n))
    return values


def reward_scopes(components, cycles):
    """Keep triples of metric index, kind and amount. Omit a definition
    if a malformed choice could make a partial sum look authoritative."""
    result = {}
    try:
        for era, comp in components.items():
            if not isinstance(comp, dict):
                continue
            rewards = (comp.get("lookup") or {}).get("rewards") or {}
            if "production" in comp:
                seconds = cycles.get(era)
                if not seconds:
                    return {}
                selected = next(o for o in comp["production"]["options"] if o["time"] == seconds)
                values = _compact(selected["products"], rewards)
                if values:
                    result[era] = values
            config = (comp.get("chain") or {}).get("config") or {}
            if config.get("__class__") == "ChainLinkConfig":
                bonus, = config["bonuses"]
                if type(bonus.get("level")) is not int or bonus["level"] != 1:
                    return {}
                values = _compact(bonus.get("productions", []), rewards, linked=True)
                if values:
                    result["link:" + era] = values
    except (AttributeError, KeyError, TypeError, ValueError, StopIteration):
        return {}
    return result


def valid_rewards(values):
    return (isinstance(values, list) and bool(values) and len(values) % 3 == 0
            and all(type(i) is int and i in _INDICES and type(k) is int and 0 <= k < len(Kind) and _number(n)
                    for i, k, n in zip(values[::3], values[1::3], values[2::3])))


def split_rewards(definition, era, linked):
    """Combine the common and era-specific parts, including active links only."""
    scopes = definition.get("rewards_v1")
    if not isinstance(scopes, dict) or not isinstance(era, str):
        return {}
    result = {}
    for age in ("AllAge", era) if era != "AllAge" else ("AllAge",):
        for key in (age, "link:" + age) if linked else (age,):
            if key not in scopes:
                continue
            values = scopes[key]
            if not valid_rewards(values):
                return {}
            for i, k, n in zip(values[::3], values[1::3], values[2::3]):
                if (k == Kind.LINKED) != (key != age):
                    return {}
                if i == _SPECIAL and era in _SPECIAL_TO_NEXT:
                    i = _NEXT
                parts = result.setdefault(i, {})
                kind = _KIND_NAMES[k]
                parts[kind] = parts.get(kind, 0) + n
    return result
