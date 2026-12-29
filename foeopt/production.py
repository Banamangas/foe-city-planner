"""What a city produces in a day, before and after its production boosts.

Every ordinary building collects once per 24 hours, with the values of the
offline statistics (random rewards count at their average). Boosts of the same
resource add up, whoever gives them, and apply once to the base value. Great
Buildings give boosts but never receive one, nor do the few buildings the game
leaves out. Anything not known is listed, never counted as zero.
See docs/production.md.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from foeopt.efficiency import BOOSTS, ORDER
from foeopt.great_buildings import is_great_building
from foeopt.playstyles import METRICS

# Resource -> the boost that applies to it.
RESOURCES = {
    "forge_points": "fp", "forgepoint_package": None,
    "goods_current": "goods", "goods_next": "goods", "goods_lower": "goods",
    "goods_unverified": "goods", "guild_goods": "guild_goods", "special_goods": "special_goods",
    "coins": "coins", "supplies": "supplies", "medals": "medals",
}
SNAPSHOT_KINDS = ("fp", "goods", "guild_goods", "special_goods")
_ZERO_RATES = (0,) * len(BOOSTS)
_METRIC_BOOSTS = {"Coin %": "coins", "Supplies %": "supplies", "Medal Boost": "medals"}
_GOODS = {"goods": 0, "next_age_goods": 1, "prev_age_goods": -1}
_GREAT_BOOSTS = {"money_boost": "coins", "supplies_boost": "supplies",
                 "goods_production_boost": "goods", "special_goods_production_boost": "special_goods"}
_GREAT_OUTPUT = {"strategy_points": "forge_points", "money": "coins", "supplies": "supplies",
                 "medals": "medals", "clan_goods": "guild_goods", "special_goods": "special_goods",
                 "random_goods": "goods_current", "previous_era_goods": "goods_lower"}
# "Guild goods across three ages": the export does not say whether the value is a total.
_UNVERIFIED_OUTPUT = {"clan_goods_extended"}
# Wishing wells and the Castle System.
_NEVER_BOOSTED = ("L_AllAge_EasterBonus1", "L_AllAge_Expedition16", "L_AllAge_ShahBonus17",
                  "CastleSystem")


def _goods_age(era: str | None, offset: int) -> int | None:
    if era not in ORDER:
        return None
    return min(ORDER[era] + offset, len(ORDER) - 1)


def goods_bucket(era: str | None, offset: int, player: str | None) -> str:
    """The era a reward really has, seen from the player's. In the newest era of
    the game, "next era" rewards are goods of that same era."""
    age = _goods_age(era, offset)
    if age is None or player not in ORDER:
        return "goods_unverified"
    gap = age - ORDER[player]
    if gap > 1:
        return "goods_unverified"
    return ("goods_lower", "goods_current", "goods_next")[max(gap, -1) + 1]


def boosted(base: float, percent: float) -> float:
    """One collection. The game shows whole amounts; an average reward keeps its fraction."""
    n = base * (100 + percent) / 100
    return math.floor(n + .5) if float(base).is_integer() else n


@dataclass
class Collections:
    percent: dict
    sources: dict
    unknown: list
    great: dict
    amounts: dict
    exempt: set
    details: dict
    members: dict
    shares: dict


def outputs(values, era, player):
    """Reward keys and actual ages for one building's sparse statistics."""
    for i, n in zip(values[::2], values[1::2]):
        key = METRICS[i]
        if key in _GOODS:
            offset = _GOODS[key]
            yield goods_bucket(era, offset, player), _goods_age(era, offset), n
        elif key in RESOURCES:
            yield key, None, n


def rates(values, data, cid, era, linked=False):
    for i, n in zip(values[::2], values[1::2]):
        kind = _METRIC_BOOSTS.get(METRICS[i])
        if kind and n:
            yield kind, n
    if "boosts" not in data:
        return
    own = data["boosts"].get(cid, {}).get(era)
    extra = data.get("chains", {}).get(cid, {}).get("boosts", {}).get(era) if linked else None
    if own or extra:
        for kind, n, m in zip(SNAPSHOT_KINDS, own or _ZERO_RATES, extra or _ZERO_RATES):
            if n + m:
                yield kind, n + m


def exempt_from_boosts(cid):
    return any(s in cid for s in _NEVER_BOOSTED)


def collect(buildings: list[dict], projection: dict, data: dict, monuments: dict) -> Collections:
    """Group ordinary rewards once by collection and reward age for both views."""
    player = projection["era"]
    percent = {k: 0 for k in RESOURCES.values() if k}
    sources = {k: [] for k in percent}
    unknown, great = [], {k: 0 for k in RESOURCES}
    # A linked piece contributes to its main's collection. Earlier-age goods
    # share a display line but awards of different ages round separately.
    collections = {k: {} for k in RESOURCES}
    exempt = set()
    details: dict[str, dict] = {}
    members: dict[str, int] = {}   # buildings per collection
    shares = {k: {} for k in RESOURCES}

    def give(kind, entity, value):
        if value:
            details.setdefault(entity, {}).setdefault("gives", []).append([kind, value])
            percent[kind] += value
            sources[kind].append([entity, value])

    for b in buildings:
        entity, cid = str(b["entity_id"]), b["cityentity_id"]
        if b["is_townhall"]:
            continue
        if is_great_building(cid, b.get("type", "")):
            record = monuments.get(entity)
            if not record or record["partial"]:
                unknown.append(entity)
            for e in record["effects"] if record else ():
                if e["multiplier"]:
                    continue
                if e["type"] in _GREAT_BOOSTS:
                    give(_GREAT_BOOSTS[e["type"]], entity, e["value"])
                elif e["category"] == "productionBonus" and e["type"] in _GREAT_OUTPUT:
                    great[_GREAT_OUTPUT[e["type"]]] += e["value"]
                elif e["type"] in _UNVERIFIED_OUTPUT and entity not in unknown:
                    unknown.append(entity)
            continue
        row = projection["buildings"].get(entity, {})
        if "stats" not in row:
            unknown.append(entity)
            continue
        era, values = row["era"], row["stats"][-1]
        details[entity] = {"era": era, "stats": values}
        main = row.get("group", entity)
        if exempt_from_boosts(cid):
            exempt.add(entity)
        members[main] = members.get(main, 0) + 1
        for kind, n in rates(values, data, cid, era, main != entity):
            give(kind, entity, n)
        for key, age, n in outputs(values, era, player):
            amounts = collections[key]
            amounts[main, age] = amounts.get((main, age), 0) + n
            # At the last age, current and next rewards share an age.
            parts = shares[key].setdefault((entity, main), {})
            parts[age] = parts.get(age, 0) + n

    return Collections(percent, sources, unknown, great, collections, exempt, details, members, shares)


def overview(buildings: list[dict], projection: dict, data: dict, monuments: dict) -> dict:
    """`projection` is foeopt.efficiency.project for the same buildings, so the
    era, the exact variant and the chain bonuses match the playstyle scores.
    `buildings` holds the same numbers per building: raw statistics (pairs of
    metric index and value), [resource, base, boosted] and the boosts it gives.
    A chain is rounded as one collection, so its members' shares are not."""
    city = collect(buildings, projection, data, monuments)
    resources = []
    for key, kind in RESOURCES.items():
        amounts = city.amounts[key]
        base = sum(amounts.values())
        if not base and not city.great[key]:
            continue
        rate = 0 if kind is None else city.percent[kind]
        if "boosts" not in data and kind in SNAPSHOT_KINDS:
            rate = None   # statistics older than boost support
        after = None if rate is None else sum(
            boosted(value, 0 if main in city.exempt else rate)
            for (main, _), value in amounts.items())
        for (entity, main), parts in city.shares[key].items():
            # A piece of a chain has no collection of its own: its share is exact.
            own = None if rate is None else sum(
                n * (100 + (0 if main in city.exempt else rate)) / 100 if city.members[main] > 1
                else boosted(n, 0 if main in city.exempt else rate) for n in parts.values())
            city.details[entity].setdefault("production", []).append([key, sum(parts.values()), own])
        resources.append(dict(key=key, base=base, boost=kind, percent=rate, great=city.great[key],
                              bonus=None if after is None else after - base,
                              total=None if after is None else after + city.great[key]))
    return dict(era=projection["era"], resources=resources, unknown=city.unknown, buildings=city.details,
                sources={k: v for k, v in city.sources.items() if v})
