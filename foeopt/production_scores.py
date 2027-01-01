"""Credit one building or connected group at a time in the original city."""
from collections import Counter, defaultdict
from functools import lru_cache

from foeopt.playstyles import METRICS
from foeopt.production import (RESOURCES, SNAPSHOT_KINDS, boosted, collect, cycle_days,
                               cycle_seconds, exempt_from_boosts, expected, outputs, payouts,
                               random_rewards, rates)

_GOODS = {"goods_current": "goods", "goods_next": "next_age_goods", "goods_lower": "prev_age_goods"}
_INDEX = {key: METRICS.index(_GOODS.get(key, key)) for key in RESOURCES
          if key not in ("forgepoint_package", "goods_unverified")}
_REPLACED = set(_INDEX.values())


def _pairs(values):
    return [x for i, n in sorted(values.items()) if n for x in (i, n)]


_PER_COLLECTION = {i for i, key in enumerate(METRICS)
                   if key.endswith("_units") or key in ("rogues", "finish_special_production",
                                                       "forgepoint_package", *_GOODS.values())}


def _credit(stats, own, indirect, days, preserve_goods=False):
    # Keep the downloaded rows immutable. Only the analysis response changes.
    values = stats[4]
    result = {i: n for i, n in zip(values[::2], values[1::2]) if i not in _REPLACED
              or (preserve_goods and METRICS[i] in _GOODS.values())}
    if days > 1:
        for i in result.keys() & _PER_COLLECTION:
            result[i] /= days
    result.update(own)
    for i, n in indirect.items():
        result[i] = result.get(i, 0) + n
    return [*stats[:4], _pairs(result)]


def score_production(buildings, projection, data, monuments, *, catalog=None):
    """Replace base rewards in a fresh analysis projection with effective credits.

    One catalogue vote models adding one standalone copy. A placed building
    models removing it. Neither scenario changes the loaded city or its scale.
    """
    catalog = catalog or {}
    city = collect(buildings, projection, data, monuments, catalog=catalog)
    rows, player = projection["buildings"], projection["era"]
    # A missing boost column cannot be interpreted as a known zero.
    missing = "boosts" not in data
    unverified = {entity for entity, _ in city.shares["goods_unverified"]}
    partial = bool(city.unknown or unverified or city.cycles_unknown)
    percent = city.percent.copy()
    if missing:
        for kind in SNAPSHOT_KINDS:
            percent[kind] = 0
    groups = defaultdict(list)
    for kind, sources in city.sources.items():
        for entity, amount in sources:
            row = rows.get(entity, {})
            if "stats" in row:
                groups[row.get("group", entity), kind].append((entity, amount))

    eligible, by_main = {}, defaultdict(list)
    own, indirect = defaultdict(Counter), defaultdict(Counter)
    peaks = Counter()
    for key, index in _INDEX.items():
        kind = RESOURCES[key]
        rate = percent[kind]
        eligible[key] = Counter()
        rounded = {}
        for (main, age), base in city.amounts[key].items():
            days = city.periods.get(main, 1)
            value = base
            if main not in city.exempt:
                outcomes = payouts(base, city.rolls.get((main, key, age)))
                for n, chance in outcomes:
                    eligible[key][n] += chance / days
                # Keep individual outcomes only for producers that boost their
                # own resource. Every other payout needs just the histogram.
                if (main, kind) in groups:
                    by_main[main, key].extend(outcomes)
                if rate:
                    value = expected(outcomes, rate)
            rounded[main, age] = value / days
        for (entity, main), parts in city.shares[key].items():
            own[entity][index] += city.share(key, main, parts, rounded)

    @lru_cache(maxsize=None)
    def change(key, delta):
        # Many catalogue copies give the same rate. Round per collection,
        # but evaluate each distinct amount and rate only once in this city.
        rate = percent[RESOURCES[key]]
        return sum(count * (boosted(n, rate + delta) - boosted(n, rate))
                   for n, count in eligible[key].items())

    for (main, kind), sources in groups.items():
        removed = sum(n for _, n in sources)
        if not removed:
            continue
        rate = percent[kind]
        for key, index in _INDEX.items():
            if RESOURCES[key] != kind:
                continue
            # The entire group's boosted collection is already in its own credit.
            own_change = sum(chance * (boosted(n, rate) - boosted(n, rate - removed))
                             for n, chance in by_main.get((main, key), ()))
            extra = -change(key, -removed) - own_change / city.periods.get(main, 1)
            if extra:
                peaks[index] = max(peaks[index], abs(extra))
                for entity, n in sources:
                    indirect[entity][index] += extra * n / removed

    for entity, row in rows.items():
        if "stats" not in row:
            continue
        days = city.periods.get(row.get("group", entity), 1)
        row["stats"] = _credit(row["stats"], own[entity], indirect[entity], days, entity in unverified)
        if indirect[entity]:
            row["indirect"] = _pairs(indirect[entity])

    reference = [_catalog_credit(row, player, data, percent, change, peaks, catalog)
                 for row in projection["reference"]]
    return {**projection, "reference": reference, "partialProduction": partial,
            "missingBoosts": missing, "boostPeaks": {METRICS[i]: n for i, n in peaks.items() if n}}


def _catalog_credit(row, player, data, percent, change, peaks, catalog):
    """What one more copy would produce and add to existing collections."""
    cid, era, *stats = row
    added = dict(rates(stats[4], data, cid, era))
    amounts = {}
    for key, age, n in outputs(stats[4], era, player):
        if key in _INDEX:
            amounts[key, age] = amounts.get((key, age), 0) + n
    days = cycle_days(cycle_seconds(catalog, cid, era))
    if not amounts and not added and days == 1:
        return stats
    direct, extra = {}, {}
    exempt = exempt_from_boosts(cid)
    definition = catalog.get(cid, {})
    rolls = random_rewards(definition, era, stats[4], player)
    for (key, age), n in amounts.items():
        kind = RESOURCES[key]
        rate = percent[kind] + added.get(kind, 0)
        index = _INDEX[key]
        if rate and not exempt:
            options = rolls.get((key, age))
            n = expected(payouts(n, options), rate) if options else boosted(n, rate)
        direct[index] = direct.get(index, 0) + n / days
    if added:
        for key, index in _INDEX.items():
            delta = added.get(RESOURCES[key])
            if delta:
                extra[index] = change(key, delta)
                peaks[index] = max(peaks[index], abs(extra[index]))
    return _credit(stats, direct, extra, days)
