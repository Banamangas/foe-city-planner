"""Corridor-granularity LNS (Track B, 2026-07-06 spec).

Destroy an under-used road corridor's neighbourhood, rebuild it as a balanced
double row around a 1-wide gap, keep only strict improvements. Roads are never
placed directly: route() recomputes the network from building positions, so a
repair shapes roads by shaping placements."""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, replace

from foeopt.anneal import anneal
from foeopt.legality import check, needed_two_lane_roads
from foeopt.model import Building, Footprint, Layout
from foeopt.packer import PackResult
from foeopt.polish import polish
from foeopt.quality import road_cell_load
from foeopt.router import RouteError, route

_ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))
Cell = tuple[int, int]
_REANNEAL_SLICE = 2.0


def _underused(layout: Layout) -> set[Cell]:
    """Road cells with load <= 1, excluding tolerated junctions (a load-1 cell
    whose other >=3 orthogonal neighbours are roads — rule-2 semantics)."""
    load = road_cell_load(layout)
    roads = layout.roads
    out = set()
    for c, v in load.items():
        if v >= 2:
            continue
        n_road = sum(((c[0] + dx, c[1] + dy) in roads) for dx, dy in _ORTHO)
        if v == 1 and n_road >= 3:
            continue
        out.add(c)
    return out


def find_corridor(layout: Layout, rng: random.Random, *,
                  max_buildings: int = 12) -> tuple[list[Cell], list[Building]] | None:
    """One corridor pick: BFS-flood the under-used set from an rng-chosen seed
    cell; victims = non-TH buildings orthogonally adjacent to the run. Runs are
    truncated from the far end (BFS order) until the victim count fits."""
    cand = _underused(layout)
    if not cand:
        return None
    seed = rng.choice(sorted(cand))
    run: list[Cell] = [seed]
    seen = {seed}
    i = 0
    while i < len(run):                        # BFS: run stays sorted by distance
        cx, cy = run[i]
        i += 1
        for dx, dy in _ORTHO:
            n = (cx + dx, cy + dy)
            if n in cand and n not in seen:
                seen.add(n)
                run.append(n)
    cell_owner: dict[Cell, Building] = {}
    for b in layout.buildings:
        if b.is_townhall:
            continue
        for c in b.footprint.cells():
            cell_owner[c] = b

    # Victim count is monotone over BFS prefixes. Stop at the first
    # overflow instead of rescanning every shorter prefix from scratch.
    victims = {}
    for i, (cx, cy) in enumerate(run):
        adjacent = {}
        for dx, dy in _ORTHO:
            b = cell_owner.get((cx + dx, cy + dy))
            if b is not None and b.entity_id not in victims:
                adjacent[b.entity_id] = b
        if len(victims) + len(adjacent) > max_buildings:
            run = run[:i]
            break
        victims.update(adjacent)
    return (run, [victims[k] for k in sorted(victims)]) if victims else None


def _partition(frontages: list[int]) -> int:
    """Minimum longer frontage, with the original smallest-mask tie-break."""
    total = sum(frontages)
    # The first mask reaching each sum is minimal. Any new mask uses a
    # higher bit than every previously recorded mask.
    masks = {0: 0}
    for i, width in enumerate(frontages):
        for size, mask in tuple(masks.items()):
            masks.setdefault(size + width, mask | (1 << i))
    return min((max(size, total - size), mask) for size, mask in masks.items())[1]


def _lane_candidates(area: set[Cell]) -> list[list[Cell]]:
    """Maximal straight 1-wide segments (len >= 2) inside `area`, both axes."""
    lanes: list[list[Cell]] = []
    for horiz in (True, False):
        key = (lambda c: (c[1], c[0])) if horiz else (lambda c: (c[0], c[1]))
        step = (1, 0) if horiz else (0, 1)
        cells = sorted(area, key=key)
        seg: list[Cell] = []
        for c in cells:
            if seg and (seg[-1][0] + step[0], seg[-1][1] + step[1]) == c:
                seg.append(c)
            else:
                if len(seg) >= 2:
                    lanes.append(seg)
                seg = [c]
        if len(seg) >= 2:
            lanes.append(seg)
    return lanes


def _place_row(members: list[Building], lane: list[Cell], side: int,
               free: set[Cell], horiz: bool) -> list[Building] | None:
    """Pack `members` shoulder-to-shoulder along the lane on one side.
    side=-1: before the lane row/col; side=+1: after. Returns re-footprinted
    buildings or None if any member cannot fit."""
    placed: list[Building] = []
    used: set[Cell] = set()
    cursor = 0
    lx, ly = lane[0]
    for b in members:
        # FoE buildings cannot rotate: always place at the canonical (w, l).
        # The lane orientation decides which extent runs ALONG the lane.
        w, l = b.footprint.width, b.footprint.length
        if horiz:
            along, depth = w, l          # x-extent runs along a horizontal lane
            bx = lx + cursor
            by = ly - depth if side < 0 else ly + 1
        else:
            along, depth = l, w          # y-extent runs along a vertical lane
            bx = lx - depth if side < 0 else lx + 1
            by = ly + cursor
        fp = Footprint(bx, by, w, l)
        cells = fp.cells()
        # _lane_candidates returns contiguous segments ordered from their start.
        if cursor + along <= len(lane) and cells <= free and cells.isdisjoint(used):
            placed.append(replace(b, footprint=fp))
            used |= cells
            cursor += along
        else:
            return None
    return placed


def _place_fillers(fillers: list[Building], free: set[Cell]) -> list[Building] | None:
    placed: list[Building] = []
    remaining = set(free)
    for b in sorted(fillers, key=lambda b: -(b.footprint.width * b.footprint.length)):
        w, l = b.footprint.width, b.footprint.length
        spot = None
        for (x, y) in sorted(remaining):
            fp = Footprint(x, y, w, l)   # canonical orientation only (no rotation)
            if fp.cells() <= remaining:
                spot = fp
                break
        if spot is None:
            return None
        placed.append(replace(b, footprint=spot))
        remaining -= spot.cells()
    return placed


def rebuild_corridor(layout: Layout, run_cells: list[Cell], victims: list[Building],
                     rng: random.Random) -> Layout | None:
    victim_ids = {b.entity_id for b in victims}
    keep = [b for b in layout.buildings if b.entity_id not in victim_ids]
    occupied: set[Cell] = set()
    for b in keep:
        occupied |= b.footprint.cells()
    fixed = needed_two_lane_roads(layout)
    free = set(layout.region.cells) - occupied
    free.difference_update(fixed)
    core: set[Cell] = set(run_cells)
    for v in victims:
        core |= v.footprint.cells()
    area = {c for c in free
            if c in core or any((c[0] + dx, c[1] + dy) in core for dx, dy in _ORTHO)}
    lanes = _lane_candidates(area)
    rng.shuffle(lanes)                      # tie-break order only, see below
    consumers = [v for v in victims if v.needs_road]
    fillers = [v for v in victims if not v.needs_road]
    # The split depends only on the victims, never on a candidate lane.
    mask = _partition([min(b.footprint.width, b.footprint.length) for b in consumers])
    side_a = [b for i, b in enumerate(consumers) if mask >> i & 1]
    side_b = [b for i, b in enumerate(consumers) if not mask >> i & 1]
    best: Layout | None = None
    for lane in lanes:
        horiz = len(lane) > 1 and lane[1][1] == lane[0][1]
        lane_free = free - set(lane)           # buildings must not cover the lane
        rows_a = _place_row(side_a, lane, -1, lane_free, horiz)
        if rows_a is None:
            continue
        used_a: set[Cell] = set()
        for b in rows_a:
            used_a |= b.footprint.cells()
        rows_b = _place_row(side_b, lane, +1, lane_free - used_a, horiz)
        if rows_b is None:
            continue
        used: set[Cell] = set(used_a)
        for b in rows_b:
            used |= b.footprint.cells()
        filled = _place_fillers(fillers, lane_free - used)
        if filled is None:
            continue
        cand = Layout(layout.region, keep + rows_a + rows_b + filled,
                      layout.townhall, {})
        try:
            cand.roads = route(cand, fixed=fixed)
        except RouteError:
            continue
        # A lane that merely routes is not necessarily an improvement (a lane
        # far from the Townhall can cost more to connect than the double-load
        # saves). Evaluate every candidate lane and keep the fewest-roads one
        # instead of stopping at the first that happens to validate -- ties are
        # broken by the rng-shuffled scan order for diversity across repairs.
        if (best is None or len(cand.roads) < len(best.roads)) and check(cand, layout).ok:
            best = cand
    return best


@dataclass
class LNSResult:
    final: PackResult        # never-worse vs base; same unplaced set
    base_layout: Layout      # post-polish, pre-LNS ("before" for viz)
    rounds: int              # corridor attempts made
    accepted: int            # improvements accepted


def lns_polish(layout: Layout, *, repack_budget: float, anneal_budget: float,
               lns_budget: float, seed: int = 0) -> LNSResult:
    """polish(), then corridor destroy-repair rounds until lns_budget is spent.

    Each round: find_corridor picks a destroy set; rebuild_corridor returns its
    own best-scoring candidate across every lane placement it tried (or None).
    That candidate is accepted only on strict improvement over the current
    best -- rebuild_corridor already picked its best internally, so this is
    the sole acceptance gate, not a redundant one. After each acceptance, a
    short re-anneal slice (fixed 2s, carved out of the remaining lns_budget)
    lets single-building moves clean up around the rewrite; the refined
    layout replaces `best` only if it re-routes to a valid, no-worse result --
    anneal() scores road access alone, so check the tile and chain rules
    before accepting any refinement.

    Invariants (never-worse anchoring, as in anneal/polish): the result's
    `unplaced` is exactly the post-polish base's `unplaced` (LNS only moves
    already-placed buildings), `len(final.layout.roads) <= len(base_layout.roads)`,
    and a single seed drives the picks, repairs and re-anneal seed draws.
    Reproducibility requires the same number of trials, moves and rounds.
    Wall-clock budgets alone can allow different amounts of work.
    """
    base = polish(layout, repack_budget=repack_budget,
                  anneal_budget=anneal_budget, seed=seed)
    # Legacy repacking can lose a chain link or replace a 2x2 tile with
    # a single cell. Prefer the verified input to an illegal starting point.
    if not base.unplaced and not check(base.layout, layout).ok and check(layout, layout).ok:
        base = PackResult(layout=layout, unplaced=[], trials=base.trials)
    rng = random.Random(seed)
    best = base.layout
    rounds = accepted = 0
    deadline = time.monotonic() + lns_budget
    while time.monotonic() < deadline:
        picked = find_corridor(best, rng)
        if picked is None:
            break
        rounds += 1
        run, victims = picked
        cand = rebuild_corridor(best, run, victims, rng)
        if cand is None or len(cand.roads) >= len(best.roads):
            continue
        accepted += 1
        best = cand
        slice_budget = min(_REANNEAL_SLICE, max(0.0, deadline - time.monotonic()))
        if slice_budget > 0:
            refined = anneal(best, budget_seconds=slice_budget,
                             seed=rng.randrange(2 ** 32))
            routed = Layout(best.region, refined.layout.buildings,
                            refined.layout.townhall, {})
            try:
                routed.roads = route(routed, fixed=needed_two_lane_roads(best))
            except RouteError:
                continue
            if len(routed.roads) <= len(best.roads) and check(routed, best).ok:
                best = routed
    final = PackResult(layout=best, unplaced=base.unplaced, trials=base.trials,
                       base_roads=len(base.layout.roads))
    return LNSResult(final=final, base_layout=base.layout,
                     rounds=rounds, accepted=accepted)
