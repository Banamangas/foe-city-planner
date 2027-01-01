"""Build the slim building catalog from the raw game export.

`trim` slims one raw CityEntity to the fields foeopt.catalog.Catalog reads;
`build` merges a fresh export over the current catalog, `sanity` guards the
result against regressions and `manifest` describes it for the app's updater.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import logging

from foeopt.catalog import AUTO_UPGRADE, Catalog, valid_population, valid_rooms
from foeopt.combat_groups import combat_scopes, valid_groups
from foeopt.great_buildings import is_great_building
from foeopt.reward_breakdown import reward_scopes, valid_rewards, valid_roll

log = logging.getLogger(__name__)
POPULATION_VERSION = 1
ABILITY_KEYS = ("setId", "chainId", "linkPositions")


def _auto_upgrade(comp) -> int:
    flags = comp.get("flags") if isinstance(comp, dict) else None
    return ((flags or {}).get("flags") or 0) & AUTO_UPGRADE


def _object(value) -> dict:
    """The game sometimes serializes an empty object as null or []."""
    if isinstance(value, dict):
        return value
    if value is None or value == []:
        return {}
    raise ValueError("invalid resource object")


def _number(value) -> int:
    if not valid_population(value):
        raise ValueError("invalid population value")
    return value


def _static_resources(comp: dict) -> dict:
    resources = _object(comp.get("staticResources"))
    for _ in range(2):
        resources = _object(resources.get("resources"))
    return resources


def _modern_population(raw: dict) -> dict[str, int]:
    components = raw["components"]
    common = _static_resources(_object(components.get("AllAge")))
    if "population" in common:
        _number(common["population"])
    fields = ("production", "boosts", "happiness", "lookup", "chain")
    values = {}
    for era, block in components.items():
        if era == "AllAge" and len(components) > 1:
            continue
        comp = _object(block)
        if not comp:
            continue
        resources = _static_resources(comp)
        if "population" in resources or "population" in common:
            values[era] = _number(resources.get("population", common.get("population")))
        elif (raw.get("__class__") == "GenericCityEntity"
              and (resources or any(isinstance(comp.get(k), dict) and comp[k] for k in fields))):
            # Infer neutrality only from recognized effect blocks, never geometry.
            values[era] = 0
    return values


def _legacy_population(raw: dict) -> dict[str, int]:
    levels = raw.get("entity_levels")
    if levels:
        if not isinstance(levels, list):
            raise ValueError("invalid population levels")
        values = {}
        for item in levels:
            level = _object(item)
            if ("provided_population" not in level and "required_population" not in level
                    and level.get("__class__") not in ("ResidentialEntityLevel", "EntityLevel",
                                                        "ProductionEntityLevel", "MilitaryEntityLevel",
                                                        "ClanPowerProductionEntityLevel")):
                continue
            era = level.get("era")
            if not isinstance(era, str) or not era or era in values:
                raise ValueError("ambiguous population level")
            supplied = _number(level.get("provided_population", 0))
            required = _number(level.get("required_population", 0))
            values[era] = _number(supplied - required)
        return values
    # Resale returns the same cost and must never be subtracted twice.
    provided = _object(_object(raw.get("staticResources")).get("resources"))
    requirements = _object(raw.get("requirements"))
    cost = _object(_object(requirements.get("cost")).get("resources"))
    if "population" in provided or "population" in cost:
        net = _number(provided.get("population", 0)) - _number(cost.get("population", 0))
        return {"AllAge": _number(net)}
    if (raw.get("__class__") == "CityEntityDecoration"
            and any(type(v) is int and v > 0 for v in cost.values())):
        for ability in raw.get("abilities", []):
            places = _object(ability).get("allowedPlacements") or []
            if not isinstance(places, list):
                raise ValueError("invalid building placements")
            if any(_object(place).get("gridId") == "main" for place in places):
                return {"AllAge": 0}
    return {}


def _population(raw: dict) -> dict[str, int]:
    try:
        return _modern_population(raw) if raw.get("components") else _legacy_population(raw)
    except ValueError as exc:
        # Keep sizes and names. The coverage guard still catches widespread loss.
        log.warning("Omitting population for %s: %s", raw["id"], exc)
        return {}


def _duration(production):
    if not isinstance(production, dict):
        return None
    options = production.get("options")
    if not isinstance(options, list) or not options:
        return None
    seconds = [o.get("time") if isinstance(o, dict) else None for o in options]
    if any(type(n) is not int or not 0 < n <= 2**31 - 1 for n in seconds):
        return None
    if len(set(seconds)) != len(seconds):
        return None
    selected = seconds[0] if len(seconds) == 1 else 86400
    if selected in seconds and options[seconds.index(selected)].get("products"):
        return selected
    return None


def _cycles(components):
    # The bulk projection combines common and era-specific rewards. A single
    # period is safe only when both components agree on the collection time.
    cycles = {era: _duration(comp["production"]) for era, comp in components.items()
              if isinstance(comp, dict) and "production" in comp}
    if "AllAge" in cycles:
        for era, seconds in cycles.items():
            if seconds != cycles["AllAge"]:
                cycles[era] = None
    return cycles


def _ally_rooms(components):
    def label(value):
        return value.strip() if isinstance(value, str) and value.strip() else None

    result = {}
    for era, comp in components.items():
        ally = comp.get("ally") if isinstance(comp, dict) else None
        slots = ally.get("rooms") if isinstance(ally, dict) else None
        if not isinstance(slots, list) or not slots or not all(isinstance(r, dict) for r in slots):
            continue
        rooms = []
        for slot in slots:
            # The game omits rarity for an unrestricted room. An unreadable
            # restriction cannot be treated as permission to use any rarity.
            restriction = slot.get("rarity")
            rarity = label(restriction.get("value")) if isinstance(restriction, dict) else None
            rooms.append({"role": label(slot.get("allyType")),
                          "rarity": rarity if "rarity" in slot else "any"})
        result[era] = rooms
    return result


def trim(defn: dict) -> dict:
    out = {k: defn[k] for k in ("id", "name", "type", "width", "length") if k in defn}
    lvl = (defn.get("requirements") or {}).get("street_connection_level")
    if lvl:
        out["requirements"] = {"street_connection_level": lvl}
    comps = {}
    components = defn.get("components") or {}
    if groups := combat_scopes(components):
        out["combat_v1"] = groups
    if rooms := _ally_rooms(components):
        out["ally_rooms_v1"] = rooms
    if cycles := _cycles(components):
        out["cycles_v1"] = cycles
    rewards, rolls = reward_scopes(components, cycles)
    if rolls:
        out["rolls_v1"] = rolls
    if rewards:
        out["rewards_v1"] = rewards
    all_age = _auto_upgrade(components.get("AllAge"))
    for key, comp in components.items():
        if not isinstance(comp, dict):
            continue
        keep = {k: comp[k] for k in ("placement", "streetConnectionRequirement") if k in comp}
        if isinstance(comp.get("chain"), dict):
            keep["chain"] = {k: comp["chain"][k] for k in ("chainId", "linkPositions")
                             if k in comp["chain"]}
        if "placement" in keep:
            keep["placement"] = {"size": (keep["placement"] or {}).get("size")}
        # Only the automatic-upgrade bit, and per era only where it differs
        # from AllAge: Catalog.upgrades_automatically reads the same result.
        bit = _auto_upgrade(comp)
        if bit if key == "AllAge" else "flags" in comp and bit != all_age:
            keep["flags"] = {"flags": bit}
        if keep:
            comps[key] = keep
    if comps:
        out["components"] = comps
    abilities = [{k: a[k] for k in ABILITY_KEYS if k in a}
                 for a in defn.get("abilities", []) if isinstance(a, dict)]
    abilities = [a for a in abilities if a]
    if abilities:
        out["abilities"] = abilities
    return out


def _names(new_name: str | None, prev: dict | None, given: dict | None) -> dict:
    """Merge per language: fr from the names file, else the previous fr (or
    previous name); en from the names file, else the lookup name."""
    given = given or {}
    prev_names = (prev or {}).get("names") or {}
    fr = given.get("fr") or prev_names.get("fr") or (prev or {}).get("name")
    en = given.get("en") or new_name
    known = bool(given) or bool(prev_names.get("fr"))
    if not (known or (fr and en and fr != en)):
        return {}
    return {k: v for k, v in (("en", en), ("fr", fr)) if v}


def picture_key(asset_id: str) -> str | None:
    """ForgeHX path of a building's city picture: '_SS_' after the first
    segment of the asset id ('W_MultiAge_X' -> '/city/buildings/W_SS_MultiAge_X.png')."""
    if not asset_id or "_" not in asset_id:
        return None
    i = asset_id.index("_")
    return f"/city/buildings/{asset_id[:i]}_SS_{asset_id[i + 1:]}.png"


def picture_path(asset_id: str, forgehx: dict) -> str | None:
    """CDN path (below the assets root) of the picture, with its cache hash;
    None when the ForgeHX map has no such picture."""
    key = picture_key(asset_id)
    h = forgehx.get(key) if key else None
    return f"{key[:-4]}-{h}.png" if h else None


def _has_size(cid: str, entry: dict) -> bool:
    size = Catalog({cid: entry}).size(cid)
    return bool(size) and size[0] > 0 and size[1] > 0


def build(lookup: list[dict], previous: dict, names: dict | None = None,
          skipped: list[str] | None = None, forgehx: dict | None = None) -> dict:
    """New data wins; ids only in `previous` are kept; an empty new `type`
    keeps the previous one. A brand-new id without a positive size is left
    out (its id is appended to `skipped`); a previous id is never dropped.
    `forgehx` ({path: hash}, the API's /data/forgehx) adds each building's
    picture path as `image`; without it, or without a match, the previous
    picture is kept."""
    names = names or {}
    # Keep retired geometry for opening old cities. Do not certify an effect
    # that the current lookup no longer reports.
    catalog = dict(previous)
    derived = {"population_v1", "cycles_v1", "ally_rooms_v1", "combat_v1", "rewards_v1", "rolls_v1"}
    for cid, entry in previous.items():
        if not derived.isdisjoint(entry):
            catalog[cid] = {k: v for k, v in entry.items() if k not in derived}
    # The two original 1×1 Sentinel Outpost levels now exist only as asset
    # IDs in the lookup. Both were confirmed neutral in game. Never infer
    # other effects from shared artwork. Fresh records below take priority.
    for cid in ("T_AllAge_SportBonus20a", "T_AllAge_SportBonus20b"):
        old = catalog.get(cid)
        if old and old.get("type") == "tower" and Catalog(catalog).size(cid) == (1, 1):
            catalog[cid] = {**old, "population_v1": {"AllAge": 0}}
    for raw in lookup:
        cid = raw.get("id")
        if not cid:
            continue
        entry = trim(raw)
        prev = previous.get(cid)
        if prev is None and not _has_size(cid, entry):
            if skipped is not None:
                skipped.append(cid)
            continue
        if prev and not entry.get("type") and prev.get("type"):
            entry["type"] = prev["type"]
        image = picture_path(raw.get("asset_id") or cid, forgehx) if forgehx else None
        image = image or (prev or {}).get("image")
        if image:
            entry["image"] = image
        nm = _names(entry.get("name"), prev, names.get(cid))
        if nm:
            entry["names"] = nm
            entry["name"] = nm.get("fr") or nm.get("en") or entry.get("name", cid)
        population = {} if is_great_building(cid, entry.get("type")) else _population(raw)
        if population:
            entry["population_v1"] = population
        catalog[cid] = entry
    return catalog


def auto_upgrade_count(catalog: dict) -> int:
    return sum(any(map(_auto_upgrade, (d.get("components") or {}).values()))
               for d in catalog.values())


def cycle_count(catalog: dict) -> int:
    return sum(sum(n is not None for n in d["cycles_v1"].values()) for d in catalog.values()
               if isinstance(d.get("cycles_v1"), dict))


def roll_count(catalog: dict) -> int:
    return sum(len(rows) for d in catalog.values() if isinstance(d.get("rolls_v1"), dict)
               for rows in d["rolls_v1"].values() if valid_roll(rows))


def reward_count(catalog: dict) -> int:
    return sum(len(rows) // 3 for d in catalog.values() if isinstance(d.get("rewards_v1"), dict)
               for rows in d["rewards_v1"].values() if valid_rewards(rows))


def combat_count(catalog: dict) -> int:
    return sum(len(rows) for d in catalog.values() if isinstance(d.get("combat_v1"), dict)
               for rows in d["combat_v1"].values() if valid_groups(rows))


def room_count(catalog: dict) -> int:
    return sum(len(rooms) for d in catalog.values() if isinstance(d.get("ally_rooms_v1"), dict)
               for rooms in d["ally_rooms_v1"].values() if valid_rooms(rooms))


def population_count(catalog: dict) -> int:
    return sum(len(d["population_v1"]) for d in catalog.values()
               if isinstance(d.get("population_v1"), dict))


def population_matches(catalog: dict, meta: dict, *, for_release=False) -> bool:
    """Only the updater can accept geometry without supported population data."""
    if "population_version" not in meta:
        return not for_release and not population_count(catalog) and "population_entries" not in meta
    version = meta["population_version"]
    if type(version) is not int or version < POPULATION_VERSION:
        return False
    if version > POPULATION_VERSION:
        return not for_release
    count = meta.get("population_entries")
    return (type(count) is int and count == population_count(catalog)
            and (not for_release or count > 0))


def sanity(new: dict, previous: dict) -> list[str]:
    problems = [f"id missing from new catalog: {cid}" for cid in sorted(previous)
                if cid not in new]
    if len(new) < len(previous):
        problems.append(f"fewer entries than previous ({len(new)} < {len(previous)})")
    if auto_upgrade_count(previous) and not auto_upgrade_count(new):
        problems.append("no building upgrades automatically any more")
    # A parser regression can turn every effect into a plausible-looking zero.
    def nonzero(catalog):
        return sum(bool(n) for d in catalog.values() if isinstance(d.get("population_v1"), dict)
                   for n in d["population_v1"].values())

    if (population_count(new) < population_count(previous) * .9
            or nonzero(new) < nonzero(previous) * .9):
        problems.append("unexpected loss of population data")
    if cycle_count(new) < cycle_count(previous) * .9:
        problems.append("unexpected loss of production cycles")
    if roll_count(new) < roll_count(previous) * .9:
        problems.append("unexpected loss of random production outcomes")
    if reward_count(new) < reward_count(previous) * .9:
        problems.append("unexpected loss of production rewards")
    if combat_count(new) < combat_count(previous) * .9:
        problems.append("unexpected loss of combat bonuses")
    if room_count(new) < room_count(previous) * .9:
        problems.append("unexpected loss of Ally rooms")
    cat = Catalog(new)
    for cid in sorted(new):
        rolls = new[cid].get("rolls_v1", {})
        if not isinstance(rolls, dict) or any(
                not isinstance(era, str) or not era or not valid_roll(rows)
                for era, rows in rolls.items()):
            problems.append(f"invalid random production outcomes: {cid}")
        rewards = new[cid].get("rewards_v1", {})
        if not isinstance(rewards, dict) or any(
                not isinstance(era, str) or not era or not valid_rewards(rows)
                for era, rows in rewards.items()):
            problems.append(f"invalid production rewards: {cid}")
        combat = new[cid].get("combat_v1", {})
        if not isinstance(combat, dict) or any(
                not isinstance(era, str) or not era or not valid_groups(rows)
                for era, rows in combat.items()):
            problems.append(f"invalid combat bonuses: {cid}")
        scopes = new[cid].get("ally_rooms_v1", {})
        if not isinstance(scopes, dict) or any(
                not isinstance(era, str) or not era or not valid_rooms(rooms)
                for era, rooms in scopes.items()):
            problems.append(f"invalid Ally rooms: {cid}")
        cycles = new[cid].get("cycles_v1", {})
        if not isinstance(cycles, dict) or any(
                n is not None and (type(n) is not int or not 0 < n <= 2**31 - 1)
                for n in cycles.values()):
            problems.append(f"invalid production cycles: {cid}")
        values = new[cid].get("population_v1", {})
        if not isinstance(values, dict) or any(
                not isinstance(era, str) or not era or not valid_population(n)
                for era, n in values.items()):
            problems.append(f"invalid population: {cid}")
        size = cat.size(cid)
        if not size or size[0] <= 0 or size[1] <= 0:
            problems.append(f"no positive size: {cid}")
    return problems


def canonical_bytes(catalog: dict) -> bytes:
    return json.dumps(catalog, sort_keys=True, separators=(",", ":")).encode()


def manifest(catalog: dict, source_version: str | None) -> dict:
    built = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    return {
        "schema": 1,
        "built_at": built.isoformat().replace("+00:00", "Z"),
        "source_version": source_version,
        "count": len(catalog),
        # The daily job rebuilds a published list that lacks this field.
        "auto_upgrade": auto_upgrade_count(catalog),
        "cycles_v1": cycle_count(catalog),
        "rolls_v1": roll_count(catalog),
        "rewards_v1": reward_count(catalog),
        "combat_v1": combat_count(catalog),
        "ally_rooms_v1": room_count(catalog),
        "population_version": POPULATION_VERSION,
        "population_entries": population_count(catalog),
        "sha256": hashlib.sha256(canonical_bytes(catalog)).hexdigest(),
    }
