"""The planned layout inside a v3 file, as a city the optimizer can load.

A v3 file holds two layouts (see foeopt.export_v3): `cityData`, the city as it
is in game, and `mapBuildings`, the Forge Hammer plan. They mirror each other
until the player plans something, or saves a file with this app. When they
differ the player picks which one to start from (webapp `/api/load`).

`use_plan` returns the file with `cityData` replaced by the plan, so every
reader (loader, edits, statistics, export) works on it unchanged. The in-game
city waits in `actualCityData`; the export puts it back.
"""
from __future__ import annotations

from collections import Counter, defaultdict

from foeopt.catalog import Catalog
from foeopt.loader import _OFF_GRID_TYPES, city_catalog_defs, load_layout_from_dict
from foeopt.region import build_region

ACTUAL_CITY = "actualCityData"


class PlanError(ValueError):
    """The planned layout cannot be used as a starting point."""


def is_plan(data: dict) -> bool:
    """True for the result of `use_plan`."""
    return ACTUAL_CITY in data


def _spot(e: dict) -> tuple[int, int]:
    return e.get("x", 0), e.get("y", 0)


def _on_grid(city: dict) -> list[tuple[str, dict]]:
    return [(k, e) for k, e in city.items() if e.get("type") not in _OFF_GRID_TYPES]


def _well_formed(plan) -> bool:
    return all(isinstance(b, dict) and isinstance(b.get("metaId"), str)
               and all(type(v) is int for v in _spot(b)) for b in plan)


def differs(data: dict) -> bool:
    """Whether the file's plan is a different layout from its in-game city.
    False for files without a plan and for a plan already chosen."""
    plan = data.get("mapBuildings")
    if is_plan(data) or not isinstance(plan, list) or not plan:
        return False
    if not _well_formed(plan):
        return True
    return (Counter((b["metaId"], *_spot(b)) for b in plan)
            != Counter((e.get("cityentity_id"), *_spot(e))
                       for _, e in _on_grid(data["cityData"])))


def use_plan(data: dict) -> dict:
    """`data` with the plan as its `cityData`; the input is not changed.

    A planned building is matched to one the player owns (same type; same spot
    first, then same era), so it keeps its id, level and Great Building
    bonuses. Whatever is left over was added in the plan and gets a new id."""
    plan, city = data.get("mapBuildings"), data["cityData"]
    if not isinstance(plan, list) or not _well_formed(plan):
        raise PlanError("the planned layout in this file cannot be read")
    catalog = Catalog(city_catalog_defs(data))
    owned = dict(_on_grid(city))
    match: dict[int, str] = {}
    for key in (lambda cid, e: (cid, e.get("era"), *_spot(e)),
                lambda cid, e: (cid, *_spot(e)),
                lambda cid, e: (cid, e.get("era")),
                lambda cid, e: cid):
        free = defaultdict(list)
        used = set(match.values())
        for k, e in owned.items():
            if k not in used:
                free[key(e.get("cityentity_id"), e)].append(k)
        for i, b in enumerate(plan):
            if i not in match and (same := free[key(b["metaId"], b)]):
                match[i] = same.pop(0)

    next_id = 1 + max([0, *(e["id"] for e in city.values() if type(e.get("id")) is int),
                       *(int(k) for k in city if k.isdigit())])
    planned = {k: e for k, e in city.items() if k not in owned}
    for i, b in enumerate(plan):
        if i in match:
            key = match[i]
            e = {k: v for k, v in owned[key].items() if k not in ("x", "y")}
        else:
            key = str(next_id)
            e = {"id": next_id, "cityentity_id": b["metaId"],
                 "type": catalog.entity_type(b["metaId"]) or "generic_building"}
            next_id += 1
        x, y = _spot(b)
        if x:
            e["x"] = x
        if y:
            e["y"] = y
        e["era"] = b.get("era") or e.get("era") or data.get("currentEra")
        e["custom"] = bool(b.get("custom"))
        planned[key] = e
    return {**data, "cityData": planned, ACTUAL_CITY: city}


def check_plan(data: dict) -> None:
    """Raise PlanError when the plan `use_plan` put in `data` is unfinished:
    Forge Hammer also saves plans without a Town Hall, or with buildings that
    overlap or sit outside the player's land. Raises UnknownBuildings, like any
    load, when a size is missing."""
    layout = load_layout_from_dict(data)
    if sum(b.is_townhall for b in layout.buildings) != 1:
        raise PlanError("the planned layout needs exactly one Town Hall")
    # The loader skips what stands outside the land, so look at the file itself.
    region = build_region(data["mapData"]).cells
    if any(_spot(e) not in region for _, e in _on_grid(data["cityData"])):
        raise PlanError("the planned layout has buildings outside the city's land")
    taken = set(layout.roads)
    if not taken <= region:
        raise PlanError("the planned layout has roads outside the city's land")
    for b in layout.buildings:
        cells = set(b.footprint.cells())
        if not cells <= region or cells & taken:
            raise PlanError("the planned layout has buildings that overlap or "
                            "stand outside the city's land")
        taken |= cells
