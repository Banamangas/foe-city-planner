"""Full game-legality check of a finished layout against the city it came from.

`validate.is_valid` checks only that every road-needing building touches a road
connected to the Town Hall. That is a helper. This module is the authoritative
gate. It reports structured violations, plus checks it could not perform
because metadata was missing (`unknown`).

Game rules (user-confirmed 2026-11-11):
- Buildings keep their inventory and orientation (no rotation). They do not
  overlap, they stay in the unlocked region, and they never sit on a road.
- Two-lane roads are 2x2 tiles. A two-lane (road_level 2) building needs a
  path made ENTIRELY of two-lane cells from the Town Hall to its border.
- Chain members must sit at the catalog linkPositions of the member they link
  to. Every link active in the input must still be active in the output.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from foeopt.model import Building, Layout
from foeopt.validate import connected_road_cells

LEGALITY_VERSION = 2
_ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))
MILITARY_POLICIES = ("connect", "unconnected")


@dataclass
class LegalityReport:
    violations: list[dict] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    version: int = LEGALITY_VERSION

    @property
    def ok(self) -> bool:
        """True only when nothing is violated AND nothing is unknown."""
        return not self.violations and not self.unknown

    @property
    def status(self) -> str:
        if self.violations:
            return "invalid"
        return "unknown" if self.unknown else "valid"

    def as_dict(self) -> dict:
        return {"status": self.status, "version": self.version,
                "violations": self.violations, "unknown": self.unknown}


def two_lane_tiles(roads: dict[tuple[int, int], int]) -> list[tuple[int, int]] | None:
    """Split the level-2 cells into disjoint 2x2 tiles (top-left anchors).
    Returns None if they cannot be split. Greedy in row-major order is exact:
    the first uncovered cell must be the top-left of its tile."""
    left = {c for c, lvl in roads.items() if lvl >= 2}
    tiles = []
    for (x, y) in sorted(left, key=lambda c: (c[1], c[0])):
        if (x, y) not in left:
            continue
        sq = {(x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1)}
        if not sq <= left:
            return None
        left -= sq
        tiles.append((x, y))
    return tiles


def two_lane_connected(layout: Layout) -> set[tuple[int, int]]:
    """Level-2 cells reachable from the Town Hall border via level-2 cells only."""
    if layout.townhall is None:
        return set()
    lane = {c for c, lvl in layout.roads.items() if lvl >= 2}
    src = [c for c in layout.townhall.footprint.border_cells() if c in lane]
    seen, q = set(src), deque(src)
    while q:
        cx, cy = q.popleft()
        for dx, dy in _ORTHO:
            n = (cx + dx, cy + dy)
            if n in lane and n not in seen:
                seen.add(n)
                q.append(n)
    return seen


def needed_two_lane_roads(layout: Layout) -> dict[tuple[int, int], int]:
    """The layout's double roads that a two-lane building still needs.

    Rerouting keeps these fixed so it never invents or breaks a 2x2 tile. A
    tile no two-lane building depends on (none left in the city, or a spare
    branch) is released: the router may then reuse its cells as single roads
    or drop them. Whole tiles are released one at a time, last first, while
    every two-lane building stays on a double road joined to the Town Hall.
    When the input already breaks that rule, every double road is kept, so
    the caller's own checks report the problem unchanged."""
    lane = {c: lvl for c, lvl in layout.roads.items() if lvl >= 2}
    if not lane:
        return {}
    needers = [b.footprint.border_cells() for b in two_lane_buildings(layout)]
    if not needers:
        return {}
    tiles = two_lane_tiles(lane)
    if tiles is None:
        return lane

    def served(cells: dict) -> bool:
        reach = two_lane_connected(Layout(layout.region, layout.buildings,
                                          layout.townhall, cells))
        return all(not border.isdisjoint(reach) for border in needers)

    if not served(lane):
        return lane
    changed = True
    while changed:
        changed = False
        for tx, ty in sorted(tiles, reverse=True):
            sq = {(tx, ty), (tx + 1, ty), (tx, ty + 1), (tx + 1, ty + 1)}
            if not sq <= lane.keys():
                continue
            trial = {c: lvl for c, lvl in lane.items() if c not in sq}
            if served(trial):
                lane = trial
                changed = True
    return lane


def chain_links(layout: Layout) -> set[tuple[int, int]]:
    """Active chain links (from_entity, to_entity): `to` occupies exactly one of
    `from`'s linkPositions rectangles and shares its chain_id."""
    by_chain: dict[str, list[Building]] = {}
    for b in layout.buildings:
        if b.chain_id:
            by_chain.setdefault(b.chain_id, []).append(b)
    links = set()
    for members in by_chain.values():
        for a in members:
            for (dx0, dy0, dx1, dy1) in a.link_positions:
                rx, ry = a.footprint.x + dx0, a.footprint.y + dy0
                rw, rl = dx1 - dx0 + 1, dy1 - dy0 + 1
                for b in members:
                    fb = b.footprint
                    if b is not a and (fb.x, fb.y, fb.width, fb.length) == (rx, ry, rw, rl):
                        links.add((a.entity_id, b.entity_id))
    return links


def two_lane_buildings(layout: Layout) -> list[Building]:
    return [b for b in layout.road_needing() if b.road_level >= 2]


def check(layout: Layout, reference: Layout, military: str = "connect",
          off_road: frozenset[int] = frozenset()) -> LegalityReport:
    """Every rule, against the loaded `reference` city. `military="unconnected"`
    exempts two-lane buildings from the road requirement. It is an explicit
    per-run choice and is reported, never applied silently. `off_road`: entity
    ids the player chose to keep off the road, exempt from `no_road` and
    `two_lane_path` the same way."""
    if military not in MILITARY_POLICIES:
        raise ValueError(f"military must be one of {MILITARY_POLICIES}")
    rep = LegalityReport()
    v = rep.violations

    # Candidate placements supply coordinates. Identity, street requirements
    # and chain metadata come from the reference, even if a packing stage
    # temporarily marked a building as road-free.
    original = {b.entity_id: b for b in reference.buildings}
    placed = {b.entity_id: b for b in layout.buildings}
    if (original.keys() != placed.keys() or len(placed) != len(layout.buildings)
            or len(original) != len(reference.buildings)):
        v.append({"rule": "inventory",
                  "missing": sorted(original.keys() - placed.keys()),
                  "extra": sorted(placed.keys() - original.keys()),
                  "duplicates": len(layout.buildings) - len(placed)})

    changed, rotated, halls = [], [], []
    occupied = set()
    area = 0
    for b in layout.buildings:
        fp = b.footprint
        occupied.update(fp.cells())
        area += fp.width * fp.length
        if b.is_townhall:
            halls.append(b)
        src = original.get(b.entity_id)
        if src is None or src is b:
            continue
        if (b.cityentity_id != src.cityentity_id or b.is_townhall != src.is_townhall
                or b.chain_id != src.chain_id or b.link_positions != src.link_positions):
            changed.append(b.entity_id)
        if fp.width != src.footprint.width or fp.length != src.footprint.length:
            rotated.append(b.entity_id)
    if changed:
        v.append({"rule": "identity", "entities": sorted(changed)})
    if rotated:
        v.append({"rule": "rotated", "entities": rotated})
    if (len(halls) != 1 or layout.townhall is None
            or layout.townhall.entity_id != halls[0].entity_id
            or layout.townhall.footprint != halls[0].footprint):
        v.append({"rule": "townhall"})

    # Most layouts are valid. Native set operations can establish that
    # quickly. Build per-cell diagnostics only when the fast check fails.
    overlap, outside, on_road = set(), set(), set()
    region = reference.region.cells
    if len(occupied) != area or not occupied <= region or not occupied.isdisjoint(layout.roads):
        seen = {}
        for b in layout.buildings:
            for c in b.footprint.cells():
                if c in seen:
                    overlap.update((seen[c], b.entity_id))
                seen[c] = b.entity_id
                if c not in region:
                    outside.add(b.entity_id)
                if c in layout.roads:
                    on_road.add(b.entity_id)
    for rule, ents in (("overlap", overlap), ("out_of_region", outside),
                       ("on_road", on_road)):
        if ents:
            v.append({"rule": rule, "entities": sorted(ents)})
    bad_road = [c for c in layout.roads if c not in region]
    if bad_road:
        v.append({"rule": "road_out_of_region", "cells": sorted(bad_road)[:20]})

    unsupported = [c for c, level in layout.roads.items()
                   if type(level) is not int or level not in (1, 2)]
    if unsupported:
        v.append({"rule": "road_level", "cells": sorted(unsupported)[:20]})
    else:
        connected = connected_road_cells(layout)
        bad1, bad2 = [], []
        lane = None
        for src in reference.road_needing():
            b = placed.get(src.entity_id)
            if b is None or src.entity_id in off_road:
                continue
            if src.road_level < 2:
                if b.footprint.border_cells().isdisjoint(connected):
                    bad1.append(src.entity_id)
            elif military == "connect":
                if lane is None:
                    lane = two_lane_connected(layout)
                if b.footprint.border_cells().isdisjoint(lane):
                    bad2.append(src.entity_id)
        if bad1:
            v.append({"rule": "no_road", "entities": sorted(bad1)})
        if two_lane_tiles(layout.roads) is None:
            v.append({"rule": "two_lane_not_2x2",
                      "cells": sorted(c for c, l in layout.roads.items() if l >= 2)})
        if bad2:
            v.append({"rule": "two_lane_path", "entities": sorted(bad2)})

    if not getattr(reference, "catalog_known", True):
        rep.unknown.append("chains: no catalog metadata, chain links cannot be checked")
    else:
        broken = chain_links(reference) - chain_links(layout)
        if broken:
            v.append({"rule": "chain_broken", "links": sorted(broken)})
    return rep
