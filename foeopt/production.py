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
_SNAPSHOT_BOOSTS = dict(zip(BOOSTS, ("fp", "goods", "guild_goods", "special_goods")))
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


def overview(buildings: list[dict], projection: dict, data: dict, monuments: dict) -> dict:
    """`projection` is foeopt.efficiency.project for the same buildings, so the
    era, the exact variant and the chain bonuses match the playstyle scores.
    `buildings` holds the same numbers per building: raw statistics (pairs of
    metric index and value), [resource, base, boosted] and the boosts it gives.
    A chain is rounded as one collection, so its members' shares are not."""
    player, chains = projection["era"], data.get("chains", {})
    known = data.get("boosts")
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
        if any(s in cid for s in _NEVER_BOOSTED):
            exempt.add(entity)
        members[main] = members.get(main, 0) + 1
        for name, n in ((METRICS[i], n) for i, n in zip(values[::2], values[1::2])):
            if name in _METRIC_BOOSTS:
                give(_METRIC_BOOSTS[name], entity, n)
                continue
            key, age = name, None
            if name in _GOODS:
                key = goods_bucket(era, _GOODS[name], player)
                age = _goods_age(era, _GOODS[name])
            if key in collections:
                amounts = collections[key]
                amounts[main, age] = amounts.get((main, age), 0) + n
                # At the last age, current and next rewards share an age.
                parts = shares[key].setdefault((entity, main), {})
                parts[age] = parts.get(age, 0) + n
        if known is not None:
            own = known.get(cid, {}).get(era, [0] * len(BOOSTS))
            # A linked piece adds its conditional boosts, like its other bonuses.
            linked = main != entity
            extra = chains.get(cid, {}).get("boosts", {}).get(era) if linked else None
            for name, n, m in zip(BOOSTS, own, extra or [0] * len(BOOSTS)):
                give(_SNAPSHOT_BOOSTS[name], entity, n + m)

    resources = []
    for key, kind in RESOURCES.items():
        amounts = collections[key]
        base = sum(amounts.values())
        if not base and not great[key]:
            continue
        rate = 0 if kind is None else percent[kind]
        if known is None and kind in _SNAPSHOT_BOOSTS.values():
            rate = None   # statistics older than boost support
        after = None if rate is None else sum(
            boosted(value, 0 if main in exempt else rate)
            for (main, _), value in amounts.items())
        for (entity, main), parts in shares[key].items():
            # A piece of a chain has no collection of its own: its share is exact.
            own = None if rate is None else sum(
                n * (100 + (0 if main in exempt else rate)) / 100 if members[main] > 1
                else boosted(n, 0 if main in exempt else rate) for n in parts.values())
            details[entity].setdefault("production", []).append([key, sum(parts.values()), own])
        resources.append(dict(key=key, base=base, boost=kind, percent=rate, great=great[key],
                              bonus=None if after is None else after - base,
                              total=None if after is None else after + great[key]))
    return dict(era=player, resources=resources, unknown=unknown, buildings=details,
                sources={k: v for k, v in sources.items() if v})
