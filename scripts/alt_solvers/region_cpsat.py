"""Experimental: re-solve a LARGE region of the city (about a third) with CP-SAT.

Same boundary rules as district_cpsat.py (everything outside fixed; outside
roads still connected to the Town Hall are the source; outside road pieces that
reached the Town Hall only through the region must be reconnected; new road
tiles only on free cells inside the region), scaled up:

- buildings are grouped into classes (width, length, needs road): two 3x3
  road buildings are interchangeable, so the model picks HOW MANY of a class
  go at each anchor, not which one (removes the permutation symmetry, as
  foeopt/exact_packing.py does for fillers);
- the current region is hinted completely, flow included (a BFS tree from the
  source), so CP-SAT starts from a feasible solution at the current count and
  only has to improve it;
- windows are rectangles covering `frac` of the city's bounding box, placed at
  random (strips or blocks).
"""
from __future__ import annotations

import random
import time
from collections import defaultdict, deque
from dataclasses import replace

from foeopt.model import Footprint, Layout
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


def _components(cells):
    cells = set(cells)
    comp, out = {}, []
    for s in sorted(cells):
        if s in comp:
            continue
        k = len(out)
        out.append({s})
        comp[s] = k
        q = deque([s])
        while q:
            c = q.popleft()
            for dx, dy in _ORTHO:
                n = (c[0] + dx, c[1] + dy)
                if n in cells and n not in comp:
                    comp[n] = k
                    out[k].add(n)
                    q.append(n)
    return comp, out


class RegionCPSAT:
    def __init__(self, layout: Layout, seed: int = 0, frac: float = 0.33,
                 solve_s: float = 90.0, workers: int = 2):
        self.rng = random.Random(seed)
        self.frac, self.solve_s, self.workers = frac, solve_s, workers
        self.region_obj = layout.region
        self.region = layout.region.cells
        xs = [x for x, _ in self.region]
        ys = [y for _, y in self.region]
        self.bbox = (min(xs), min(ys), max(xs), max(ys))
        self.by_id = {b.entity_id: b for b in layout.buildings}
        self.th = layout.townhall
        self.lane = {c: lv for c, lv in layout.roads.items() if lv >= 2}
        self.frozen = {self.th.entity_id} | {
            b.entity_id for b in layout.buildings if b.road_level >= 2 and b.needs_road}
        self.log = []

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

    def window(self):
        bx0, by0, bx1, by1 = self.bbox
        W, H = bx1 - bx0 + 1, by1 - by0 + 1
        area = self.frac * W * H
        shape = self.rng.random()
        if shape < 0.33:                       # vertical strip
            h = H
            w = max(6, int(area / h))
        elif shape < 0.66:                     # horizontal strip
            w = W
            h = max(6, int(area / w))
        else:                                  # block
            w = min(W, max(8, int((area ** 0.5) * self.rng.uniform(0.8, 1.25))))
            h = min(H, max(8, int(area / w)))
        x0 = bx0 + self.rng.randint(0, max(0, W - w))
        y0 = by0 + self.rng.randint(0, max(0, H - h))
        return x0, y0, x0 + w - 1, y0 + h - 1

    def move(self, pos, roads, time_limit=None):
        from ortools.sat.python import cp_model
        x0, y0, x1, y1 = win = self.window()
        D = {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)} & self.region
        info = {"win": win, "cells": len(D)}

        victims = [eid for eid, (x, y) in pos.items() if eid not in self.frozen and all(
            c in D for c in _cells(x, y, self.by_id[eid].footprint.width,
                                   self.by_id[eid].footprint.length))]
        vset = set(victims)
        occ = set()
        for eid, (x, y) in pos.items():
            if eid not in vset:
                b = self.by_id[eid]
                occ.update(_cells(x, y, b.footprint.width, b.footprint.length))
        F = sorted(c for c in D if c not in occ and c not in self.lane)
        Fs = set(F)
        inside_now = {c for c in roads if c in Fs}
        info.update(victims=len(victims), free=len(F), roads_in=len(inside_now))
        if not victims:
            info["status"] = "skip"
            return None, info

        outside = {c: lv for c, lv in roads.items() if c not in Fs}
        comp, comps = _components(outside)
        th_border = set(_border(self.th.footprint.x, self.th.footprint.y,
                                self.th.footprint.width, self.th.footprint.length))
        src = {comp[c] for c in outside if c in th_border}
        stranded = [k for k in range(len(comps)) if k not in src]

        def nbrs(c):
            return [(c[0] + dx, c[1] + dy) for dx, dy in _ORTHO]

        m = cp_model.CpModel()
        rv = {c: m.NewBoolVar("") for c in F}
        classes = defaultdict(list)
        for eid in victims:
            b = self.by_id[eid]
            classes[(b.footprint.width, b.footprint.length, b.needs_road)].append(eid)
        xv, cover = {}, {c: [] for c in F}
        for (w, h, need), ids in classes.items():
            opts = []
            for ax in range(x0, x1 - w + 2):
                for ay in range(y0, y1 - h + 2):
                    cells = _cells(ax, ay, w, h)
                    if not all(c in Fs for c in cells):
                        continue
                    border = _border(ax, ay, w, h)
                    if need and not any(c in outside for c in border):
                        near = [rv[c] for c in border if c in rv]
                        if not near:
                            continue
                        v = m.NewBoolVar("")
                        m.AddBoolOr(near).OnlyEnforceIf(v)
                    else:
                        v = m.NewBoolVar("")
                    xv[(w, h, need), ax, ay] = v
                    opts.append(v)
                    for c in cells:
                        cover[c].append(v)
            if len(opts) < len(ids):
                info["status"] = "skip"
                return None, info
            m.Add(sum(opts) == len(ids))
        for c in F:
            if cover[c]:
                m.Add(sum(cover[c]) + rv[c] <= 1)
        for eid, (x, y) in pos.items():
            b = self.by_id[eid]
            if eid in vset or not b.needs_road or b.road_level >= 2 or b.is_townhall:
                continue
            border = _border(x, y, b.footprint.width, b.footprint.length)
            if any(c in outside for c in border):
                continue
            near = [rv[c] for c in border if c in rv]
            if near:
                m.AddBoolOr(near)

        # flow
        n = len(F) + len(stranded) + 1
        arcs = {}            # (u, v) -> var ; u/v are cells, ("K", k) or "S"
        inflow, outflow = defaultdict(list), defaultdict(list)

        def arc(u, v, guard):
            f = m.NewIntVar(0, n, "")
            for g in guard:
                m.Add(f <= n * g)
            arcs[u, v] = f
            outflow[u].append(f)
            inflow[v].append(f)

        for c in F:
            for nb in nbrs(c):
                if nb in rv:
                    arc(c, nb, (rv[c], rv[nb]))
            ks = {comp[nb] for nb in nbrs(c) if nb in comp}
            if ks & src or c in th_border:
                arc("S", c, (rv[c],))
            for k in ks:
                if k not in src:
                    arc(c, ("K", k), (rv[c],))
                    arc(("K", k), c, (rv[c],))
        for c in F:
            m.Add(sum(inflow[c]) - sum(outflow[c]) == rv[c])
        for k in stranded:
            if not inflow[("K", k)]:
                info["status"] = "skip"
                return None, info
            m.Add(sum(inflow[("K", k)]) - sum(outflow[("K", k)]) == 1)

        # complete hint: current placement, roads, and a BFS-tree flow
        for c, v in rv.items():
            m.AddHint(v, c in inside_now)
        cur_anchor = defaultdict(int)
        for eid in victims:
            b = self.by_id[eid]
            cur_anchor[(b.footprint.width, b.footprint.length, b.needs_road), *pos[eid]] += 1
        for key, v in xv.items():
            m.AddHint(v, cur_anchor.get(key, 0) > 0)
        parent = {"S": None}
        order = ["S"]
        succ = defaultdict(list)
        for (a, b_) in arcs:
            succ[a].append(b_)

        def on(node):
            return node == "S" or (isinstance(node, tuple) and node and node[0] == "K") \
                or node in inside_now

        q = deque(["S"])
        while q:
            u = q.popleft()
            for v in succ[u]:
                if v not in parent and on(v):
                    parent[v] = u
                    order.append(v)
                    q.append(v)
        size = {u: (0 if u == "S" else 1) for u in order}
        for u in reversed(order):
            if parent[u] is not None:
                size[parent[u]] += size[u]
        for (a, b_), f in arcs.items():
            m.AddHint(f, size[b_] if parent.get(b_) == a else 0)
        hint_ok = all(c in parent for c in inside_now) and all(("K", k) in parent for k in stranded)
        info["hint_complete"] = hint_ok

        m.Minimize(sum(rv.values()))
        s = cp_model.CpSolver()
        s.parameters.max_time_in_seconds = time_limit or self.solve_s
        s.parameters.num_search_workers = self.workers
        s.parameters.random_seed = self.rng.randint(0, 10**6)
        t = time.monotonic()
        st = s.Solve(m)
        info["solve_s"] = round(time.monotonic() - t, 1)
        info["status"] = s.StatusName(st)
        if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return None, info
        info["bound"] = s.BestObjectiveBound()
        # assign buildings to chosen anchors, keeping each one in place when possible
        new = dict(pos)
        for key, ids in classes.items():
            chosen = [(ax, ay) for (k, ax, ay), v in xv.items() if k == key and s.Value(v)]
            keep = [e for e in ids if pos[e] in chosen]
            rest_anchors = [a for a in chosen if a not in {pos[e] for e in keep}]
            rest_ids = [e for e in ids if e not in keep]
            for e, a in zip(rest_ids, rest_anchors):
                new[e] = a
        nroads = dict(outside)
        for c, v in rv.items():
            if s.Value(v):
                nroads[c] = 1
        lay = self._make(new, nroads)
        if not is_valid(lay):
            info["status"] = "invalid"
            return None, info
        info["roads_in_new"] = sum(1 for c in rv if s.Value(rv[c]))
        return (new, nroads, lay), info

    def run(self, layout: Layout, budget: float, on_improve=None):
        t0 = time.monotonic()
        pos = {b.entity_id: (b.footprint.x, b.footprint.y) for b in layout.buildings}
        roads = dict(layout.roads)
        best = len(roads)
        while True:
            left = budget - (time.monotonic() - t0)
            if left < 10:
                break
            res, info = self.move(pos, roads, time_limit=min(self.solve_s, left - 5))
            info["t"] = round(time.monotonic() - t0, 1)
            self.log.append(info)
            if res is None:
                continue
            npos, nroads, _ = res
            if len(nroads) <= best:
                if len(nroads) < best:
                    best = len(nroads)
                    if on_improve:
                        on_improve(info["t"], best)
                pos, roads = npos, nroads
        return {"best": best, "layout": self._make(pos, roads), "log": self.log}
