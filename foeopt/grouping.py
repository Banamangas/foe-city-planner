"""Group identical buildings next to each other, at no road cost.

The search only decides WHERE each size class goes: inside a class the
buildings are interchangeable, so which building lands in which spot is
arbitrary (`roads_first._position_solution`, the filler packer). Players group
copies of the same building (same building id, not just the same size) for
tidiness, and a study of 31 player cities found they do it at no road cost.

This pass keeps every spot and every road exactly as found and only changes
which building stands in which spot. Two buildings may trade spots when they
have the same footprint (no rotation) and each one's road needs are still met
at the other's spot. Fixed buildings (Town Hall, chain members) never move but
still count as neighbours. It maximises the shared border length between
buildings with the same id, with a short seeded local search: deterministic,
well under a second on the biggest cities.
"""
from __future__ import annotations

import math
import random
from collections import defaultdict
from dataclasses import replace

from foeopt.legality import two_lane_connected
from foeopt.model import Building, Footprint, Layout
from foeopt.validate import connected_road_cells

_ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))


def _support(fp: Footprint, connected: set, lane: set) -> int:
    """Best road level a building in this spot touches: 0 none, 1 road
    connected to the Town Hall, 2 two-lane road connected over two-lane cells."""
    border = fp.border_cells()
    if border & lane:
        return 2
    return 1 if border & connected else 0


def _need(b: Building) -> int:
    return b.road_level if b.needs_road else 0


def contacts(layout: Layout) -> dict[tuple[int, int], int]:
    """Shared border length between every pair of touching buildings, keyed by
    index pairs (i < j) into `layout.buildings`."""
    owner: dict[tuple[int, int], int] = {}
    for i, b in enumerate(layout.buildings):
        for c in b.footprint.cells():
            owner[c] = i
    out: dict[tuple[int, int], int] = defaultdict(int)
    for (x, y), i in owner.items():
        for dx, dy in ((1, 0), (0, 1)):
            j = owner.get((x + dx, y + dy))
            if j is not None and j != i:
                out[(i, j) if i < j else (j, i)] += 1
    return dict(out)


def grouping_score(layout: Layout) -> dict:
    """How grouped a layout is. `contact`: shared border length between
    buildings with the same id. `pairs`: touching same-id pairs. `alone`:
    buildings that have a twin in the city but touch none of them."""
    bs = layout.buildings
    count = defaultdict(int)
    for b in bs:
        if not b.is_townhall:
            count[b.cityentity_id] += 1
    touched = set()
    contact = pairs = 0
    for (i, j), n in contacts(layout).items():
        if bs[i].cityentity_id == bs[j].cityentity_id and not bs[i].is_townhall:
            contact += n
            pairs += 1
            touched.update((i, j))
    twins = [i for i, b in enumerate(bs)
             if not b.is_townhall and count[b.cityentity_id] >= 2]
    return {"contact": contact, "pairs": pairs,
            "alone": sum(1 for i in twins if i not in touched),
            "with_twins": len(twins)}


def group_same_type(layout: Layout, reference: Layout | None = None, *,
                    iterations: int | None = None, seed: int = 0) -> Layout:
    """A copy of `layout` with identical buildings moved next to each other by
    trading spots between same-size buildings. Roads, spots and the road
    count are unchanged, and no building loses a road it had. With
    `reference` (the player's city), a building still standing where the
    player has it stays there, so grouping never adds a building to move."""
    bs = layout.buildings
    n = len(bs)
    if n < 3:
        return layout
    connected = connected_road_cells(layout)
    lane = two_lane_connected(layout)
    sup = [_support(b.footprint, connected, lane) for b in bs]
    # A building only needs, at its new spot, what it has at its current one:
    # whatever was legal stays legal (off-road and "unconnected" choices too).
    req = [min(_need(b), sup[i]) for i, b in enumerate(bs)]
    home = {} if reference is None else {
        b.entity_id: (b.footprint.x, b.footprint.y) for b in reference.buildings}
    movable = [i for i, b in enumerate(bs)
               if not b.is_townhall and not b.chain_id and not b.members
               and home.get(b.entity_id) != (b.footprint.x, b.footprint.y)]

    # Interchangeable groups: same footprint, more than one building id.
    groups: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i in movable:
        groups[(bs[i].footprint.width, bs[i].footprint.length)].append(i)
    groups = {k: v for k, v in groups.items()
              if len(v) >= 2 and len({bs[i].cityentity_id for i in v}) >= 2}
    if not groups:
        return layout

    nb: list[list[tuple[int, int]]] = [[] for _ in range(n)]
    for (i, j), w in contacts(layout).items():
        nb[i].append((j, w))
        nb[j].append((i, w))

    # typ[s]: building id standing in spot s; who[s]: index of that building.
    typ = [b.cityentity_id for b in bs]
    who = list(range(n))

    def gain(a: int, b: int) -> int:
        ta, tb = typ[a], typ[b]
        g = 0
        for j, w in nb[a]:
            if j != b:
                g += w * ((typ[j] == tb) - (typ[j] == ta))
        for j, w in nb[b]:
            if j != a:
                g += w * ((typ[j] == ta) - (typ[j] == tb))
        return g

    def can_swap(a: int, b: int) -> bool:
        return (typ[a] != typ[b] and sup[b] >= req[who[a]]
                and sup[a] >= req[who[b]])

    def total() -> int:
        return sum(w for i in range(n) for j, w in nb[i]
                   if j > i and typ[i] == typ[j])

    def improve(iters: int, rng: random.Random) -> None:
        """Simulated annealing on spot trades, then a greedy finish. The
        temperature lets a building pass through a worse spot to join its twins."""
        keys = sorted(groups)
        weights = [len(groups[k]) for k in keys]
        t0, t1 = 2.0, 0.05
        # Contacts between big buildings come in big steps: scale the
        # temperature by the group's short side.
        scale = {k: min(k) for k in keys}
        for it in range(iters):
            k = rng.choices(keys, weights)[0]
            a, b = rng.sample(groups[k], 2)
            if not can_swap(a, b):
                continue
            g = gain(a, b)
            temp = scale[k] * t0 * (t1 / t0) ** (it / iters)
            if g > 0 or (g == 0 and rng.random() < 0.1) or \
                    (g < 0 and rng.random() < math.exp(g / temp)):
                swap(a, b)
        improved = True
        while improved:
            improved = False
            for k in keys:
                m = groups[k]
                for x in range(len(m)):
                    for y in range(x + 1, len(m)):
                        if can_swap(m[x], m[y]) and gain(m[x], m[y]) > 0:
                            swap(m[x], m[y])
                            improved = True

    def swap(a: int, b: int) -> None:
        typ[a], typ[b] = typ[b], typ[a]
        who[a], who[b] = who[b], who[a]

    if iterations is None:
        iterations = min(100_000, 200 * sum(len(v) for v in groups.values()))
    # Two starts: the search's own assignment, and blocks grown spot by spot.
    # Keep the better one after the same local search.
    improve(iterations, random.Random(seed))
    best = (total(), list(typ), list(who))
    typ[:] = [b.cityentity_id for b in bs]
    who[:] = list(range(n))
    _grow_blocks(groups, nb, typ, who, req, sup)
    improve(iterations, random.Random(seed + 1))
    if total() > best[0]:
        best = (total(), list(typ), list(who))
    typ[:], who[:] = best[1], best[2]

    out = list(bs)
    for s in range(n):
        i = who[s]
        if i != s:
            out[s] = replace(bs[i], footprint=bs[s].footprint)
    new = Layout(layout.region, out, layout.townhall, dict(layout.roads),
                 catalog_known=layout.catalog_known)
    if grouping_score(new)["contact"] < grouping_score(layout)["contact"]:
        return layout
    return new


def _grow_blocks(groups, nb, typ, who, req, sup) -> None:
    """Reassign each group's spots in one sweep that grows blocks: spots are
    visited breadth first through touching spots of the group, and each takes
    the building id it touches most (counting buildings already placed and
    fixed ones), else keeps the id of the block being grown. A building only
    takes a spot it can use, and the count check keeps every building placeable."""
    for key in sorted(groups):
        spots = groups[key]
        inside = set(spots)
        pool = defaultdict(list)            # building id -> [(req, building)]
        for s in spots:
            pool[typ[s]].append((req[who[s]], who[s]))
        for v in pool.values():
            v.sort()
        need = [sum(1 for s in spots if req[who[s]] >= lv) for lv in range(3)]
        have = [sum(1 for s in spots if sup[s] >= lv) for lv in range(3)]
        for s in spots:
            typ[s] = None                   # unassigned while growing
        order = []
        seen = set()
        for start in sorted(spots):
            if start in seen:
                continue
            seen.add(start)
            queue = [start]
            while queue:
                s = queue.pop(0)
                order.append(s)
                for j, _ in sorted(nb[s], key=lambda t: -t[1]):
                    if j in inside and j not in seen:
                        seen.add(j)
                        queue.append(j)
        current = None
        for s in order:
            score = defaultdict(int)
            for j, w in nb[s]:
                if typ[j] is not None:
                    score[typ[j]] += w
            # The building this spot takes must fit it, and after it is gone
            # the spots left must still cover what the buildings left need.
            best_t, best_key, best_r = None, None, None
            for t, cands in pool.items():
                if not cands:
                    continue
                ok = [r for r, i in cands if r <= sup[s]]
                if not ok:
                    continue
                r = max(ok)                 # use a demanding building first
                if any(need[lv] - (r >= lv) > have[lv] - (sup[s] >= lv)
                       for lv in range(3)):
                    continue
                k = (score[t], t == current, len(cands), t)
                if best_key is None or k > best_key:
                    best_t, best_key, best_r = t, k, r
            if best_t is None:              # cannot happen; keep it safe
                raise RuntimeError("grouping: no building fits a spot")
            cands = pool[best_t]
            idx = max(x for x, (r, _) in enumerate(cands) if r == best_r)
            _, i = cands.pop(idx)
            for lv in range(3):
                need[lv] -= best_r >= lv
                have[lv] -= sup[s] >= lv
            typ[s], who[s] = best_t, i
            current = best_t

