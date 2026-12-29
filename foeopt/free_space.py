"""Gather a city's free squares in one place, without touching its roads.

The search minimises roads. Where the leftover squares end up is an accident,
often a scatter of 1x2 and 2x2 holes no building fits in. This pass keeps every
road cell and repacks the buildings, so the free squares form one big area.

How: pick a few target cells round which the free squares could form a large
rectangle. For each one, repeatedly lift the buildings of two small windows
(one round a stray hole, one near the target) and let CP-SAT put them back so
that the free cells lie as close to the target as possible, measured as walking
distance around roads. A step is kept only if it is no worse. The best layout
seen, by its largest free rectangle, wins. It is a local search: good, not
proven optimal.

Legal by construction: a building keeps the road level it touches now (0, 1 or
two-lane), linked chains move as one rigid block, and the caller still runs the
full legality gate. Measured 2026-12-28 on 30 player cities, see tasks/lessons.md.
"""
from __future__ import annotations

import random
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, replace
from typing import Callable

from foeopt.chains import compose, expand
from foeopt.legality import two_lane_connected
from foeopt.model import Building, Footprint, Layout, contact_cells
from foeopt.validate import connected_road_cells

Cell = tuple[int, int]
_ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))
_DIAG = ((1, 1), (1, -1), (-1, 1), (-1, -1))

GOOD_SIDE = 3          # a free strip narrower than this fits few buildings
STEP_S = 0.5           # CP-SAT cap for one pair of windows
WINDOW = (4, 9)        # half-width of a window, drawn per step
TARGET_SPACING = 8     # cells between two targets, so they offer a real choice


def free_cells(layout: Layout) -> set[Cell]:
    out = set(layout.region.cells) - layout.occupied_cells() - set(layout.roads)
    if layout.townhall is not None:
        out -= layout.townhall.footprint.cells()
    return out


def rect_rank(w: int, h: int) -> tuple[int, int]:
    """Orders rectangles: any one at least GOOD_SIDE wide beats every thinner
    one (a 31x1 strip is useless), then the larger area wins."""
    return min(w, h, GOOD_SIDE), w * h


def largest_rect(cells: set[Cell]) -> tuple[int, int]:
    """(width, length) of the best all-free rectangle by `rect_rank`; (0, 0)
    when nothing is free."""
    if not cells:
        return 0, 0
    xs = [x for x, _ in cells]
    ys = [y for _, y in cells]
    x0, x1 = min(xs), max(xs)
    height = [0] * (x1 - x0 + 2)            # the extra 0 ends every run
    best, rank = (0, 0), (0, 0)
    for y in range(min(ys), max(ys) + 1):
        for i in range(x1 - x0 + 1):
            height[i] = height[i] + 1 if (x0 + i, y) in cells else 0
        for i in range(x1 - x0 + 1):
            h, j = height[i], i
            while h:
                r = rect_rank(j - i + 1, h)
                if r > rank:
                    best, rank = (j - i + 1, h), r
                j += 1
                h = min(h, height[j])
    return best


def largest_area(cells: set[Cell]) -> int:
    """Cells in the biggest connected free area."""
    left, best = set(cells), 0
    while left:
        stack, n = [left.pop()], 1
        while stack:
            x, y = stack.pop()
            for dx, dy in _ORTHO:
                c = (x + dx, y + dy)
                if c in left:
                    left.remove(c)
                    stack.append(c)
                    n += 1
        best = max(best, n)
    return best


@dataclass(frozen=True)
class Packed:
    """One target's best layout and its largest free rectangle."""
    layout: Layout
    rect: tuple[int, int]
    area: int

    @property
    def rank(self) -> tuple:
        return (*rect_rank(*self.rect), self.area)


class _City:
    """The fixed part of the problem: open cells, and each building class with
    the anchors it may take. Read-only once built, so threads can share it."""

    def __init__(self, layout: Layout):
        self.layout = layout
        packed = compose(layout)
        self.connected = connected_road_cells(layout)
        self.lane = two_lane_connected(layout)
        th = layout.townhall.footprint.cells()
        self.th = [b for b in packed.buildings if b.is_townhall]
        rest = [b for b in packed.buildings if not b.is_townhall]
        # A chain piece outside a rigid block stays put: moving it alone could
        # break a link.
        self.fixed = [b for b in rest if b.chain_id and not b.members]
        self.movable = [b for b in rest if not b.chain_id or b.members]
        blocked = set(layout.roads) | th
        for b in self.fixed:
            blocked |= b.footprint.cells()
        self.open = frozenset(set(layout.region.cells) - blocked)
        # open cells in a row from each cell rightwards: fast "does it fit" tests
        self._runs: dict[Cell, int] = {}
        for x, y in sorted(self.open, reverse=True):
            self._runs[(x, y)] = self._runs.get((x + 1, y), 0) + 1
        self.near_road = frozenset(
            (x + dx, y + dy) for x, y in self.connected for dx, dy in _ORTHO) & self.open
        self.keys = [self._key(b) for b in self.movable]
        self.start = [(b.footprint.x, b.footprint.y) for b in self.movable]
        sample = dict(zip(self.keys, self.movable))
        # class -> {anchor: cells covered there}
        self.spots = {k: self._spots(k, b) for k, b in sample.items()}

    def _key(self, b: Building) -> tuple:
        fp, level = b.footprint, 0
        if b.needs_road:
            touch = contact_cells(b, fp.x, fp.y)
            have = 2 if touch & self.lane else 1 if touch & self.connected else 0
            level = min(b.road_level, have)
        return fp.width, fp.length, level, b.contact if level else None

    def _spots(self, key: tuple, b: Building) -> dict[Cell, frozenset[Cell]]:
        w, h, level, _ = key
        if level:
            # Anchors that put one contact cell of the building on a road.
            roads = self.lane if level == 2 else self.connected
            offsets = contact_cells(b, 0, 0)
            anchors = {(x - dx, y - dy) for x, y in roads for dx, dy in offsets}
        else:
            anchors = self.open
        runs = self._runs
        return {(x, y): Footprint(x, y, w, h).cells() for x, y in anchors
                if all(runs.get((x, y + dy), 0) >= w for dy in range(h))}

    def free(self, pos: list[Cell]) -> set[Cell]:
        out = set(self.open)
        for k, p in zip(self.keys, pos):
            out -= self.spots[k][p]
        return out

    def neighbours(self, c: Cell):
        """King moves that do not cut a corner round a road."""
        x, y = c
        for dx, dy in _ORTHO:
            if (x + dx, y + dy) in self.open:
                yield x + dx, y + dy
        for dx, dy in _DIAG:
            if ((x + dx, y + dy) in self.open and (x + dx, y) in self.open
                    and (x, y + dy) in self.open):
                yield x + dx, y + dy

    def walk(self, start: Cell, limit: int | None = None) -> dict[Cell, int]:
        """Distance from `start` through open cells, for the nearest `limit`."""
        dist, queue, out = {start: 0}, deque([start]), {}
        while queue and (limit is None or len(out) < limit):
            c = queue.popleft()
            out[c] = dist[c]
            for n in self.neighbours(c):
                if n not in dist:
                    dist[n] = dist[c] + 1
                    queue.append(n)
        return out

    def build(self, pos: list[Cell]) -> Layout:
        moved = [replace(b, footprint=replace(b.footprint, x=x, y=y))
                 for b, (x, y) in zip(self.movable, pos)]
        src = self.layout
        return expand(Layout(src.region, self.th + self.fixed + moved, src.townhall,
                             dict(src.roads), catalog_known=src.catalog_known))


def _targets(city: _City, count: int) -> list[Cell]:
    """Cells round which the free squares would form the largest rectangle,
    preferring places next to a road and places already partly free."""
    free = city.free(city.start)
    scored = []
    for c in city.open:
        if (c[0] + c[1]) % 2:
            continue
        blob = set(city.walk(c, len(free)))
        side, area = rect_rank(*largest_rect(blob))
        value = area if side == GOOD_SIDE else 0
        if not blob & city.near_road:
            value *= 0.5
        scored.append((value + 0.5 * len(blob & free), c))
    scored.sort(reverse=True)
    out: list[Cell] = []
    for _, c in scored:
        if all(max(abs(c[0] - o[0]), abs(c[1] - o[1])) >= TARGET_SPACING for o in out):
            out.append(c)
            if len(out) == count:
                break
    return out


def _resolve(city: _City, pos: list[Cell], free: set[Cell], far: dict[Cell, int],
             zone: set[Cell], seed: int, limit: float) -> list[Cell] | None:
    """Best re-placement of the buildings lying wholly inside `zone`: the most
    distance covered, so the least left free. None when there is no answer."""
    from ortools.sat.python import cp_model

    lifted: dict[tuple, list[int]] = defaultdict(list)
    room = free & zone
    for i, (k, p) in enumerate(zip(city.keys, pos)):
        if p in zone and city.spots[k][p] <= zone:
            lifted[k].append(i)
            room |= city.spots[k][p]
    if not lifted:
        return None
    m = cp_model.CpModel()
    cover: dict[Cell, list] = defaultdict(list)
    chosen: dict[tuple, dict[Cell, object]] = {}
    value = []
    for k, members in lifted.items():
        now = {pos[i] for i in members}
        row = chosen[k] = {}
        spots = city.spots[k]
        for p in sorted(room):
            cells = spots.get(p)
            if cells is None or not cells <= room:
                continue
            v = row[p] = m.new_bool_var("")
            m.add_hint(v, p in now)
            for c in cells:
                cover[c].append(v)
            value.append(v * sum(far[c] for c in cells))
        m.add(sum(row.values()) == len(members))
    for vs in cover.values():
        if len(vs) > 1:
            m.add_at_most_one(vs)
    m.maximize(sum(value))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = limit
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = seed
    solver.parameters.linearization_level = 2   # a packing: the LP guides it well
    if solver.solve(m) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    new = list(pos)
    for k, members in lifted.items():
        taken = {p for p, v in chosen[k].items() if solver.value(v)}
        left = sorted(taken - {pos[i] for i in members})
        for i in members:               # a building whose spot is still used stays
            if pos[i] not in taken:
                new[i] = left.pop()
    return new


def _gather(city: _City, target: Cell, end: float, seed: int,
            should_stop: Callable[[], bool]) -> Packed | None:
    """Pull the free cells towards `target` until `end`. None if no layout seen
    beats the starting one."""
    rng = random.Random(seed)
    walk = city.walk(target)
    beyond = max(walk.values()) + GOOD_SIDE     # cut off by roads: worst of all
    far = {c: walk.get(c, beyond) for c in city.open}
    pos, free = city.start, city.free(city.start)
    cost = sum(far[c] for c in free)
    near = sorted(city.open, key=lambda c: (far[c], c))[:int(len(free) * 1.8)]

    def score(cells):
        rect = largest_rect(cells)
        return (*rect_rank(*rect), largest_area(cells)), rect

    best_rank, best_rect = score(free)
    best_pos = None

    def window(c):
        r = rng.randint(*WINDOW)
        return {(x, y) for x in range(c[0] - r, c[0] + r + 1)
                for y in range(c[1] - r, c[1] + r + 1)} & city.open

    step = 0
    while not should_stop():
        left = end - time.monotonic()
        stray = sorted(c for c in free if far[c])
        if left <= 0.05 or not stray:
            break
        hole = rng.choices(stray, [far[c] ** 1.5 for c in stray])[0]
        wanted = [c for c in near if c not in free] or near
        zone = window(hole) | window(rng.choice(wanted))
        step += 1
        new = _resolve(city, pos, free, far, zone, seed + step, min(STEP_S, left))
        if new is None or new == pos:
            continue
        new_free = city.free(new)
        new_cost = sum(far[c] for c in new_free)
        if new_cost > cost:
            continue
        pos, free, cost = new, new_free, new_cost
        rank, rect = score(free)
        if rank > best_rank:
            best_rank, best_rect, best_pos = rank, rect, pos
    if best_pos is None:
        return None
    return Packed(city.build(best_pos), best_rect, best_rank[-1])


def gather_free_space(layout: Layout, *, seconds: float, threads: int = 1,
                      targets: int = 2, seed: int = 0,
                      should_stop: Callable[[], bool] | None = None) -> list[Packed]:
    """Layouts with the same roads as `layout` and a bigger free area, best
    first: at most one per target, each strictly better than `layout`. Empty
    when there is nothing to gain. Uses up to `threads` single-thread solvers,
    one per target; with fewer threads than targets they share the time."""
    if layout.townhall is None or seconds <= 0:
        return []
    begin = time.monotonic()
    stop = should_stop or (lambda: False)
    city = _City(layout)
    if not city.free(city.start) or not city.movable:
        return []
    spots = _targets(city, targets)
    end = begin + seconds
    found: list[Packed] = []
    errors: list[BaseException] = []
    queue = deque(enumerate(spots))
    lanes = max(1, min(threads, len(spots)))
    lock = threading.Lock()

    def lane():
        try:
            while True:
                with lock:
                    if not queue:
                        return
                    i, target = queue.popleft()
                    rounds = 1 + -(-len(queue) // lanes)    # this one and those behind it
                now = time.monotonic()
                out = _gather(city, target, now + (end - now) / rounds,
                              seed + 1000 * i, stop)
                if out is not None:
                    with lock:
                        found.append(out)
        except BaseException as exc:  # noqa: BLE001 -- re-raised by the caller's thread
            errors.append(exc)

    # CP-SAT releases the GIL while solving, so threads are enough here.
    others = [threading.Thread(target=lane, daemon=True) for _ in range(lanes - 1)]
    for t in others:
        t.start()
    lane()
    for t in others:
        t.join()
    if errors:
        raise errors[0]
    found.sort(key=lambda p: p.rank, reverse=True)
    return found
