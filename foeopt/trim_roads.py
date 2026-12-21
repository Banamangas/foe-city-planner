"""Shorten a complete city without solving a new global packing problem.

Walk the existing roads from the leaves towards the Town Hall. Keeping a cell
also keeps its parent, so every retained road has a path home. A deletion can
strand several buildings. Only commit the move if all of them fit again.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from typing import Callable

from foeopt.anchor_grid import AnchorGrid
from foeopt.legality import check
from foeopt.model import Building, Footprint, Layout
from foeopt.roads_first import Pattern, _bbox, skeleton_parents

Cell = tuple[int, int]
Moves = dict[int, Footprint]


def _repack(grid: AnchorGrid, bs: list[Building], i: int, owner: dict[Cell, int],
            room: int, movable: int, roads: int) -> Moves | None:
    """Try a few spots that displace neighbours. Fit those neighbours back
    into the vacated space, largest first, respecting their road needs too."""
    b = bs[i]
    fp = b.footprint
    choices = grid.adjacent(room | movable, roads, b)
    offsets = Footprint(0, 0, fp.width, fp.length).cells()
    for _ in range(8):
        if not choices:
            break
        # Maximise overlap with free space, then take the first in scan order.
        best = grid.most_contacts(choices, room, offsets)
        x, y = next(grid.cells(best))
        choices &= ~(best & -best)
        dest = replace(fp, x=x, y=y)
        displaced = {owner[c] for c in dest.cells() if c in owner} - {i}
        free = room
        for j in displaced:
            free |= grid.mask(bs[j].footprint.cells())
        free &= ~grid.mask(dest.cells())
        moves = {i: dest}
        for j in sorted(displaced, key=lambda j: (-len(bs[j].footprint.cells()), j)):
            other = bs[j]
            f = other.footprint
            spots = (grid.adjacent(free, roads, other) if other.needs_road else
                     grid.fits(free, f.width, f.length))
            if not spots:
                break
            x, y = next(grid.cells(spots))
            moves[j] = replace(f, x=x, y=y)
            free &= ~grid.mask(moves[j].cells())
        else:
            return moves
    return None


def _pass(layout: Layout, protected: frozenset[int], stop: Callable[[], bool]) -> Layout:
    grid = AnchorGrid(*_bbox(layout.region.cells))
    parent = skeleton_parents(Pattern(layout.townhall.footprint, frozenset(layout.roads), {}))
    left = set(parent)
    keep = {c for c, level in layout.roads.items() if level >= 2}
    if not keep <= left:
        return layout  # never split a two-lane tile, even a disconnected one
    bs = list(layout.buildings)
    users = defaultdict(set)
    fillers = defaultdict(list)
    owner = {}
    locked = set()
    for i, b in enumerate(bs):
        if b.is_townhall:
            continue
        if b.needs_road:
            for c in b.footprint.border_cells() & left:
                users[c].add(i)
        if b.chain_id or b.members or b.road_level >= 2 or b.entity_id in protected:
            locked.add(i)
            continue
        for c in b.footprint.cells():
            owner[c] = i
        if not b.needs_road:
            fillers[b.footprint.width, b.footprint.length].append(i)

    roads = grid.mask(left)
    free = grid.mask(layout.region.cells - left - layout.occupied_cells())
    # This union stays constant as buildings trade places. Only road removals
    # can add cells to it. Locked buildings can never be displaced.
    flexible = free | grid.mask(owner)

    def relocate(stranded, space, remaining) -> Moves | None:
        if locked.intersection(stranded):
            return None
        moves = {}
        for i in stranded:
            b = bs[i]
            fp = b.footprint
            room = space | grid.mask(fp.cells())
            spots = grid.adjacent(room, remaining, b)
            if spots:
                x, y = next(grid.cells(spots))
                moves[i] = replace(fp, x=x, y=y)
                space = room & ~grid.mask(moves[i].cells())
                continue
            # A same-size decoration can take the old spot without any search.
            swap = next((j for j in fillers[fp.width, fp.length]
                         if j not in moves and bs[j].footprint.border_cells() & left), None)
            if swap is not None:
                moves[i], moves[swap] = bs[swap].footprint, fp
            elif len(stranded) == 1:
                return _repack(grid, bs, i, owner, room, flexible, remaining)
            else:
                return None
        return moves

    for cell in reversed(parent):
        if stop():
            break
        if cell not in keep:
            left.remove(cell)
            stranded = sorted(i for i in users[cell] if bs[i].footprint.border_cells().isdisjoint(left))
            bit = grid.mask([cell])
            moves = relocate(stranded, free | bit, roads & ~bit)
            if moves is not None:
                roads &= ~bit
                flexible |= bit
                free |= bit
                # Vacate every old footprint before occupying any new one.
                for i in moves:
                    old = bs[i].footprint
                    free |= grid.mask(old.cells())
                    for c in old.cells():
                        del owner[c]
                    if bs[i].needs_road:
                        for c in old.border_cells() & left:
                            users[c].discard(i)
                for i, new in moves.items():
                    bs[i] = replace(bs[i], footprint=new)
                    free &= ~grid.mask(new.cells())
                    for c in new.cells():
                        owner[c] = i
                    if bs[i].needs_road:
                        for c in new.border_cells() & left:
                            users[c].add(i)
                continue
            left.add(cell)
        if parent[cell] is not None:
            keep.add(parent[cell])
    return replace(layout, buildings=bs, roads={c: v for c, v in layout.roads.items() if c in left})


def trim_roads(layout: Layout, *, military: str = "connect",
               off_road: frozenset[int] = frozenset(), should_stop=None) -> Layout:
    """Return a strictly smaller, game-legal layout or the input unchanged.

    Takes an expanded layout. A second pass can spend the space opened up by
    the first. Stop at a tie and respect cancellation even inside a pass.
    """
    if not layout.roads or layout.townhall is None or not layout.region.cells:
        return layout
    stop = should_stop or (lambda: False)
    if stop() or not check(layout, layout, military=military, off_road=off_road).ok:
        return layout
    best = layout
    for _ in range(3):
        if stop():
            break
        candidate = _pass(best, off_road, stop)
        if len(candidate.roads) >= len(best.roads):
            break
        if not check(candidate, layout, military=military, off_road=off_road).ok:
            break
        best = candidate
    return best
