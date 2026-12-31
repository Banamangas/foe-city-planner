"""Preserve original combat icon groups for individual building displays only."""
from foeopt.army import EFFECTS, MODES
from foeopt.playstyles import METRICS

_TYPES = {
    "att_def_boost_attacker": "military_boost",
    "att_def_boost_defender": "fierce_resistance",
    "att_def_boost_attacker_defender": "advanced_tactics",
    "att_boost_attacker": "attack_boost",
    "def_boost_attacker": "attacker_defense_boost",
    "att_boost_defender": "defender_attack_boost",
    "def_boost_defender": "defense_boost",
}
_INDICES = {
    (effect, mode): [METRICS.index(name.replace(" ", " " + tag)) for name in channels]
    for effect, channels in EFFECTS.items() for mode, tag in MODES.items()
}


def _valid(row):
    return (isinstance(row, list) and len(row) == 3
            and isinstance(row[0], str) and isinstance(row[1], str)
            and (row[0], row[1]) in _INDICES
            and type(row[2]) in (int, float) and 0 < row[2] <= 2**53)


def valid_groups(rows):
    return isinstance(rows, list) and bool(rows) and all(map(_valid, rows))


def _extract(boosts):
    if not isinstance(boosts, list):
        return []
    rows = []
    for boost in boosts:
        if not isinstance(boost, dict) or not isinstance(boost.get("type"), str):
            continue
        row = [_TYPES.get(boost["type"]), boost.get("targetedFeature"), boost.get("value")]
        if _valid(row):
            rows.append(row)
    return rows


def combat_scopes(components):
    scopes = {}
    for era, comp in components.items():
        if not isinstance(comp, dict) or not isinstance(era, str) or not era:
            continue
        boosts = comp.get("boosts")
        if isinstance(boosts, dict) and (rows := _extract(boosts.get("boosts"))):
            scopes[era] = rows
        chain = comp.get("chain")
        cfg = chain.get("config") if isinstance(chain, dict) else None
        if not isinstance(cfg, dict) or cfg.get("__class__") != "ChainLinkConfig":
            continue
        bonuses = cfg.get("bonuses")
        if (isinstance(bonuses, list) and len(bonuses) == 1 and isinstance(bonuses[0], dict)
                and bonuses[0].get("level") == 1 and (rows := _extract(bonuses[0].get("boosts")))):
            scopes["link:" + era] = rows
    # A single bonus can overlap a combined one, even across scopes.
    # Preserve both original values, but skip buildings with only singles.
    if any(len(EFFECTS[k]) > 1 for rows in scopes.values() for k, _, _ in rows):
        return scopes
    return {}


def display_groups(definition, era, values, linked):
    """The catalog and efficiency snapshot can refresh independently. Only
    replace metrics if their original contributions reconcile exactly."""
    scopes = definition.get("combat_v1")
    if not isinstance(scopes, dict) or not isinstance(era, str):
        return None
    groups, sums = [], {}
    for prefix in ("", "link:") if linked else ("",):
        for age in ("AllAge", era) if era != "AllAge" else ("AllAge",):
            key = prefix + age
            if key not in scopes:
                continue
            if not valid_groups(scopes[key]):
                return None
            for effect, mode, n in scopes[key]:
                indices = _INDICES[effect, mode]
                groups.append([effect, mode, n, indices])
                for i in indices:
                    sums[i] = sums.get(i, 0) + n
    if any(len(indices) > 1 for _, _, _, indices in groups):
        flat = dict(zip(values[::2], values[1::2]))
        if all(flat.get(i) == n for i, n in sums.items()):
            return groups
    return None
