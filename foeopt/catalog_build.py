"""Build the slim building catalog from the raw game export.

`trim` slims one raw CityEntity to the fields foeopt.catalog.Catalog reads;
`build` merges a fresh export over the current catalog, `sanity` guards the
result against regressions and `manifest` describes it for the app's updater.
"""
from __future__ import annotations

import datetime
import hashlib
import json

from foeopt.catalog import AUTO_UPGRADE, Catalog
from foeopt.great_buildings import is_great_building

ABILITY_KEYS = ("setId", "chainId", "linkPositions")


def _auto_upgrade(comp) -> int:
    flags = comp.get("flags") if isinstance(comp, dict) else None
    return ((flags or {}).get("flags") or 0) & AUTO_UPGRADE


def _population(raw: dict) -> dict[str, int]:
    """Only infer neutrality inside a recognized game record for that era."""
    def number(n):
        if type(n) is not int or abs(n) > 2**31 - 1:
            raise ValueError(f"Invalid population for {raw.get('id')}")
        return n

    def static(comp):
        resources = comp.get("staticResources", {}).get("resources", {}).get("resources", {})
        return number(resources["population"]) if "population" in resources else None

    def direct(comp, fallback):
        n = static(comp)
        if n is not None:
            return n
        if fallback is not None:
            return fallback
        # The game omits population on neutral buildings. Only infer this
        # inside a real effect block, never from geometry or an absent era.
        fields = ("production", "boosts", "happiness", "staticResources", "lookup", "chain")
        if (raw.get("__class__") == "GenericCityEntity"
                and any(isinstance(comp.get(k), dict) and comp[k] for k in fields)):
            return 0
        return None

    components = raw.get("components")
    if components:
        common = static(components.get("AllAge", {}))
        values = {}
        for era, comp in components.items():
            if era == "AllAge" and len(components) > 1:
                continue
            n = direct(comp, common)
            if n is not None:
                values[era] = n
        return values

    # Legacy buildings use either per-era levels or fixed provision and cost.
    # Resale returns the same cost and must never be subtracted twice.
    if raw.get("entity_levels"):
        values = {}
        for level in raw["entity_levels"]:
            if ("provided_population" not in level and "required_population" not in level
                    and level.get("__class__") not in ("ResidentialEntityLevel", "EntityLevel",
                                                        "ProductionEntityLevel", "MilitaryEntityLevel",
                                                        "ClanPowerProductionEntityLevel")):
                continue
            era = level.get("era")
            if not isinstance(era, str) or not era or era in values:
                raise ValueError(f"Ambiguous population for {raw.get('id')}")
            values[era] = (number(level.get("provided_population", 0))
                           - number(level.get("required_population", 0)))
        return values
    provided = (raw.get("staticResources") or {}).get("resources") or {}
    cost = ((raw.get("requirements") or {}).get("cost") or {}).get("resources") or {}
    if "population" in provided or "population" in cost:
        return {"AllAge": number(provided.get("population", 0)) - number(cost.get("population", 0))}
    return {}


def trim(defn: dict) -> dict:
    out = {k: defn[k] for k in ("id", "name", "type", "width", "length") if k in defn}
    lvl = (defn.get("requirements") or {}).get("street_connection_level")
    if lvl:
        out["requirements"] = {"street_connection_level": lvl}
    comps = {}
    components = defn.get("components") or {}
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
    for cid, entry in previous.items():
        if "population_v1" in entry:
            catalog[cid] = {k: v for k, v in entry.items() if k != "population_v1"}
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


def population_count(catalog: dict) -> int:
    return sum(len(d["population_v1"]) for d in catalog.values()
               if isinstance(d.get("population_v1"), dict))


def population_matches(catalog: dict, meta: dict) -> bool:
    """Pre-population releases are still readable if they have no effects."""
    entries = population_count(catalog)
    if "population_version" not in meta:
        return not entries and "population_entries" not in meta
    version, count = meta["population_version"], meta.get("population_entries")
    return type(version) is int and version == 1 and type(count) is int and count == entries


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
    cat = Catalog(new)
    for cid in sorted(new):
        values = new[cid].get("population_v1", {})
        if not isinstance(values, dict) or any(
                not isinstance(era, str) or not era or type(n) is not int or abs(n) > 2**31 - 1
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
        "population_version": 1,
        "population_entries": population_count(catalog),
        "sha256": hashlib.sha256(canonical_bytes(catalog)).hexdigest(),
    }
