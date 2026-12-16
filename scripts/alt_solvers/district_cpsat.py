"""Experimental: re-plan one district exactly with a small CP-SAT model.

Same boundary rules as district_lns.py, but the lifted buildings AND the
district's roads are chosen together by CP-SAT instead of a greedy rule:

- outside the district every building, road tile and two-lane tile is fixed;
- the outside road tiles still connected to the Town Hall without the district
  form one source node S; each outside road component that reached the Town
  Hall only THROUGH the district is a node K with demand 1 (through-traffic:
  the district must reconnect it);
- variables: one placement boolean per (lifted building, anchor) whose
  footprint lies on free district cells, one road boolean per free district
  cell; a cell holds at most one of them;
- every road-needing building must touch a chosen road cell or an outside road
  tile (lifted ones per placement; fixed ones only if the district held their
  only road);
- single-commodity flow from S through chosen cells to every chosen cell and
  every K node keeps the network connected to the Town Hall;
- minimize the number of chosen road cells, hinted with the current district.

The move is a large-neighbourhood search step: the district is solved for a
few seconds, the result is accepted if it has no more roads than before.
"""
from __future__ import annotations

import random
import time
from collections import deque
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
    for s in cells:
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


class DistrictCPSAT:
    def __init__(self, layout: Layout, seed: int = 0, rmin: int = 4, rmax: int = 7,
                 vmax: int = 18, solve_s: float = 4.0, workers: int = 2):
        self.rng = random.Random(seed)
        self.seed = seed
        self.rmin, self.rmax, self.vmax = rmin, rmax, vmax
        self.solve_s, self.workers = solve_s, workers
        self.region_obj = layout.region
        self.region = layout.region.cells
        self.by_id = {b.entity_id: b for b in layout.buildings}
        self.th = layout.townhall
        self.lane = {c: lv for c, lv in layout.roads.items() if lv >= 2}
        self.frozen = {self.th.entity_id} | {
            b.entity_id for b in layout.buildings if b.road_level >= 2 and b.needs_road}
        self.stats = {"moves": 0, "skip": 0, "infeasible": 0, "unknown": 0,
                      "better": 0, "equal": 0, "invalid": 0, "optimal": 0, "solve_s": 0.0}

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
        from ortools.sat.python import cp_model
        self.stats["moves"] += 1
        rng = self.rng
        rc = sorted(roads)
        if rng.random() < 0.6:
            leaves = [c for c in rc if sum((c[0] + dx, c[1] + dy) in roads
                                           for dx, dy in _ORTHO) <= 1]
            rc = leaves or rc
        cx, cy = rng.choice(rc)
        r = rng.randint(self.rmin, self.rmax)
        x0, y0, x1, y1 = cx - r, cy - r, cx + r, cy + r
        D = {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)} & self.region

        victims = []
        for eid, (x, y) in pos.items():
            b = self.by_id[eid]
            if eid not in self.frozen and all(
                    c in D for c in _cells(x, y, b.footprint.width, b.footprint.length)):
                victims.append(eid)
        if not victims or len(victims) > self.vmax:
            self.stats["skip"] += 1
            return None
        vset = set(victims)
        occ = set()
        for eid, (x, y) in pos.items():
            if eid not in vset:
                b = self.by_id[eid]
                occ.update(_cells(x, y, b.footprint.width, b.footprint.length))
        F = sorted(c for c in D if c not in occ and c not in self.lane)
        Fs = set(F)
        inside_now = {c for c in roads if c in Fs}

        # outside roads: TH-connected part (source) and stranded parts (demand)
        outside = {c: lv for c, lv in roads.items() if c not in Fs}
        comp, comps = _components(outside)
        th_border = set(_border(self.th.footprint.x, self.th.footprint.y,
                                self.th.footprint.width, self.th.footprint.length))
        src = {comp[c] for c in outside if c in th_border}
        th_roots_in = [c for c in F if c in th_border]
        stranded = [k for k in range(len(comps)) if k not in src]

        def adj_comps(c):
            return {comp[n] for n in ((c[0] + dx, c[1] + dy) for dx, dy in _ORTHO)
                    if n in comp}

        m = cp_model.CpModel()
        rv = {c: m.NewBoolVar("") for c in F}
        # placements
        xv, cover = {}, {c: [] for c in F}
        for eid in victims:
            b = self.by_id[eid]
            w, h = b.footprint.width, b.footprint.length
            opts = []
            for ax in range(x0, x1 - w + 2):
                for ay in range(y0, y1 - h + 2):
                    cells = _cells(ax, ay, w, h)
                    if all(c in Fs for c in cells):
                        v = m.NewBoolVar("")
                        xv[eid, ax, ay] = v
                        opts.append((ax, ay, v))
                        for c in cells:
                            cover[c].append(v)
                        if b.needs_road:
                            border = _border(ax, ay, w, h)
                            if not any(c in outside for c in border):
                                near = [rv[c] for c in border if c in rv]
                                if not near:
                                    m.Add(v == 0)
                                else:
                                    m.AddBoolOr(near).OnlyEnforceIf(v)
            if not opts:
                self.stats["skip"] += 1
                return None
            m.AddExactlyOne(v for _, _, v in opts)
        for c in F:
            m.Add(sum(cover[c]) + rv[c] <= 1)
        # fixed road-needing buildings that relied on district roads only
        for eid, (x, y) in pos.items():
            b = self.by_id[eid]
            if eid in vset or not b.needs_road or b.road_level >= 2 or b.is_townhall:
                continue
            border = _border(x, y, b.footprint.width, b.footprint.length)
            if any(c in outside for c in border):
                continue
            near = [rv[c] for c in border if c in rv]
            if not near:
                if any(c in D for c in border):
                    self.stats["skip"] += 1
                    return None
                continue
            m.AddBoolOr(near)

        # flow: S -> chosen cells and stranded components
        n = len(F) + len(stranded) + 1
        inflow = {c: [] for c in F}
        outflow = {c: [] for c in F}
        kin = {k: [] for k in stranded}
        kout = {k: [] for k in stranded}
        for c in F:
            for dx, dy in _ORTHO:
                nb = (c[0] + dx, c[1] + dy)
                if nb in rv:
                    f = m.NewIntVar(0, n, "")
                    m.Add(f <= n * rv[c])
                    m.Add(f <= n * rv[nb])
                    outflow[c].append(f)
                    inflow[nb].append(f)
            ks = adj_comps(c)
            if ks & src or c in th_roots_in:
                f = m.NewIntVar(0, n, "")
                m.Add(f <= n * rv[c])
                inflow[c].append(f)
            for k in ks:
                if k in kin:
                    a = m.NewIntVar(0, n, "")      # cell -> component
                    m.Add(a <= n * rv[c])
                    outflow[c].append(a)
                    kin[k].append(a)
                    bk = m.NewIntVar(0, n, "")     # component -> cell (relay)
                    m.Add(bk <= n * rv[c])
                    inflow[c].append(bk)
                    kout[k].append(bk)
        for c in F:
            m.Add(sum(inflow[c]) - sum(outflow[c]) == rv[c])
        for k in stranded:
            if not kin[k]:
                self.stats["skip"] += 1   # stranded and not adjacent to the district
                return None
            m.Add(sum(kin[k]) - sum(kout[k]) == 1)

        # hint the current district
        for c, v in rv.items():
            m.AddHint(v, c in inside_now)
        for (eid, ax, ay), v in xv.items():
            m.AddHint(v, pos[eid] == (ax, ay))
        m.Minimize(sum(rv.values()))
        s = cp_model.CpSolver()
        s.parameters.max_time_in_seconds = self.solve_s
        s.parameters.num_search_workers = self.workers
        s.parameters.random_seed = rng.randint(0, 10**6)
        t = time.monotonic()
        st = s.Solve(m)
        self.stats["solve_s"] += time.monotonic() - t
        if st == cp_model.INFEASIBLE:
            self.stats["infeasible"] += 1
            return None
        if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            self.stats["unknown"] += 1
            return None
        if st == cp_model.OPTIMAL:
            self.stats["optimal"] += 1
        new = dict(pos)
        for (eid, ax, ay), v in xv.items():
            if s.Value(v):
                new[eid] = (ax, ay)
        nroads = dict(outside)
        for c, v in rv.items():
            if s.Value(v):
                nroads[c] = 1
        lay = self._make(new, nroads)
        if not is_valid(lay):
            self.stats["invalid"] += 1
            return None
        return new, nroads, lay

    def run(self, layout: Layout, budget: float, on_improve=None):
        t0 = time.monotonic()
        pos = {b.entity_id: (b.footprint.x, b.footprint.y) for b in layout.buildings}
        roads = dict(layout.roads)
        best = len(roads)
        while time.monotonic() - t0 < budget - 0.5:
            self.solve_s_now = min(self.solve_s, budget - (time.monotonic() - t0))
            res = self.move(pos, roads)
            if res is None:
                continue
            npos, nroads, _ = res
            if len(nroads) < best:
                self.stats["better"] += 1
                best = len(nroads)
                if on_improve:
                    on_improve(round(time.monotonic() - t0, 1), best)
            elif len(nroads) == best:
                self.stats["equal"] += 1
            else:
                continue
            pos, roads = npos, nroads
        self.stats["solve_s"] = round(self.stats["solve_s"], 1)
        return {"best": best, "layout": self._make(pos, roads), "stats": self.stats}
