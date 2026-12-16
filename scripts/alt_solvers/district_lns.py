"""Experimental: district re-plan local search, run after CP-SAT as a polish.

A move re-plans one rectangular district and leaves the rest of the city
exactly as it is:

- outside the district: every building, road tile and two-lane tile is fixed;
- inside: the buildings that lie wholly inside are lifted (two-lane buildings
  and the Town Hall never move), the road tiles inside are cleared;
- boundary: the outside roads are split into the part still connected to the
  Town Hall without the district (fixed, seeds the network) and the parts that
  reached the Town Hall only THROUGH the district (they become terminals the
  district must reconnect: the "through-traffic" rule). Roads that came into
  the district from outside are entry points: the new inside network attaches
  to them, never to a cell outside the district;
- re-route: the router may add road tiles only on free cells INSIDE the district
  (plus the existing outside road tiles), so no road can land on a cell that
  is impossible for the rest of the city.

The lifted buildings are put back with the same rule as lns_heuristic.py
(touch the network, cover none of it, sit snugly), then the district is
re-routed and the move accepted by simulated annealing on the city's road count.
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
        out += [(x + i, y - 1), (x + i, y + h)]
    for j in range(h):
        out += [(x - 1, y + j), (x + w, y + j)]
    return out


def _component(seeds, cells):
    seen = set(s for s in seeds if s in cells)
    q = deque(seen)
    while q:
        c = q.popleft()
        for dx, dy in _ORTHO:
            n = (c[0] + dx, c[1] + dy)
            if n in cells and n not in seen:
                seen.add(n)
                q.append(n)
    return seen


def _bfs(free, starts, targets):
    """Cells of a shortest path from `starts` into `targets` through `free`."""
    if starts & targets:
        return set()
    parent = {c: None for c in starts}
    q = deque(starts)
    while q:
        c = q.popleft()
        for dx, dy in _ORTHO:
            n = (c[0] + dx, c[1] + dy)
            if n in parent or n not in free:
                continue
            parent[n] = c
            if n in targets:
                out = {n}
                while parent[n] is not None and parent[n] not in starts:
                    n = parent[n]
                    out.add(n)
                return out
            q.append(n)
    return None


def _dist_map(sources, passable, cap=30):
    dist = {s: 0 for s in sources}
    q = deque(sources)
    while q:
        c = q.popleft()
        if dist[c] >= cap:
            continue
        for dx, dy in _ORTHO:
            n = (c[0] + dx, c[1] + dy)
            if n in passable and n not in dist:
                dist[n] = dist[c] + 1
                q.append(n)
    return dist


class DistrictLNS:
    def __init__(self, layout: Layout, seed: int = 0, t0: float = 1.0,
                 rmin: int = 4, rmax: int = 8, vmax: int = 16):
        self.rng = random.Random(seed)
        self.t0, self.rmin, self.rmax, self.vmax = t0, rmin, rmax, vmax
        self.region_obj = layout.region
        self.region = layout.region.cells
        self.by_id = {b.entity_id: b for b in layout.buildings}
        self.th = layout.townhall
        self.lane = {c: lv for c, lv in layout.roads.items() if lv >= 2}
        self.frozen = {self.th.entity_id} | {
            b.entity_id for b in layout.buildings if b.road_level >= 2 and b.needs_road}
        self.stats = {"moves": 0, "no_window": 0, "no_fit": 0, "no_route": 0, "ok": 0}

    def _make(self, pos, roads) -> Layout:
        bs, th = [], None
        for eid, b in self.by_id.items():
            x, y = pos[eid]
            if (b.footprint.x, b.footprint.y) != (x, y):
                b = replace(b, footprint=Footprint(x, y, b.footprint.width, b.footprint.length))
            bs.append(b)
            if b.is_townhall:
                th = b
        return Layout(self.region_obj, bs, th, dict(roads))

    def move(self, pos, roads):
        self.stats["moves"] += 1
        rng = self.rng
        rc = list(roads)
        if rng.random() < 0.6:
            leaves = [c for c in rc if sum((c[0] + dx, c[1] + dy) in roads
                                           for dx, dy in _ORTHO) <= 1]
            rc = leaves or rc
        cx, cy = rng.choice(rc)
        r = rng.randint(self.rmin, self.rmax)
        x0, y0, x1, y1 = cx - r, cy - r, cx + r, cy + r
        district = {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)} & self.region

        # lift buildings wholly inside; partly-inside ones stay as obstacles
        victims = []
        for eid, (x, y) in pos.items():
            if eid in self.frozen:
                continue
            b = self.by_id[eid]
            if all(c in district for c in _cells(x, y, b.footprint.width, b.footprint.length)):
                victims.append(eid)
        if len(victims) < 2 or len(victims) > self.vmax:
            self.stats["no_window"] += 1
            return None
        vset = set(victims)
        occ = set()
        for eid, (x, y) in pos.items():
            if eid not in vset:
                b = self.by_id[eid]
                occ.update(_cells(x, y, b.footprint.width, b.footprint.length))

        # boundary: outside roads, split by whether they still reach the TH
        outside = {c: lv for c, lv in roads.items() if c not in district or c in self.lane}
        th_border = set(_border(self.th.footprint.x, self.th.footprint.y,
                                self.th.footprint.width, self.th.footprint.length))
        connected = _component([c for c in outside if c in th_border], set(outside))
        entries = {c for c in outside
                   if any((c[0] + dx, c[1] + dy) in district for dx, dy in _ORTHO)}
        # cells inside the district a new building may use (no lane tile)
        free_in = {c for c in district if c not in occ and c not in self.lane}

        fixed = {c: outside[c] for c in connected} | self.lane
        # the roads the remaining buildings need, routed inside the district only
        rest = self._make(pos, {})
        rest.buildings = [b for b in rest.buildings if b.entity_id not in vset]
        try:
            need = route(rest, free=free_in | set(outside), fixed=fixed)
        except RouteError:
            self.stats["no_route"] += 1
            return None
        # re-place the lifted buildings against that network
        net = set(need)
        new = dict(pos)
        order = sorted(victims, key=lambda e: (-(self.by_id[e].footprint.width
                                                 * self.by_id[e].footprint.length),
                                                rng.random()))
        placed_cells = set()
        for eid in order:
            b = self.by_id[eid]
            w, h = b.footprint.width, b.footprint.length
            best = best_s = None
            dist = None
            for ax in range(x0, x1 - w + 2):
                for ay in range(y0, y1 - h + 2):
                    cells = _cells(ax, ay, w, h)
                    if any(c not in free_in or c in placed_cells for c in cells):
                        continue
                    cover = sum(c in net for c in cells)
                    border = _border(ax, ay, w, h)
                    snug = sum(1 for c in border
                               if c not in self.region or c in occ or c in placed_cells)
                    touch = sum(1 for c in border if c in net)
                    s = 6.0 * cover - 0.5 * snug
                    if b.needs_road:
                        if not touch:
                            if dist is None:
                                dist = _dist_map([c for c in net if c in entries or c in district],
                                                 free_in - placed_cells)
                            s += 3.0 * min((dist.get(c, 60) for c in border), default=60)
                    else:
                        s += 1.0 * touch
                    s += rng.random() * 0.8
                    if best_s is None or s < best_s:
                        best, best_s = (ax, ay), s
            if best is None:
                self.stats["no_fit"] += 1
                return None
            new[eid] = best
            bc = _cells(best[0], best[1], w, h)
            placed_cells.update(bc)
            net -= set(bc)
            if b.needs_road:
                border = set(_border(best[0], best[1], w, h))
                if not border & net:
                    path = _bfs(free_in - placed_cells, net, border)
                    if path is None:
                        self.stats["no_fit"] += 1
                        return None
                    net |= path

        # route: seed with the TH-connected outside roads; new tiles only on
        # free district cells or existing outside road tiles (entries/through)
        lay = self._make(new, {})
        cand = (free_in - placed_cells) | set(outside)
        try:
            rd = route(lay, free=cand, fixed=fixed)
        except RouteError:
            self.stats["no_route"] += 1
            return None
        # keep the outside roads that the fixed seed did not need only if used
        lay.roads = rd
        if not is_valid(lay):
            self.stats["no_route"] += 1
            return None
        self.stats["ok"] += 1
        return new, rd, lay

    def run(self, layout: Layout, budget: float, on_improve=None):
        t0 = time.monotonic()
        pos = {b.entity_id: (b.footprint.x, b.footprint.y) for b in layout.buildings}
        roads = dict(layout.roads)
        cur = best = len(roads)
        best_pos, best_roads = pos, roads
        it = 0
        while time.monotonic() - t0 < budget:
            it += 1
            frac = (time.monotonic() - t0) / budget
            temp = max(0.05, self.t0 * (1 - frac))
            res = self.move(pos, roads)
            if res is None:
                continue
            npos, nroads, _ = res
            d = len(nroads) - cur
            if d <= 0 or self.rng.random() < math.exp(-d / temp):
                pos, roads, cur = npos, nroads, len(nroads)
                if cur < best:
                    best, best_pos, best_roads = cur, pos, roads
                    if on_improve:
                        on_improve(round(time.monotonic() - t0, 1), best)
            if it % 300 == 0 and cur > best + 2:
                pos, roads, cur = best_pos, best_roads, best
        return {"best": best, "layout": self._make(best_pos, best_roads),
                "iters": it, "stats": self.stats}
