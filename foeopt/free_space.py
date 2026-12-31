"""Gather a city's free squares in one place, without touching its roads.

The search minimises roads. Where the leftover squares end up is an accident,
often a scatter of 1x2 and 2x2 holes no building fits in. This pass keeps every
road cell and repacks the buildings, so the free squares form one big area.

How: pick a few target cells round which the free squares could form a large
rectangle. For each one, repeatedly lift the buildings of two small windows
(one round a stray hole, one near the target) and let CP-SAT put them back so
that the free cells lie as close to the target as possible, measured as walking
distance around roads. A step is kept only if it is no worse. The best layout
seen wins (`free_rank`). Such a search soon settles where no window helps, so
after STUCK steps without progress the attempt goes back to its best layout and
aims at a somewhat bigger rectangle it has not aimed at yet. Then that big
rectangle is kept free and the rest is rearranged so that few free squares are
useless (`wasted_cells`). It is a local search: good, not proven optimal.

Legal by construction: a building keeps the road level it touches now (0, 1 or
two-lane), linked chains move as one rigid block, and the caller still runs the
full legality gate. Measured 2026-12-28 on 30 player cities, see tasks/lessons.md.
"""
from __future__ import annotations

import multiprocessing
import os
import sys
import threading
import random
import time
from collections import defaultdict, deque
from dataclasses import dataclass, replace
from typing import Callable

from foeopt.chains import compose, expand
from foeopt.legality import two_lane_connected
from foeopt.machine import MAX_THREADS, total_memory_gb
from foeopt.model import Building, Footprint, Layout, contact_cells
from foeopt.validate import connected_road_cells

Cell = tuple[int, int]
_ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))
_DIAG = ((1, 1), (1, -1), (-1, 1), (-1, -1))

GOOD_SIDE = 3          # a free strip narrower than this fits few buildings
STEP_S = 0.5           # CP-SAT cap for one pair of windows
WINDOW = (4, 9)        # half-width of a window, drawn per step
STUCK = 15             # steps without progress before aiming elsewhere
CLEAN_SHARE = 0.12     # of the time, kept for the wasted squares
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
    fp = _largest_rect(cells)
    return (fp.width, fp.length) if fp else (0, 0)


def _largest_rect(cells: set[Cell]) -> Footprint | None:
    if not cells:
        return None
    xs = [x for x, _ in cells]
    ys = [y for _, y in cells]
    x0, x1 = min(xs), max(xs)
    height = [0] * (x1 - x0 + 2)            # the extra 0 ends every run
    best, rank = None, (0, 0)
    for y in range(min(ys), max(ys) + 1):
        for i in range(x1 - x0 + 1):
            height[i] = height[i] + 1 if (x0 + i, y) in cells else 0
        for i in range(x1 - x0 + 1):
            h, j = height[i], i
            while h:
                r = rect_rank(j - i + 1, h)
                if r > rank:
                    best, rank = Footprint(x0 + i, y - h + 1, j - i + 1, h), r
                j += 1
                h = min(h, height[j])
    return best


def rectangle_stats(layout: Layout, free: set[Cell]) -> dict:
    """Describe the exact rectangle selected by the existing packing order."""
    rect = _largest_rect(free)
    if rect is None:
        return {"free_rect": [0, 0]}
    stats = {"free_rect": [rect.width, rect.length]}
    if layout.townhall is not None:
        extra = _road_extension(layout, free, rect)
        stats["free_access"] = {"x": rect.x, "y": rect.y, "extra_roads": extra}
    return stats


def _road_extension(layout: Layout, free: set[Cell], rect: Footprint) -> int | None:
    """Fewest new ordinary road cells to reach the rectangle without shrinking it.

    Walk backwards from its four edges to the Town Hall border. Each existing
    road costs zero, including any disconnected stretch we could join. Only
    free cells outside the rectangle can become new roads, at cost one.
    """
    goal = layout.townhall.footprint.border_cells()
    seen = set(rect.cells())
    queue = deque()

    def visit(c, distance):
        if c in seen:
            return
        # The cost to enter a cell is independent of the direction of arrival.
        # With the cheapest frontier first, its first visit is already optimal.
        if c in layout.roads and c in layout.region.cells:
            queue.appendleft((c, distance))
        elif c in free:
            queue.append((c, distance + 1))
        else:
            return
        seen.add(c)

    for c in rect.border_cells():
        visit(c, 0)
    while queue:
        c, distance = queue.popleft()
        if c in goal:
            return distance
        x, y = c
        for dx, dy in _ORTHO:
            visit((x + dx, y + dy), distance)
    return None


def wasted_cells(cells: set[Cell]) -> set[Cell]:
    """Free cells almost no building can use: those with no free cell above or
    below, i.e. single squares and rows one square high. Buildings cannot
    rotate, and the event buildings one square thin that players do want
    (Nightmare Box 1x2, Warforge Trench 1x3) all stand upright."""
    return {(x, y) for x, y in cells
            if (x, y - 1) not in cells and (x, y + 1) not in cells}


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
    """One attempt's best layout and what its free squares look like."""
    layout: Layout
    rect: tuple[int, int]
    wasted: int
    area: int
    source: int = 0         # index of the layout it was packed from

    @property
    def rank(self) -> tuple:
        return free_rank(self.rect, self.wasted, self.area)


def free_rank(rect: tuple[int, int], wasted: int, area: int = 0) -> tuple:
    """Orders the free space of layouts, best highest. A wasted square cancels
    one square of the big rectangle, so neither is chased at any price."""
    side, size = rect_rank(*rect)
    return side, size - wasted, size, area


class _City:
    """Shared geometry of a source layout. Each worker caches only anchors it tries."""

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
        self._cache = {}

    def __getstate__(self):
        # The next round may run in a different process. Never send the large
        # footprint cache through the pool or hold it in the parent between rounds.
        return {**vars(self), "_cache": {}}

    def _key(self, b: Building) -> tuple:
        fp, level = b.footprint, 0
        if b.needs_road:
            touch = contact_cells(b, fp.x, fp.y)
            have = 2 if touch & self.lane else 1 if touch & self.connected else 0
            level = min(b.road_level, have)
        return fp.width, fp.length, level, b.contact if level else None

    def spot(self, k: tuple, p: Cell, b: Building):
        row = self._cache.setdefault(k, {})
        if p not in row:
            x, y = p
            w, h, level, _ = k
            roads = self.lane if level == 2 else self.connected
            fits = all(self._runs.get((x, y + dy), 0) >= w for dy in range(h))
            if fits and level:
                fits = not roads.isdisjoint(contact_cells(b, x, y))
            row[p] = Footprint(x, y, w, h).cells() if fits else None
        return row[p]

    def free(self, pos: list[Cell]) -> set[Cell]:
        out = set(self.open)
        for k, p in zip(self.keys, pos):
            out -= Footprint(*p, k[0], k[1]).cells()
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


def _targets(city: _City, count: int, until: float = float("inf")) -> list[Cell]:
    """Cells round which the free squares would form the largest rectangle,
    preferring places next to a road and places already partly free."""
    free = city.free(city.start)
    scored = []
    for c in city.open:
        if _stopped() or time.monotonic() >= until:
            break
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


def _resolve(city: _City, pos: list[Cell], free: set[Cell], far: dict[Cell, int] | None,
             zone: set[Cell], seed: int, limit: float) -> list[Cell] | None:
    """Best re-placement of the buildings lying wholly inside `zone`: the least
    distance left free or, without `far`, the fewest wasted squares. None when
    there is no answer."""
    from ortools.sat.python import cp_model

    lifted: dict[tuple, list[int]] = defaultdict(list)
    room = free & zone
    for i, (k, p) in enumerate(zip(city.keys, pos)):
        if p not in zone:
            continue
        cells = Footprint(*p, k[0], k[1]).cells()
        if cells <= zone:
            lifted[k].append(i)
            room |= cells
    if not lifted:
        return None
    m = cp_model.CpModel()
    cover: dict[Cell, list] = defaultdict(list)
    chosen: dict[tuple, dict[Cell, object]] = {}
    value = []
    for k, members in lifted.items():
        now = {pos[i] for i in members}
        row = chosen[k] = {}
        sample = city.movable[members[0]]
        for p in sorted(room):
            cells = city.spot(k, p, sample)
            if cells is None or not cells <= room:
                continue
            v = row[p] = m.new_bool_var("")
            m.add_hint(v, p in now)
            for c in cells:
                cover[c].append(v)
            if far:
                value.append(v * sum(far[c] for c in cells))
        m.add(sum(row.values()) == len(members))
    for vs in cover.values():
        if len(vs) > 1:
            m.add_at_most_one(vs)
    if not far:
        # wasted >= free(c) - free(above) - free(below), for every cell whose
        # own state or whose neighbour's can change here.
        def is_free(c):
            return 1 - sum(cover[c]) if c in room else int(c in free)
        near = {(x, y + d) for x, y in room for d in (-1, 0, 1)}
        for x, y in sorted(near & (room | free)):
            others = is_free((x, y - 1)) + is_free((x, y + 1))
            if isinstance(others, int) and others > 0:
                continue            # a free neighbour that stays free
            w = m.new_bool_var("")
            m.add(w + others >= is_free((x, y)))
            value.append(-w)
    m.maximize(sum(value))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = limit
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = seed
    solver.parameters.linearization_level = 2   # a packing: the LP guides it well
    # Preparing such a small model costs more than it saves: half again as many
    # steps without these two.
    solver.parameters.symmetry_level = 0
    solver.parameters.cp_model_probing_level = 0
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


class _Attempt:
    """One layout being packed towards one target. `run` can be called again
    to carry on, so weak attempts can be dropped along the way."""

    def __init__(self, city: _City, target: Cell, seed: int, source: int = 0):
        self.city, self.source = city, source
        self.rng, self.seed, self.step = random.Random(seed), seed, 0
        walk = city.walk(target)
        beyond = max(walk.values()) + GOOD_SIDE     # cut off by roads: worst of all
        self.far = {c: walk.get(c, beyond) for c in city.open}
        self.pos, self.free = city.start, city.free(city.start)
        self.cost = self._cost(self.free)
        self.near = sorted(city.open, key=lambda c: (self.far[c], c))[:int(len(self.free) * 1.8)]
        self.start_rank = self.rank = self._see(self.free)
        self.best = self.pos
        self.idle = 0                               # steps since the last progress
        self.aimed: set[Footprint] = set()          # rectangles already aimed at
        self.initial_shape = self._shape(self.pos)
        self.seen = {self.initial_shape}

    def _shape(self, pos: list[Cell]) -> int:
        """Which sizes stand where, whichever building it is."""
        return hash(frozenset((k[0], k[1], p) for k, p in zip(self.city.keys, pos)))

    def _aim(self) -> bool:
        """From the best layout, go for a bigger rectangle near its big one,
        rather one with few buildings in the way. False when none is left."""
        rng, free = self.rng, self.city.free(self.best)
        big = _largest_rect(free)
        area = big.width * big.length
        if min(big.width, big.length) < GOOD_SIDE:
            # Any usable rectangle beats a thin strip: look round a free cell.
            x, y = rng.choice(sorted(free))
            area, big = 0, Footprint(x - 1, y - 1, GOOD_SIDE, GOOD_SIDE)
        most = min(len(free), max(GOOD_SIDE * (GOOD_SIDE + 1), int(1.4 * area) + 4))
        choice, least = None, float("inf")
        for _ in range(400 if most > area else 0):
            w = max(GOOD_SIDE, big.width + rng.randint(-4, 5))
            h = max(GOOD_SIDE, big.length + rng.randint(-4, 5))
            rect = Footprint(big.x + rng.randint(-(w // 2), big.width // 2 + 1),
                             big.y + rng.randint(-(h // 2), big.length // 2 + 1), w, h)
            if not area < w * h <= most or rect in self.aimed:
                continue
            cells = rect.cells()
            if cells <= self.city.open:
                effort = len(cells - free) / (w * h - area) ** 0.5 * rng.uniform(0.8, 1.25)
                if effort < least:
                    choice, least = rect, effort
        if choice is None:
            return False
        self.aimed.add(choice)
        x0, y0, x1, y1 = (choice.x, choice.y, choice.x + choice.width - 1,
                          choice.y + choice.length - 1)
        inside = choice.cells()
        self.far = {(x, y): 0 if (x, y) in inside else
                    GOOD_SIDE + min(12, max(x0 - x, x - x1, y0 - y, y - y1))
                    for x, y in self.city.open}
        self.near = sorted(inside)
        self.pos, self.free = self.best, free
        self.cost, self.seen = self._cost(free), {self._shape(self.best)}
        return True

    def _cost(self, free: set[Cell]) -> int:
        return sum(self.far[c] for c in free)

    def _see(self, free: set[Cell]) -> tuple:
        return free_rank(largest_rect(free), len(wasted_cells(free)), largest_area(free))

    def _window(self, c: Cell) -> set[Cell]:
        r = self.rng.randint(*WINDOW)
        return {(x, y) for x in range(c[0] - r, c[0] + r + 1)
                for y in range(c[1] - r, c[1] + r + 1)} & self.city.open

    def run(self, end: float, should_stop: Callable[[], bool],
            on_step: Callable[["_Attempt"], None] | None = None) -> None:
        """Pull the free cells towards the target, then towards one bigger
        rectangle after the other, until `end`."""
        rng = self.rng
        while not should_stop():
            left = end - time.monotonic()
            if left <= 0.05:
                return
            stray = sorted(c for c in self.free if self.far[c])
            if self.idle >= STUCK or not stray or self.free.issuperset(self.near):
                self.idle = 0
                if self._aim():
                    continue
                if not stray:
                    return
            far = self.far
            hole = rng.choices(stray, [far[c] ** 1.5 for c in stray])[0]
            wanted = [c for c in self.near if c not in self.free] or self.near
            zone = self._window(hole) | self._window(rng.choice(wanted))
            self.step += 1
            self.idle += 1
            new = _resolve(self.city, self.pos, self.free, far, zone,
                           self.seed + self.step, min(STEP_S, left))
            if new is None or new == self.pos:
                continue
            free = self.city.free(new)
            cost = self._cost(free)
            shape = self._shape(new)
            if _tell_shape and shape != self.initial_shape:
                _tell_shape((self.source, shape))
            if cost > self.cost or (cost == self.cost and shape in self.seen):
                continue
            self.seen.add(shape)
            if cost < self.cost:
                self.idle = 0
            self.pos, self.free, self.cost = new, free, cost
            rank = self._see(free)
            if rank > self.rank:
                self.rank, self.best = rank, new
            if on_step:
                on_step(self)

    def clean(self, end: float, should_stop: Callable[[], bool],
              on_step: Callable[["_Attempt"], None] | None = None) -> None:
        """From the best layout seen: keep its big rectangle free and rearrange
        the rest until no square is wasted, or until `end`. Done apart from
        `run`, whose steps take 2.5 times longer when they count wasted
        squares too, for no better result (tasks/lessons.md, 2026-12-29)."""
        self.pos, self.free = self.best, self.city.free(self.best)
        rect = _largest_rect(self.free)
        kept = rect.cells() if rect else frozenset()
        wasted = wasted_cells(self.free)
        seen = {self._shape(self.pos)}
        while wasted and self.free != kept and not should_stop():
            left = end - time.monotonic()
            if left <= 0.05:
                return
            # The second window brings in other small gaps to trade with: 280
            # wasted squares fell to 83 with it, to 209 without.
            zone = (self._window(self.rng.choice(sorted(wasted)))
                    | self._window(self.rng.choice(sorted(self.free - kept)))) - kept
            self.step += 1
            new = _resolve(self.city, self.pos, self.free, None, zone,
                           self.seed + self.step, min(STEP_S, left))
            if new is None or new == self.pos:
                continue
            free = self.city.free(new)
            now = wasted_cells(free)
            shape = self._shape(new)
            if _tell_shape and shape != self.initial_shape:
                _tell_shape((self.source, shape))
            if len(now) > len(wasted) or (len(now) == len(wasted) and shape in seen):
                continue
            seen.add(shape)
            self.pos, self.free, wasted = new, free, now    # equal: try from elsewhere
            rank = self._see(free)
            if rank > self.rank:
                self.rank, self.best = rank, new
            if on_step:
                on_step(self)

    def result(self) -> Packed | None:
        """None when nothing seen beats the starting layout."""
        if self.rank <= self.start_rank:
            return None
        free = self.city.free(self.best)
        return Packed(self.city.build(self.best), largest_rect(free),
                      len(wasted_cells(free)), largest_area(free), self.source)


def gather_free_space(layouts: Layout | list[Layout], *, seconds: float, threads: int = 1,
                      targets: int | list[int] = 2, seed: int = 0,
                      should_stop: Callable[[], bool] | None = None,
                      on_step: Callable[[int, _Attempt], None] | None = None,
                      on_count: Callable[[int], None] | None = None) -> list[Packed]:
    """Pack each layout towards up to `targets` places (one number for all, or
    one per layout), roads untouched. The results are the layouts strictly
    better than the one they came from, best first; empty when there is
    nothing to gain.

    The last CLEAN_SHARE of the time goes to the wasted squares. Before that,
    every attempt gets an equal first share of the time, then the weaker half
    is dropped, and so on until the attempts left fit on `threads` (at least
    two stay, for a choice). `on_step(attempt number, attempt)` is called in
    the caller's thread on the first change and each new best.
    `on_count` reports distinct changed shapes across workers per source,
    including rejected placements and excluding the starting arrangement."""
    if on_count:
        on_count(0)
    if isinstance(layouts, Layout):
        layouts = [layouts]
    if isinstance(targets, int):
        targets = [targets] * len(layouts)
    stop = should_stop or (lambda: False)
    jobs = [(i, lay, min(n, MAX_THREADS)) for i, (lay, n) in enumerate(zip(layouts, targets))
            if n > 0 and lay.townhall is not None]
    if not jobs or seconds <= 0.05 or stop():
        return []
    end = time.monotonic() + seconds
    gathered = end - CLEAN_SHARE * seconds
    lanes = min(packing_workers(threads), sum(n for _, _, n in jobs))
    with _Crew(lanes, stop, on_step, end, on_count) as crew:
        # Leave time for actual packing even on unusually empty maps.
        until = time.monotonic() + max(0, gathered - time.monotonic()) * 0.4
        ready = crew.map(_prepare, [(*job, seed, until) for job in jobs])
        attempts = dict(enumerate(a for group in ready for a in group))
        alive, keep = list(attempts), max(2, lanes)
        while alive and not stop() and time.monotonic() < gathered:
            rounds = 1                      # this one and the halvings still to come
            while len(alive) >> (rounds - 1) > keep:
                rounds += 1
            now = time.monotonic()
            if gathered - now > 0.05:
                crew.work(attempts, alive, "run", now + (gathered - now) / rounds)
            if rounds == 1:
                break
            alive.sort(key=lambda n: attempts[n].rank, reverse=True)
            del alive[max(keep, len(alive) // 2):]
        if alive and not stop() and time.monotonic() < end:
            crew.work(attempts, alive, "clean", end)
    found = [p for a in attempts.values() if (p := a.result()) is not None]
    found.sort(key=lambda p: p.rank, reverse=True)
    return found


def packing_workers(threads: int) -> int:
    """Each lane runs a separate Python interpreter and a single-threaded solver."""
    ram = total_memory_gb() or 2
    return max(1, min(threads, os.cpu_count() or 1, MAX_THREADS, 6, int(ram)))


def _prepare(job: tuple[int, Layout, int, int, float]) -> list[_Attempt]:
    """The attempts for one layout."""
    source, layout, targets, seed, until = job
    if _stopped() or time.monotonic() >= until:
        return []
    city = _City(layout)
    if not city.movable or not city.free(city.start):
        return []
    return [_Attempt(city, target, seed + 10_000 * source + 1000 * i, source)
            for i, target in enumerate(_targets(city, targets, until))]


def _lane(job: tuple[list[tuple[int, _Attempt]], str, float]) -> list[tuple[int, _Attempt]]:
    """Work on some attempts one after the other, sharing the time to `end`."""
    attempts, method, end = job
    for i, (n, attempt) in enumerate(attempts):
        now = time.monotonic()
        getattr(attempt, method)(now + (end - now) / (len(attempts) - i), _stopped,
                                 _tell and (lambda a, n=n: _tell((n, a.step, a.pos, a.best))))
    return attempts


# Set in each worker process by _join_crew.
_stopped: Callable[[], bool] = lambda: False
_tell: Callable[[tuple], None] | None = None
_tell_shape: Callable[[tuple], None] | None = None


def _join_crew(stop, steps, previews, counting) -> None:
    global _stopped, _tell, _tell_shape
    _stopped = stop.is_set
    _tell = steps.put if previews else None
    _tell_shape = steps.put if counting else None


class _Crew:
    """`lanes` worker processes. Threads would not do: placing buildings takes
    as much Python as solver time, and 12 threads got less done than 4."""

    def __init__(self, lanes: int, should_stop: Callable[[], bool],
                 on_step: Callable[[int, _Attempt], None] | None, end: float,
                 on_count: Callable[[int], None] | None = None):
        self.on_count = on_count
        self.tried: set[tuple[int, int]] = set()
        self.end = end
        self.lanes, self.should_stop, self.on_step = lanes, should_stop, on_step
        self.attempts: dict[int, _Attempt] = {}
        self.pool = None

    def __enter__(self):
        # Do not fork a threaded web server with locks held. Frozen POSIX
        # executables need their platform default start method.
        method = None
        if (threading.active_count() > 1 and not getattr(sys, "frozen", False)
                and multiprocessing.get_start_method() == "fork"):
            method = "spawn"
        ctx = multiprocessing.get_context(method)
        self.stop = ctx.Event()
        self.steps = ctx.SimpleQueue() if self.on_step or self.on_count else None
        self.pool = ctx.Pool(self.lanes, _join_crew,
                             (self.stop, self.steps, bool(self.on_step), bool(self.on_count)))
        return self

    def __exit__(self, *exc):
        self.pool.terminate()
        self.pool.join()
        if self.steps:
            self.steps.close()

    def map(self, job: Callable, items: list) -> list:
        """`job` on every item; meanwhile pass on the steps and the stop."""
        result = self.pool.map_async(job, items, chunksize=1)
        while not result.ready():
            result.wait(0.05)
            now = time.monotonic()
            if now >= self.end or self.should_stop():
                self.stop.set()
                self.end = min(self.end, now)
                # A solver step may still be unwinding. If a worker stalls,
                # keep the snapshots already received and terminate the pool.
                if now > self.end + STEP_S + 0.5:
                    return []
            self._report()
        # Steps still queued are older than the attempts about to be returned.
        self._report()
        return result.get()

    def work(self, attempts: dict[int, _Attempt], numbers: list[int], method: str,
             end: float) -> None:
        """Advance these attempts in place."""
        self.attempts = attempts
        todo = [(n, attempts[n]) for n in numbers]
        for lane in self.map(_lane, [(todo[i::self.lanes], method, end)
                                     for i in range(min(self.lanes, len(todo)))]):
            attempts.update(lane)

    def _report(self) -> None:
        while self.steps and not self.steps.empty():
            event = self.steps.get()
            # A shape is reported even for rejected proposals. Workers share
            # one set across every restart, elimination round and cleanup.
            if len(event) == 2:
                if event not in self.tried:
                    self.tried.add(event)
                    self.on_count(len(self.tried))
                continue
            n, step, pos, best = event
            attempt = self.attempts[n]
            if attempt.best != best or attempt.step == 0:
                attempt.step, attempt.pos, attempt.best = step, pos, best
                attempt.rank = attempt._see(attempt.city.free(best))
                self.on_step(n, attempt)
