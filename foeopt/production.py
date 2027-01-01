"""What a city produces in a day, before and after its production boosts.

Each ordinary building collects at most once per 24 hours, with the values of the
offline statistics (random rewards count at their average). Boosts of the same
resource add up, whoever gives them, and apply once to the base value. Great
Buildings give boosts but never receive one, nor do the few buildings the game
leaves out. Anything not known is listed, never counted as zero.
See docs/production.md.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from foeopt.combat_groups import display_groups
from foeopt.efficiency import BOOSTS, ERAS, ORDER
from foeopt.great_buildings import GREAT_BOOSTS, GREAT_OUTPUT, is_great_building
from foeopt.playstyles import METRICS
from foeopt.reward_breakdown import split_rewards, verified_roll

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
    return _bucket(age, player)


def _bucket(age, player):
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


DAY = 86400


def cycle_seconds(catalog, cid, era):
    cycles = catalog.get(cid, {}).get("cycles_v1")
    if isinstance(cycles, dict):
        seconds = cycles.get(era, cycles.get("AllAge"))
        if type(seconds) is int and 0 < seconds <= 2**31 - 1:
            return seconds
    return None


def cycle_days(seconds):
    # One visit a day. Longer cycles are averaged after rounding the collection.
    return seconds / DAY if seconds and seconds > DAY else 1


@dataclass
class Collections:
    percent: dict
    sources: dict
    unknown: list
    great: dict
    amounts: dict
    exempt: set
    details: dict
    rolls: dict
    shares: dict
    periods: dict
    cycles_unknown: list

    def share(self, key, main, parts, rounded):
        """Allocate each rounded daily collection once, in proportion to base output."""
        total = 0
        for age, n in parts.items():
            base = self.amounts[key][main, age]
            if base:
                value = rounded[main, age]
                total += value if n == base else value * n / base
        return total


def outputs(values, era, player):
    """Reward keys and actual ages for one building's sparse statistics."""
    for i, n in zip(values[::2], values[1::2]):
        key = METRICS[i]
        if key in _GOODS:
            age = _goods_age(era, _GOODS[key])
            yield _bucket(age, player), age, n
        elif key in RESOURCES:
            yield key, None, n


def random_rewards(definition, era, values, player, linked=False):
    """Keep mutually exclusive quantities separate, even when goods ages coincide."""
    if not definition.get("rolls_v1"):
        return {}
    result = {}
    for chance, items in verified_roll(definition, era, values, linked) or ():
        option = {}
        for key, age, n in outputs(items, era, player):
            option[key, age] = option.get((key, age), 0) + n
        for pair, n in option.items():
            result.setdefault(pair, []).append((n, chance))
    return result


def payouts(base, choices):
    """Possible whole collections and their probabilities, or the snapshot estimate."""
    if not choices:
        return ((base, 1),)
    fixed = base - sum(n * chance for n, chance in choices)
    if fixed < -1e-8 or not math.isclose(fixed, round(fixed), rel_tol=0, abs_tol=1e-8):
        return ((base, 1),)
    fixed = round(fixed)
    outcomes = [(fixed + n, chance) for n, chance in choices]
    # Other rewards in the same slot leave only the fixed amount of this resource.
    remainder = 1 - sum(chance for _, chance in choices)
    if remainder > 1e-10:
        outcomes.append((fixed, remainder))
    return outcomes


def expected(outcomes, rate):
    if len(outcomes) == 1 and outcomes[0][1] == 1:
        return boosted(outcomes[0][0], rate)
    return sum(boosted(n, rate) * chance for n, chance in outcomes)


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


def collect(buildings: list[dict], projection: dict, data: dict, monuments: dict, *, catalog=None) -> Collections:
    """Group ordinary rewards once by collection and reward age for both views."""
    player = projection["era"]
    catalog = catalog or {}
    periods, cycles_unknown = {}, []
    producers = set()
    percent = {k: 0 for k in RESOURCES.values() if k}
    sources = {k: [] for k in percent}
    unknown, great = [], {k: 0 for k in RESOURCES}
    # A linked piece contributes to its main's collection. Earlier-age goods
    # share a display line but awards of different ages round separately.
    collections = {k: {} for k in RESOURCES}
    exempt = set()
    details: dict[str, dict] = {}
    rolls: dict[str, int] = {}   # buildings per collection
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
            if not record or record.get("other_partial", record["partial"]):
                unknown.append(entity)
            for e in record["effects"] if record else ():
                if e["value"] is None:
                    if e.get("gap", {}).get("direct") == "production" and entity not in unknown:
                        unknown.append(entity)
                    continue
                if e["multiplier"]:
                    continue
                if e["type"] in GREAT_BOOSTS:
                    give(GREAT_BOOSTS[e["type"]], entity, e["value"])
                elif e["category"] == "productionBonus" and e["type"] in GREAT_OUTPUT:
                    great[GREAT_OUTPUT[e["type"]]] += e["value"]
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
        if entity == main:
            seconds = cycle_seconds(catalog, cid, era)
            if seconds is None:
                cycles_unknown.append(main)
            elif seconds != DAY:
                details[main]["cycle_seconds"] = seconds
                periods[main] = cycle_days(seconds)
        if exempt_from_boosts(cid):
            exempt.add(entity)
        definition = catalog.get(cid, {})
        if "rolls_v1" in definition:
            choices = random_rewards(definition, era, values, player, main != entity)
            for (key, age), options in choices.items():
                # Multiple independent slots in one collection need a joint distribution.
                group = (main, key, age)
                rolls[group] = options if group not in rolls else None
        for kind, n in rates(values, data, cid, era, main != entity):
            give(kind, entity, n)
        for key, age, n in outputs(values, era, player):
            producers.add(main)
            amounts = collections[key]
            amounts[main, age] = amounts.get((main, age), 0) + n
            # At the last age, current and next rewards share an age.
            parts = shares[key].setdefault((entity, main), {})
            parts[age] = parts.get(age, 0) + n

    # A linked piece is collected on its head's schedule, even if it appeared first.
    cycles_unknown = [entity for entity in cycles_unknown if entity in producers]
    return Collections(percent, sources, unknown, great, collections, exempt, details, rolls, shares,
                       periods, cycles_unknown)


def _goods_detail(key, by_age, player, great, rate):
    if great:
        age = _goods_age(player, -1 if key == "goods_lower" else 0)
        by_age.setdefault(age, [0, 0, 0])[2] = great
    for age, (base, after, gb) in by_age.items():
        era = ERAS[age] if age is not None and 0 <= age < len(ERAS) else None
        yield dict(key=key, era=era, base=base, great=gb, total=None if rate is None else after + gb)


def overview(buildings: list[dict], projection: dict, data: dict, monuments: dict, *, catalog=None) -> dict:
    """`projection` is foeopt.efficiency.project for the same buildings, so the
    era, the exact variant and the chain bonuses match the playstyle scores.
    `buildings` holds the same numbers per building: raw statistics (pairs of
    metric index and value), [resource, base, boosted] and the boosts it gives.
    Chain members share the rounded collection in proportion to their base amounts."""
    city = collect(buildings, projection, data, monuments, catalog=catalog)
    breakdown = {}
    catalog = catalog or {}
    for b in buildings:
        entity = str(b["entity_id"])
        item = city.details.get(entity)
        if not item or "stats" not in item:
            continue
        main = projection["buildings"][entity].get("group", entity)
        definition = catalog.get(b["cityentity_id"], {})
        era, values = item["era"], item["stats"]
        if groups := display_groups(definition, era, values, main != entity):
            item["combat_groups"] = groups
        rewards = split_rewards(definition, era, main != entity)
        days = city.periods.get(main, 1)
        for i, n in zip(values[::2], values[1::2]):
            metric = METRICS[i]
            key = goods_bucket(era, _GOODS[metric], projection["era"]) if metric in _GOODS else metric
            if key not in RESOURCES:
                continue
            parts = rewards.get(i, {})
            # Statistics and catalogue refresh independently. Match the exact
            # metric before grouping reward ages, and never infer from fractions.
            if not parts or not math.isclose(sum(parts.values()), n, rel_tol=0, abs_tol=1e-8):
                parts = {"unknown": n}
            row = breakdown.setdefault(key, {})
            for kind, amount in parts.items():
                row[kind] = row.get(kind, 0) + amount / days
    goods = []
    resources = []
    for key, kind in RESOURCES.items():
        amounts = city.amounts[key]
        if not amounts and not city.great[key]:
            continue
        rate = 0 if kind is None else city.percent[kind]
        if "boosts" not in data and kind in SNAPSHOT_KINDS:
            rate = None   # statistics older than boost support
        base = after = eligible_base = 0
        by_age = {}
        # Reuse each rounded collection for the totals and the building detail.
        # Only chains need to split a collection between several contributors.
        rounded = {}
        for (main, age), n in amounts.items():
            days = city.periods.get(main, 1)
            daily = n / days
            value = daily
            if kind and main not in city.exempt:
                eligible_base += daily
                if rate:
                    options = city.rolls.get((main, key, age))
                    value = (expected(payouts(n, options), rate) if options else boosted(n, rate)) / days
            rounded[main, age] = value
            base += daily
            after += value
            if kind == "goods":
                row = by_age.setdefault(age, [0, 0, 0])
                row[0] += daily
                row[1] += value
        if kind == "goods":
            goods.extend(_goods_detail(key, by_age, projection["era"], city.great[key], rate))
        for (entity, main), parts in city.shares[key].items():
            daily = sum(parts.values()) / city.periods.get(main, 1)
            value = None if rate is None else city.share(key, main, parts, rounded)
            entry = [key, daily, value]
            detail = city.details[entity]
            detail.setdefault("production", []).append(entry)
            # A small boost can round away. Record which rates applied, sharing
            # the citywide source lists across copies and goods of different ages.
            if main in city.exempt:
                detail["boost_exempt"] = True
            elif rate and kind:
                received = detail.setdefault("receives", [])
                if kind not in received:
                    received.append(kind)
        resources.append(dict(key=key, base=base, eligible_base=eligible_base,
                              boost=kind, percent=rate, great=city.great[key],
                              bonus=None if rate is None else after - base,
                              total=None if rate is None else after + city.great[key]))
    goods.sort(key=lambda r: ORDER.get(r["era"], -1), reverse=True)
    return dict(era=projection["era"], resources=resources, unknown=city.unknown, buildings=city.details,
                base_breakdown=breakdown,
                goods_by_era=goods, cycles_unknown=city.cycles_unknown,
                sources={k: v for k, v in city.sources.items() if v})
