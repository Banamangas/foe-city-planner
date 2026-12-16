"""Experimental: ruin-and-recreate local search for the road count (no CP-SAT).

Built on the existing annealing loop (foeopt/anneal.py): same objective (the
greedy Steiner router's road count, foeopt.router.route), same SA acceptance,
but a much larger move than "move one building / swap two":

- ruin: pick a window (6..14 cells) centred on a road cell, biased to road
  leaves and thin spurs, and lift the buildings that sit in it (3..14 of them);
- recreate: put them back largest first, each at the position that touches the
  road network the remaining buildings need (road-needing ones), covers none of
  it, and sits snugly against walls and other buildings; a road-needing
  building that cannot touch the network is wired to it by the shortest path,
  which later insertions then see;
- re-route the whole city and accept by the SA rule on the road count.

Two-lane (level-2) buildings and their 2-lane tiles stay where they are: the
lane tiles are passed to route() as `fixed`, so every accepted layout keeps
the two-lane rule. Chains are not modelled (the rebuilt cities have none).

Not wired into the app: scripts/alt_solvers/bench_alt.py calls it.
"""
from __future__ import annotations

import math
import random
import time
from collections import deque
from dataclasses import replace

from foeopt.model import Footprint, Layout
from foeopt.router import RouteError, route
from foeopt.validate import is_valid

_ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))


def _cells(x, y, w, h):
    return [(x + i, y + j) for i in range(w) for j in range(h)]


def _border(x, y, w, h):
    out = []
    for i in range(w):
        out.append((x + i, y - 1))
        out.append((x + i, y + h))
    for j in range(h):
        out.append((x - 1, y + j))
        out.append((x + w, y + j))
    return out


def _dist_map(sources, passable, cap=40):
    dist = {s: 0 for s in sources}
    q = deque(sources)
    while q:
        c = q.popleft()
        d = dist[c]
        if d >= cap:
            continue
        for dx, dy in _ORTHO:
            n = (c[0] + dx, c[1] + dy)
            if n in passable and n not in dist:
                dist[n] = d + 1
                q.append(n)
    return dist


def _bfs_path(free, starts, targets):
    if starts & targets:
        return []
    parent = {s: None for s in starts}
    q = deque(starts)
    while q:
        c = q.popleft()
        for dx, dy in _ORTHO:
            n = (c[0] + dx, c[1] + dy)
            if n in parent or n not in free:
                continue
            parent[n] = c
            if n in targets:
                path = [n]
                while parent[path[-1]] is not None and parent[path[-1]] not in starts:
                    path.append(parent[path[-1]])
                return path
            q.append(n)
    return None


class LNS:
    def __init__(self, layout: Layout, seed: int = 0, t0: float = 1.5,
                 rmin: int = 3, rmax: int = 7, vmax: int = 14):
        self.t0, self.rmin, self.rmax, self.vmax = t0, rmin, rmax, vmax
        self.rng = random.Random(seed)
        self.region_obj = layout.region
        self.region = layout.region.cells
        self.th = layout.townhall
        self.by_id = {b.entity_id: b for b in layout.buildings}
        # two-lane tiles of the start layout: fixed, with the buildings they serve
        self.lane = {c: lv for c, lv in layout.roads.items() if lv >= 2}
        self.frozen = {self.th.entity_id} | {
            b.entity_id for b in layout.buildings if b.road_level >= 2 and b.needs_road}
        self.pos = {b.entity_id: (b.footprint.x, b.footprint.y) for b in layout.buildings}
        self.layout = layout

    # ---------------------------------------------------------------- helpers
    def _make(self, pos) -> Layout:
        bs = []
        th = None
        for eid, b in self.by_id.items():
            x, y = pos[eid]
            if (b.footprint.x, b.footprint.y) != (x, y):
                b = replace(b, footprint=Footprint(x, y, b.footprint.width, b.footprint.length))
            bs.append(b)
            if b.is_townhall:
                th = b
        return Layout(self.region_obj, bs, th, {})

    def _route(self, lay: Layout):
        try:
            r = route(lay, fixed=dict(self.lane) if self.lane else None)
        except RouteError:
            return None
        lay.roads = r
        return r if is_valid(lay) else None

    # ---------------------------------------------------------------- the move
    def _pick_window(self, roads):
        rc = list(roads)
        if not rc:
            return None
        if self.rng.random() < 0.5:
            leaves = [c for c in rc if sum((c[0] + dx, c[1] + dy) in roads
                                           for dx, dy in _ORTHO) <= 1]
            if leaves:
                rc = leaves
        cx, cy = self.rng.choice(rc)
        r = self.rng.randint(self.rmin, self.rmax)
        return cx - r, cy - r, cx + r, cy + r

    def ruin_recreate(self, pos, roads):
        win = self._pick_window(roads)
        if win is None:
            return None
        x0, y0, x1, y1 = win
        victims = []
        for eid, (x, y) in pos.items():
            if eid in self.frozen:
                continue
            b = self.by_id[eid]
            w, h = b.footprint.width, b.footprint.length
            if x <= x1 and x + w - 1 >= x0 and y <= y1 and y + h - 1 >= y0:
                victims.append(eid)
        if len(victims) < 2:
            return None
        if len(victims) > self.vmax:
            victims = self.rng.sample(victims, self.vmax)
        vset = set(victims)

        new = dict(pos)
        occ = {}
        for eid, (x, y) in pos.items():
            if eid in vset:
                continue
            b = self.by_id[eid]
            for c in _cells(x, y, b.footprint.width, b.footprint.length):
                occ[c] = eid
        # road network the remaining buildings need
        rest = self._make({**pos, **{v: (-999, -999 - i) for i, v in enumerate(victims)}})
        rest.buildings = [b for b in rest.buildings if b.entity_id not in vset]
        try:
            net = set(route(rest, fixed=dict(self.lane) if self.lane else None))
        except RouteError:
            return None
        net |= set(self.lane)

        # candidate anchors: the window grown by a margin
        m = 4
        free = {c for c in self.region if c not in occ}
        order = sorted(victims, key=lambda e: (-(self.by_id[e].footprint.width
                                                 * self.by_id[e].footprint.length),
                                                self.rng.random()))
        for eid in order:
            b = self.by_id[eid]
            w, h = b.footprint.width, b.footprint.length
            best, best_s = None, None
            dist = None
            for ax in range(x0 - m - w + 1, x1 + m + 1):
                for ay in range(y0 - m - h + 1, y1 + m + 1):
                    cells = _cells(ax, ay, w, h)
                    if any(c not in free for c in cells):
                        continue
                    cover = sum(c in net for c in cells)
                    border = _border(ax, ay, w, h)
                    snug = sum(1 for c in border if c not in free or c in occ)
                    touch = sum(1 for c in border if c in net)
                    s = 6.0 * cover - 0.5 * snug
                    if b.needs_road:
                        if not touch:
                            if dist is None:
                                dist = _dist_map(list(net), free - net)
                            d = min((dist.get(c, 99) for c in border), default=99)
                            s += 3.0 * d
                    else:
                        s += 1.0 * touch
                    s += self.rng.random() * 0.8
                    if best_s is None or s < best_s:
                        best, best_s = (ax, ay), s
            if best is None:
                return None
            new[eid] = best
            cells = _cells(best[0], best[1], w, h)
            for c in cells:
                occ[c] = eid
                free.discard(c)
            net -= set(cells)
            if b.needs_road:
                border = set(_border(best[0], best[1], w, h))
                if not border & net:
                    path = _bfs_path(free, net, border & free)
                    if path is None:
                        return None
                    net |= set(path)
        lay = self._make(new)
        r = self._route(lay)
        if r is None:
            return None
        return new, r, lay

    def swap(self, pos):
        movable = [e for e in pos if e not in self.frozen]
        by_size = {}
        for e in movable:
            b = self.by_id[e]
            by_size.setdefault((b.footprint.width, b.footprint.length), []).append(e)
        groups = [g for g in by_size.values() if len(g) >= 2]
        if not groups:
            return None
        a, c = self.rng.sample(self.rng.choice(groups), 2)
        if self.by_id[a].needs_road == self.by_id[c].needs_road:
            return None
        new = dict(pos)
        new[a], new[c] = pos[c], pos[a]
        lay = self._make(new)
        r = self._route(lay)
        return None if r is None else (new, r, lay)

    # ---------------------------------------------------------------- loop
    def run(self, budget: float, on_improve=None):
        t0 = time.monotonic()
        lay0 = self._make(self.pos)
        r0 = self._route(lay0)
        if r0 is None:
            return None
        cur_pos, cur, cur_roads = self.pos, len(r0), r0
        best_pos, best, best_lay = cur_pos, cur, lay0
        if on_improve:
            on_improve(0.0, best)
        temp, t_end = self.t0, t0 + budget
        it = acc = 0
        while time.monotonic() < t_end:
            it += 1
            frac = (time.monotonic() - t0) / budget
            temp = max(0.05, self.t0 * (1 - frac))
            res = (self.swap(cur_pos) if self.rng.random() < 0.15
                   else self.ruin_recreate(cur_pos, set(cur_roads)))
            if res is None:
                continue
            new_pos, roads, lay = res
            d = len(roads) - cur
            if d <= 0 or self.rng.random() < math.exp(-d / temp):
                cur_pos, cur, cur_roads = new_pos, len(roads), roads
                acc += 1
                if cur < best:
                    best_pos, best, best_lay = cur_pos, cur, lay
                    if on_improve:
                        on_improve(round(time.monotonic() - t0, 1), best)
            # restart from the best now and then (keeps the walk near good regions)
            if it % 400 == 0 and cur > best + 3:
                cur_pos, cur = best_pos, best
                cur_roads = best_lay.roads
        return {"best": best, "layout": best_lay, "iters": it, "accepted": acc}
