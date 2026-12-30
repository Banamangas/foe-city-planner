"""Full-lane road networks for big, nearly full cities.

The walk's networks hang off one side of the town hall with branches of random
length. Big cities full of 2x3 and 3x3 road buildings are built differently by
their players: straight lanes two building rows apart across the whole city,
joined by short links. On a 99%-full player city (269 road buildings) the walk drew
80 networks in 300 s and none could hold the buildings; these networks held all
269 on 13 of 40 draws, each proven in under a second (2026-12-20).

A network here:
  * lanes every `pitch` rows (pitch = 2 x the most common depth + 1, per
    direction, since buildings never rotate) at a random offset, across every
    run of the region, lanes on the region's edge dropped;
  * each lane end cut back by a random 0-6 tiles (7-tall landmarks only fit
    where a lane stops early);
  * the town hall anywhere it touches a lane, possibly sitting on one;
  * lane pieces joined to the town hall by straight links in one column.

Each network then goes through: the relaxed fit check without decorations
(fast), the same check with decorations counted rather than all-or-nothing,
hinted from the first (the all-or-nothing version times out on these cities),
the usual objective, validate() and the legality check.
"""
from __future__ import annotations

import collections
import multiprocessing
import random
import time

from foeopt.chains import expand
from foeopt.model import Footprint

Cell = tuple[int, int]
TRIMS = (0, 0, 1, 2, 3, 5, 6)
SCREEN_S = 5.0          # relaxed check without decorations (decides in ~0.3-2 s)
SHRINK_S = 8.0          # objective without decorations (frees road tiles); see try_network
FILL_S = 30.0           # decorations counted, hinted
OBJECTIVE_S = 20.0      # final objective with decorations
LANE_CITY_SHARE = 0.9   # share of one-lane road buildings no bigger than 3x3 ...
LANE_CITY_MIN = 150     # ... and how many one-lane road buildings, to start with full lanes
START_SHARE = 0.5       # share of the box full lanes get at the start of such a city
NO_FIT_GIVE_UP = 24     # screened networks with no fit before the phase gives up


def _t(c: Cell, horiz: bool) -> Cell:
    """Work in (along-lane, across-lane) coordinates."""
    return c if horiz else (c[1], c[0])


def directions(consumers) -> list[tuple[bool, int]]:
    """[(horizontal, pitch)] worth drawing, best first. Buildings never rotate,
    so a building's depth from a horizontal lane is its length and its frontage
    its width (the other way round for vertical lanes). The direction with the
    least total frontage needs the least road; the other one is kept only when
    it is within 10%."""
    one = [b for b in consumers if b.road_level < 2] or list(consumers)
    if not one:
        return []
    out = []
    for horiz in (True, False):
        depth = [b.footprint.length if horiz else b.footprint.width for b in one]
        front = sum(b.footprint.width if horiz else b.footprint.length for b in one)
        d = collections.Counter(depth).most_common(1)[0][0]
        out.append((front, horiz, 2 * d + 1))
    out.sort()
    best = out[0][0]
    return [(h, p) for f, h, p in out if f <= best * 1.1]


def _components(roads: set[Cell]) -> list[set[Cell]]:
    seen: set[Cell] = set()
    comps = []
    for s in roads:
        if s in seen:
            continue
        comp = {s}
        stack = [s]
        seen.add(s)
        while stack:
            c = stack.pop()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (c[0] + dx, c[1] + dy)
                if n in roads and n not in seen:
                    seen.add(n)
                    comp.add(n)
                    stack.append(n)
        comps.append(comp)
    return comps


def _bfs_path(region, blocked, srcs, dsts):
    dsts = set(dsts)
    prev = {s: None for s in srcs}
    q = collections.deque(srcs)
    while q:
        c = q.popleft()
        if c in dsts:
            path = []
            while prev[c] is not None:
                path.append(c)
                c = prev[c]
            return path
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (c[0] + dx, c[1] + dy)
            if n in region and n not in blocked and n not in prev:
                prev[n] = c
                q.append(n)
    return None


def _town_hall_choices(anchors: list[Footprint], lanes: set[Cell], horiz: bool,
                       pitch: int) -> list[Footprint]:
    """Touch a lane and cover at most one lane row, in original anchor order."""
    # Transform the lanes once, leaving the cached footprints in city coordinates.
    # A border never intersects its own footprint, so removing covered cells from
    # the lanes before checking contact would make no difference.
    xy = lanes if horiz else {(r, a) for a, r in lanes}
    across = 1 if horiz else 0
    choices = []
    for th in anchors:
        if th.border_cells().isdisjoint(xy):
            continue
        # Two distinct lane rows are at least pitch cells apart.
        if (th.length if horiz else th.width) > pitch:
            if len({c[across] for c in th.cells() & xy}) > 1:
                continue
        choices.append(th)
    return choices


def make_network(region: set[Cell], th_anchors: list[Footprint], horiz: bool, pitch: int,
                 phase: int, link_frac: float, rng: random.Random, trims=TRIMS):
    """One full-lane network as a roads_first.Pattern, or None."""
    from foeopt.roads_first import Pattern
    reg = {_t(c, horiz) for c in region}
    a0 = min(a for a, _ in reg)
    a1 = max(a for a, _ in reg)
    r0 = min(r for _, r in reg)
    r1 = max(r for _, r in reg)
    lanes: set[Cell] = set()
    for r in range(r0, r1 + 1):
        if (r - phase) % pitch:
            continue
        run: list[Cell] = []
        for a in range(a0, a1 + 2):
            c = (a, r)
            # a lane cell needs region on both sides: edge lanes serve one row only
            if c in reg and (a, r - 1) in reg and (a, r + 1) in reg:
                run.append(c)
                continue
            if run:
                lo, hi = rng.choice(trims), rng.choice(trims)
                if len(run) > lo + hi:
                    piece = run[lo:len(run) - hi]
                    if len(piece) >= 3:
                        lanes |= set(piece)
            run = []
    if not lanes:
        return None
    ok = _town_hall_choices(th_anchors, lanes, horiz, pitch)
    if not ok:
        return None
    th = rng.choice(ok)
    th_t = {_t(c, horiz) for c in th.cells()}
    th_b = {_t(c, horiz) for c in th.border_cells()}
    roads = set(lanes) - th_t
    col = a0 + int(round(link_frac * (a1 - a0)))
    offsets = sorted(range(-(a1 - a0), a1 - a0 + 1), key=abs)[:60]
    for _ in range(400):
        comps = _components(roads)
        main = set().union(*[c for c in comps if c & th_b])
        others = [c for c in comps if not (c & th_b)]
        if not others:
            break
        best = None
        for oc in others:
            for da in offsets:
                for (a, r) in (c for c in oc if c[0] == col + da):
                    for step in (1, -1):
                        path, rr = [], r + step
                        while ((a, rr) in reg and (a, rr) not in th_t and (a, rr) not in roads
                               and abs(rr - r) <= pitch):
                            path.append((a, rr))
                            rr += step
                        hit = (a, rr) in main or ((a, rr) in th_t and path)
                        if hit and (best is None or len(path) < len(best)):
                            best = path
                if best is not None:
                    break
            if best is not None:
                break
        if best is None:
            srcs = list(main) or [c for c in th_b if c in reg]
            tgt = set().union(*others)
            p = _bfs_path(reg, th_t | (roads - tgt - set(srcs)), srcs, tgt)
            if p is None:
                return None
            best = [c for c in p if c not in tgt]
        roads |= set(best)
    else:
        return None
    if any(not (c & th_b) for c in _components(roads)):
        return None
    out = frozenset(_t(c, horiz) for c in roads)
    return Pattern(th=th, roads=out, params={
        "th": (th.x, th.y), "family": "full_lanes", "horizontal": horiz, "pitch": pitch,
        "phase": phase, "k": len(out)})


def lane_city(layout) -> bool:
    """A big city of small road buildings with one clear lane direction: the
    kind its players build as straight lanes. Measured on player cities (5-min
    runs, 4 cores, from scratch): starting with full lanes helped such a city
    (213 -> 203 roads) and is the only way the 269- and 390-building ones get a
    layout at all, but cost FR24 (79% small: 215 -> 228) and fr9 (81%: lost its
    layout), where the walk's own networks do better. Other cities get full
    lanes only as a fallback, when the walk finds nothing."""
    one = [b for b in layout.road_needing() if b.road_level < 2]
    small = [b for b in one if max(b.footprint.width, b.footprint.length) <= 3]
    return (len(one) >= LANE_CITY_MIN and len(small) >= LANE_CITY_SHARE * len(one)
            and len(directions(layout.road_needing())) == 1)


def generate(layout, n: int, rng: random.Random) -> list:
    """Up to `n` distinct full-lane networks."""
    from foeopt.roads_first import th_anchor_candidates
    region = set(layout.region.cells)
    dirs = directions(layout.road_needing())
    if not dirs or layout.townhall is None:
        return []
    th = layout.townhall.footprint
    anchors = th_anchor_candidates(region, th.width, th.length, mode="full")
    out, seen = [], set()
    tries = 0
    while len(out) < n and tries < n * 20:
        tries += 1
        horiz, pitch = rng.choice(dirs)
        p = make_network(region, anchors, horiz, pitch, rng.randrange(pitch), rng.random(), rng)
        if p is None or p.roads in seen:
            continue
        seen.add(p.roads)
        out.append(p)
    return out


def _decorations(layout):
    return [b for b in layout.buildings if not b.needs_road and not b.is_townhall]


def _counted(pat, region, consumers, fillers, hint, limit: float, threads: int):
    """Place as many road buildings + `fillers` as possible (each class's count
    relaxed to "at most", as in the relaxed probe), hinted from `hint`
    positions. Returns (status, placed, total, positions if all placed)."""
    from ortools.sat.python import cp_model
    from foeopt import roads_first as rf
    m = cp_model.CpModel()
    built = rf._position_model(pat, region, consumers, m=m, fillers=fillers or None)
    if built is None:
        return "NO_ANCHOR", None, None, None
    m, lits, classes = built
    total = rf._relax_counts(m, lits, classes)
    if total is None:
        return "NO_RELAX", None, None, None
    if hint:
        used = {tuple(v) for v in hint.values()}
        for key, lrow in lits.items():
            for (x, y), v in lrow:
                m.AddHint(v, (x, y, key[0], key[1]) in used)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = threads
    solver.parameters.max_time_in_seconds = max(0.5, limit)

    class _Stop(cp_model.CpSolverSolutionCallback):
        def on_solution_callback(self):
            if self.ObjectiveValue() >= total:
                self.StopSearch()
    with rf._cancellable(solver):
        st = solver.Solve(m, _Stop())
    ok = st in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    placed = int(solver.ObjectiveValue()) if ok else None
    if ok and placed >= total:
        return "SAT", placed, total, rf._position_solution(solver, lits, classes)
    return ("UNSAT" if st in (cp_model.OPTIMAL, cp_model.INFEASIBLE) else "UNKNOWN"), placed, total, None


def try_network(layout, pat, threads: int, end: float) -> dict:
    """Fit check, decorations, objective, validate, legality for one network.
    `end` is a time.time() deadline (shared by worker processes).

    Fit check: road buildings only, counted. Then the objective shrinks the
    network, and the decorations go in (counted, hinted) on the shrunk one: on
    the full network they missed by 1-2 on most networks of that city.

    The shrink is kept short on purpose (SHRINK_S). Measured on a 99%-full
    player city (same networks, 2 threads): decorations then fit on 11 of 38
    networks after an 8 s shrink, 1 of 17 after 30 s, 4 of 21 after 3 s. A long
    shrink packs the road buildings around the fewest roads, which leaves no
    room for the big decorations and 7-tall landmarks; most misses are proven
    (not timeouts), so more time on the decoration step does not help."""
    from foeopt import roads_first as rf
    from foeopt.legality import check
    region = set(layout.region.cells)
    consumers = layout.road_needing()
    row = {"k": len(pat.roads), "params": pat.params}
    left = end - time.time()
    if left < 1:
        row["status"] = "TIME"
        return row
    fillers = _decorations(layout)
    st, placed, total, pos = _counted(pat, region, consumers, [], None,
                                      min(SCREEN_S, left), threads)
    row.update(status=st, placed=placed, total=total)
    if pos is None:
        return row
    odiag: dict = {}
    if fillers:
        # Shrink the network first (the objective without decorations): the road
        # tiles it drops become room for the decorations, which then go in counted,
        # on the shrunk network, hinted from the road buildings' placement.
        lim = min(SHRINK_S, end - time.time() - 2)
        wit = None
        if lim > 2:
            d0: dict = {}
            o = rf.minimize_needed(pat, region, consumers, pos, limit=lim, workers=threads,
                                   diag=d0, model="position")
            if o is not None and d0.get("witness"):
                pos, wit = o, d0["witness"]
        if wit:
            pat = rf.Pattern(th=pat.th, roads=frozenset(wit), params=pat.params)
            row["shrunk_k"] = len(wit)
        st, placed, total, full = _counted(pat, region, consumers, fillers, pos,
                                           min(FILL_S, end - time.time()), threads)
        row["decorations"] = (placed, total)
        if full is None:
            row["status"] = "DECOR_FAIL"
            return row
        pos = full
    lim = min(OBJECTIVE_S, end - time.time() - 2)
    if lim > 2:
        opos = rf.minimize_needed(pat, region, consumers, pos, limit=lim, workers=threads,
                                  diag=odiag, model="position", fillers=fillers or None)
        if opos is not None:
            pos = opos
    vst, vlay, ach = rf.validate(layout, pat, pos, exact_repair=5.0, exact_workers=threads,
                                 witness=odiag.get("witness"))
    row["validate"] = vst
    if vst != "OK":
        row["status"] = vst
        return row
    # validate() expands rigid chains. Compare the same inventory and recheck
    # every original link, including the ones hidden inside those blocks.
    rep = check(vlay, expand(layout), military="connect")
    if rep.status != "valid":
        row["status"] = "ILLEGAL"
        return row
    row.update(status="OK", achieved=ach, layout=vlay, pos=pos)
    return row


_W_LAYOUT = None


def _init(layout) -> None:
    global _W_LAYOUT
    _W_LAYOUT = layout


def _task(payload) -> dict:
    i, pat, threads, end = payload
    return {**try_network(_W_LAYOUT, pat, threads, end), "idx": i}


def run_phase(search, end_monotonic: float, on_improvement, should_stop=None,
              record_sat=None, seed: int = 0) -> dict:
    """Try full-lane networks until `end_monotonic`. Publishes every legal layout
    through on_improvement (which keeps only strict improvements). Gives up early
    when the first NO_FIT_GIVE_UP networks hold no fit (small or irregular
    cities, where the walk's own networks suit better)."""
    from foeopt.roads_first import report_pattern

    t0 = time.monotonic()
    layout = search.layout
    info = {"networks": 0, "fits": 0, "layouts": 0, "best": None, "first_s": None,
            "stop": "time"}
    pats = generate(layout, 120, random.Random(seed))
    info["generated"] = len(pats)
    if not pats:
        info["stop"] = "no_networks"
        return info
    end = time.time() + (end_monotonic - time.monotonic())
    procs = max(1, search.workers)
    threads = max(1, search.probe_workers)
    if procs == 1:
        results = ({**try_network(layout, p, threads, end), "idx": i} for i, p in enumerate(pats))
        pool = None
    else:
        pool = multiprocessing.Pool(procs, initializer=_init, initargs=(layout,))
        results = pool.imap_unordered(_task, [(i, p, threads, end) for i, p in enumerate(pats)])
    try:
        for row in results:
            if row.get("status") == "TIME":
                break
            pat = pats[row["idx"]]
            report_pattern(search, pat)
            info["networks"] += 1
            if row.get("status") in ("OK", "DECOR_FAIL") or row.get("validate"):
                info["fits"] += 1
            info.setdefault("statuses", {}).setdefault(row.get("status"), 0)
            info["statuses"][row.get("status")] += 1
            if row.get("status") == "OK":
                info["layouts"] += 1
                ach = row["achieved"]
                if info["best"] is None or ach < info["best"]:
                    info["best"] = ach
                    if info["first_s"] is None:
                        info["first_s"] = round(time.monotonic() - t0, 1)
                if record_sat is not None:
                    record_sat(len(pat.roads), ach, pat, row["pos"])
                search.solved_networks.append((ach, row["layout"], pat))
                on_improvement(row["layout"], len(pat.roads), ach)
            if info["fits"] == 0 and info["networks"] >= NO_FIT_GIVE_UP:
                info["stop"] = "no_fit"
                break
            if (should_stop is not None and should_stop()) or time.monotonic() >= end_monotonic:
                break
    finally:
        if pool is not None:
            pool.terminate()
            pool.join()
    info["wall_s"] = round(time.monotonic() - t0, 1)
    return info
