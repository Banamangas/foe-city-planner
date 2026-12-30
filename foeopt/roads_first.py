from __future__ import annotations

import collections
import itertools
import json
import multiprocessing
import random
import sys
import threading
import time
import traceback
from contextlib import contextmanager
from dataclasses import dataclass, replace
from types import SimpleNamespace

from foeopt.anchor_grid import AnchorGrid
from foeopt.model import Building, Footprint, Layout, Region, contact_cells
from foeopt.bounds import pick_k_start
from foeopt.corpus import CorpusWriter
from foeopt.exact_packing import apply_placements, exact_pack

_ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))
Cell = tuple[int, int]


@dataclass(frozen=True)
class Pattern:
    th: Footprint
    roads: frozenset[Cell]
    params: dict


def _bbox(region: set[Cell]) -> tuple[int, int, int, int]:
    xs = [c[0] for c in region]
    ys = [c[1] for c in region]
    return min(xs), min(ys), max(xs), max(ys)


def _fits(region: set[Cell], fp: Footprint) -> bool:
    return fp.cells() <= region


def th_anchor_candidates(region: set[Cell], tw: int, tl: int,
                         mode: str = "coarse") -> list[Footprint]:
    if mode == "full":
        x0, y0, x1, y1 = _bbox(region)
        out: dict[tuple[int, int], Footprint] = {}
        for x in range(x0, x1 - tw + 2):
            for y in range(y0, y1 - tl + 2):
                fp = Footprint(x, y, tw, tl)
                if _fits(region, fp):
                    out[(x, y)] = fp
        return [out[k] for k in sorted(out)]
    x0, y0, x1, y1 = _bbox(region)
    corners = [(x0, y0), (x1, y0), (x0, y1), (x1, y1)]
    out: dict[tuple[int, int], Footprint] = {}

    def scan(keyfn, accept):
        for (x, y) in sorted(region, key=keyfn):
            fp = Footprint(x, y, tw, tl)
            if _fits(region, fp) and accept(x, y):
                return fp
        return None

    for (cx, cy) in corners:
        for d in (0, 2, 4, 6):
            fp = scan(lambda c: (abs(c[0] - cx) + abs(c[1] - cy)),
                      lambda x, y, cx=cx, cy=cy, d=d: max(abs(x - cx), abs(y - cy)) >= d)
            if fp is not None:
                out[(fp.x, fp.y)] = fp
    midx, midy = (x0 + x1) // 2, (y0 + y1) // 2
    for target in ((midx, y0), (x0, midy)):
        fp = scan(lambda c, t=target: (abs(c[0] - t[0]) + abs(c[1] - t[1])), lambda x, y: True)
        if fp is not None:
            out[(fp.x, fp.y)] = fp
    return [out[k] for k in sorted(out)]


def composite_anchors(region: set[Cell], w: int, l: int,
                      limit: int | None = None) -> list[tuple[int, int]]:
    """Every top-left (x, y) where a w x l block fits inside `region`, in
    (x, y) order. With `limit`, stops as soon as more than `limit` are found
    (the caller only needs to know the count exceeds it)."""
    x0, y0, x1, y1 = _bbox(region)
    out = []
    for x in range(x0, x1 - w + 2):
        for y in range(y0, y1 - l + 2):
            if Footprint(x, y, w, l).cells() <= region:
                out.append((x, y))
                if limit is not None and len(out) > limit:
                    return out
    return out


def chain_pins(region: set[Cell], consumers: list[Building],
               threshold: int) -> list[tuple]:
    """N7: the low-freedom composite chains, to be placed like the Townhall.

    A composite (linked chain, rigid) whose block fits the region in fewer
    than `threshold` positions is almost always cut by a random skeleton
    (agrou's Breezemill, 71x6: 14 positions). Each such composite is returned
    as (entity_id, w, l, anchors, contact); the nonuniform generator samples
    one anchor per skeleton, carves the block out of the region it grows roads
    in, and the position model fixes the composite there (Pattern.params
    "pins"). Only one-lane road-needing composites are pinned: their contact
    edge must touch a skeleton cell, which the generator checks."""
    out = []
    for b in sorted(consumers, key=lambda b: b.entity_id):
        if not b.members or b.road_level >= 2:
            continue
        w, l = b.footprint.width, b.footprint.length
        anchors = composite_anchors(region, w, l, limit=threshold)
        if len(anchors) < threshold:
            out.append((b.entity_id, w, l, anchors,
                        b.contact if b.contact is not None else
                        frozenset((cx - b.footprint.x, cy - b.footprint.y)
                                  for cx, cy in b.footprint.border_cells())))
    return out


def _sample_pins(pins, th_cells: frozenset[Cell] | set[Cell],
                 rng: random.Random):
    """One anchor per pinned composite, off the TH and off each other.
    Returns ((eid, x, y), ...) and the carved cells, or None if some composite
    has no anchor left for this TH."""
    taken = set(th_cells)
    chosen = []
    for eid, w, l, anchors, _contact in pins:
        ok = [a for a in anchors if not (Footprint(a[0], a[1], w, l).cells() & taken)]
        if not ok:
            return None
        x, y = rng.choice(ok)
        chosen.append((eid, x, y))
        taken |= Footprint(x, y, w, l).cells()
    return tuple(chosen), taken - set(th_cells)


def _pin_paths(pinned, pins, region: set[Cell], blocked: set[Cell],
               roads: set[Cell], cache: dict) -> set[Cell] | None:
    """Road cells joining `roads` to each pinned composite's contact edge by a
    shortest path through `region` off `blocked` (TH, other pins); None if a
    path would cross `blocked`. `cache` keeps one BFS distance map per
    (entity, anchor): from the contact cells, over the region minus the block."""
    out: set[Cell] = set()
    for (eid, x, y), pin in zip(pinned, pins):
        dist = cache.get((eid, x, y))
        if dist is None:
            block = Footprint(x, y, pin[1], pin[2]).cells()
            free = region - block
            dist = {c: 0 for c in ((x + dx, y + dy) for dx, dy in pin[4]) if c in free}
            frontier = sorted(dist)
            while frontier:
                nxt = []
                for (cx, cy) in frontier:
                    for dx, dy in _ORTHO:
                        n = (cx + dx, cy + dy)
                        if n in free and n not in dist:
                            dist[n] = dist[(cx, cy)] + 1
                            nxt.append(n)
                frontier = nxt
            cache[(eid, x, y)] = dist
        have = roads | out
        starts = [c for c in have if c in dist]
        if not starts:
            return None
        c = min(starts, key=lambda c: (dist[c], c))
        while dist[c] > 0:
            c = min(((c[0] + dx, c[1] + dy) for dx, dy in _ORTHO),
                    key=lambda n: (dist.get(n, 1 << 30), n))
            if c in blocked:
                return None
            out.add(c)
    return out - roads


def _trunk(region: set[Cell], th: Footprint, side: str) -> list[Cell]:
    """Contiguous row or column beside the Town Hall, in increasing order."""
    x, y = _th_anchor_cell(th, side)
    if (x, y) not in region:
        return []
    dx, dy = (1, 0) if side in ("top", "bottom") else (0, 1)
    while (x - dx, y - dy) in region:
        x -= dx
        y -= dy
    run = []
    while (x, y) in region:
        run.append((x, y))
        x += dx
        y += dy
    return run


def _stub_cells(region: set[Cell], th: Footprint, roads: set[Cell]) -> list[Cell]:
    for row in (th.y + th.length - 1, th.y):
        pair = [(th.x - 1, row), (th.x + th.width, row)]
        if all(c in region and c not in roads for c in pair):
            return pair
    return []


COMB_MODES = ("both", "alternate")


def generate_patterns(region: set[Cell], tw: int, tl: int, k: int,
                      rng: random.Random, max_patterns: int,
                      th_mode: str = "coarse",
                      modes: tuple[str, ...] | None = None, *, check_budget=None) -> list[Pattern]:
    """Comb family: a trunk along one town-hall side plus perpendicular teeth.

    `modes` selects which branch policies to emit. "both" grows a tooth from
    each seed in both perpendicular directions; "alternate" grows one tooth per
    seed, alternating sides. Left unset the generator emits both, which is the
    historical behaviour and is byte-identical to before this parameter existed.

    Worth selecting because pooled FR16+FR17 probe logs show `alternate`
    holding 9 of 9 SATs while `both` is 0 of 528 -- a lead found for free in
    existing logs and, until this parameter, impossible to act on.
    """
    modes = tuple(modes) if modes else COMB_MODES
    bad = set(modes) - set(COMB_MODES)
    if bad:
        raise ValueError(f"unknown comb mode(s): {sorted(bad)}")
    out: list[Pattern] = []
    seen: set[frozenset[Cell]] = set()
    for th in th_anchor_candidates(region, tw, tl, mode=th_mode):
        if check_budget is not None:
            check_budget()
        th_cells = th.cells()
        reg = region
        for side in ("top", "bottom", "left", "right"):
            trunk = [c for c in _trunk(reg, th, side) if c not in th_cells]
            if not trunk:
                continue
            horiz = trunk[0][1] == trunk[-1][1]
            for spacing in (3, 4, 5, 6, 7):
                for mode in modes:
                    for use_stubs in (False, True):
                        roads: set[Cell] = set()
                        stubs = _stub_cells(reg, th, roads) if use_stubs else []
                        budget = k - len(stubs)
                        if budget < 1:
                            continue
                        trunk_len = 1 if budget == 1 else max(2, budget // 2)
                        trunk_used = trunk[:min(len(trunk), trunk_len)]
                        roads |= set(trunk_used)
                        remaining = budget - len(trunk_used)
                        if remaining < 0:
                            continue
                        seeds = trunk_used[spacing - 1::spacing]
                        dirs = []
                        for i, s in enumerate(seeds):
                            if horiz:
                                cand_dirs = [(0, -1), (0, 1)]
                            else:
                                cand_dirs = [(-1, 0), (1, 0)]
                            if mode == "both":
                                dirs += [(s, d) for d in cand_dirs]
                            else:
                                dirs.append((s, cand_dirs[i % 2]))
                        fronts = [(s, d, 1) for (s, d) in dirs]
                        grown = True
                        while remaining > 0 and grown:
                            grown = False
                            for j, (s, d, dist) in enumerate(fronts):
                                if remaining == 0:
                                    break
                                c = (s[0] + d[0] * dist, s[1] + d[1] * dist)
                                if c in reg and c not in roads and c not in th_cells:
                                    roads.add(c)
                                    fronts[j] = (s, d, dist + 1)
                                    remaining -= 1
                                    grown = True
                        if remaining != 0:
                            continue
                        roads |= set(stubs)
                        key = frozenset(roads)
                        if len(key) != k or key in seen:
                            continue
                        seen.add(key)
                        out.append(Pattern(th=th, roads=key, params={
                            "th": (th.x, th.y), "side": side, "spacing": spacing,
                            "mode": mode, "stubs": use_stubs,
                            "trunk_len": len(trunk_used), "k": k}))
    rng.shuffle(out)
    return out[:max_patterns]


def _th_anchor_cell(th: Footprint, side: str) -> Cell:
    if side == "top":
        return (th.x, th.y - 1)
    if side == "bottom":
        return (th.x, th.y + th.length)
    if side == "left":
        return (th.x - 1, th.y)
    return (th.x + th.width, th.y)


LANE_PITCHES = (5, 6, 7, 8, 9, 10, 11)


def generate_lane_patterns(region: set[Cell], tw: int, tl: int, k: int,
                           rng: random.Random, max_patterns: int,
                           th_mode: str = "coarse",
                           max_lane_len: int | None = None,
                           pitches: tuple[int, ...] | None = None, *, check_budget=None) -> list[Pattern]:
    """Parallel double-loaded-lane family: unlike generate_patterns's comb
    (single trunk consuming budget//2 regardless of need, short teeth), this
    grows a *minimal* trunk -- only as long as needed to connect the TH to
    the lane seeds on both sides of it along the trunk line -- then grows
    full straight lanes from each seed, mirroring the user's hand-built
    city's near-zero trunk overhead (memory/foe-layout-heuristics: 5
    non-double-row cells out of 142).

    `max_lane_len` (default None = unbounded, today's behavior) caps how far
    a lane grows from its seed before stopping -- a hybrid dial between this
    family's uncapped lanes (structurally efficient but harder for CP-SAT to
    decide, per the idea #5 mechanism finding) and the comb family's short
    teeth (easier to decide). Capping only bounds individual lane length; the
    trunk and seed spacing are unaffected.

    `pitches` (default None = today's exact `LANE_PITCHES` = 5..11) sets which
    trunk-seed spacings to enumerate. The default range is truncated at exactly
    the value that performs best: on darkzig the measured SAT rate rises
    monotonically with pitch (0/0/0/0/1.0/3.2/6.2% for 5->11, tasks/todo.md
    Track F step 1), and FR16's comb analogue (`spacing`) shows the same shape
    at its own cap of 7. Larger pitches mean fewer, longer lanes; they generate
    a large population that has never been probed (93,284 extra patterns per k
    at pitch 12-24 on darkzig, vs 67,308 for the whole default range)."""
    out: list[Pattern] = []
    seen: set[frozenset[Cell]] = set()
    for th in th_anchor_candidates(region, tw, tl, mode=th_mode):
        if check_budget is not None:
            check_budget()
        th_cells = th.cells()
        reg = region
        for side in ("top", "bottom", "left", "right"):
            trunk_raw = [c for c in _trunk(reg, th, side) if c not in th_cells]
            if not trunk_raw:
                continue
            anchor = _th_anchor_cell(th, side)
            if anchor not in trunk_raw:
                continue
            anchor_idx = trunk_raw.index(anchor)
            horiz = trunk_raw[0][1] == trunk_raw[-1][1]
            for pitch in (LANE_PITCHES if pitches is None else pitches):
                for use_stubs in (False, True):
                    roads: set[Cell] = set()
                    stubs = _stub_cells(reg, th, roads) if use_stubs else []
                    budget = k - len(stubs)
                    if budget < 1:
                        continue
                    pos_idxs = list(range(anchor_idx + pitch, len(trunk_raw), pitch))
                    neg_idxs = list(range(anchor_idx - pitch, -1, -pitch))
                    seed_idxs = sorted(pos_idxs + neg_idxs)
                    if not seed_idxs:
                        continue
                    lo, hi = min(seed_idxs + [anchor_idx]), max(seed_idxs + [anchor_idx])
                    trunk_used = trunk_raw[lo:hi + 1]
                    roads |= set(trunk_used)
                    remaining = budget - len(trunk_used)
                    if remaining < 0:
                        continue
                    seeds = [trunk_raw[i] for i in seed_idxs]
                    cand_dirs = [(0, -1), (0, 1)] if horiz else [(-1, 0), (1, 0)]
                    fronts = [(s, d, 1) for s in seeds for d in cand_dirs]
                    grown = True
                    while remaining > 0 and grown:
                        grown = False
                        for j, (s, d, dist) in enumerate(fronts):
                            if remaining == 0:
                                break
                            if max_lane_len is not None and dist > max_lane_len:
                                continue
                            c = (s[0] + d[0] * dist, s[1] + d[1] * dist)
                            if c in reg and c not in roads and c not in th_cells:
                                roads.add(c)
                                fronts[j] = (s, d, dist + 1)
                                remaining -= 1
                                grown = True
                    if remaining != 0:
                        continue
                    roads |= set(stubs)
                    key = frozenset(roads)
                    if len(key) != k or key in seen:
                        continue
                    seen.add(key)
                    out.append(Pattern(th=th, roads=key, params={
                        "th": (th.x, th.y), "side": side, "pitch": pitch,
                        "stubs": use_stubs, "trunk_len": len(trunk_used),
                        "max_lane_len": max_lane_len, "k": k}))
    rng.shuffle(out)
    return out[:max_patterns]


NONUNIFORM_GAPS = (10, 18)
NONUNIFORM_SKEW = 1.5
QUALITY_INDEX_BAND = (3, 4)


def quality_index(region: set[Cell], th: Footprint, roads: frozenset[Cell]) -> int:
    """`losses - 2c` for this skeleton: adjacencies spent on the region boundary
    or the Townhall, minus twice the number of connected components.

    Equivalently `(2 - mean_free_adjacency) * k`, an integer and k-normalised, so
    it compares across cities and budgets. Measured on every record this project
    holds, the productive band is **3-4 on both darkzig (k=105/106) and FR16
    (k=84)**, while both >=98-road layouts sit at 2. Costs ~0.1 ms -- 15x cheaper
    than `opts_total`, which is what makes a whole-population filter fit inside a
    user-facing time box (15 s vs 239 s for 160k patterns on darkzig).

    Filtering to the band is the single highest-leverage lever measured: it took
    the darkzig SAT rate from 46.7% (bottom-40%-by-mfa cut) to ~100% at equal
    quality, because the below-band tail is skeletons too tight to pack, which
    return only UNKNOWN. See tasks/lessons.md 2026-07-31.
    """
    n = len(roads)
    if n == 0:
        return 0
    free = region - roads - th.cells()
    total = 0
    for (x, y) in roads:
        for dx, dy in _ORTHO:
            if (x + dx, y + dy) in free:
                total += 1
    return round(2 * n - total)


def generate_nonuniform_patterns(region: set[Cell], tw: int, tl: int, k: int,
                                 rng: random.Random, max_patterns: int,
                                 th_mode: str = "coarse",
                                 gaps: tuple[int, int] = NONUNIFORM_GAPS,
                                 skew: float = NONUNIFORM_SKEW,
                                 quality_index_band: tuple[int, int] | None = None,
                                 pins: list[tuple] | None = None,
                                 extra_gap: int | None = None, *, check_budget=None
                                 ) -> list[Pattern]:
    """Trunk-and-branch skeletons with IRREGULAR seed gaps and UNEQUAL branch
    lengths -- the comb/lane topology with its two arbitrary uniformity
    constraints lifted.

    `generate_lane_patterns` fixes one global pitch and grows every front in
    lockstep, so branches come out equal. Nothing justifies either: the expert
    142-road city is not uniform, and measurement showed uniform branches bottom
    out at 101 roads on darkzig in all three gap ranges tried while unequal ones
    reach 97-99 (and 94 after seed-polish). This family holds the records on both
    cities: darkzig 94, FR16 76.

    Unlike comb/lane this space is ~10^19 and cannot be enumerated, so patterns
    are SAMPLED: `max_patterns` distinct draws, deduplicated. `quality_index_band`
    filters during generation (see `quality_index`) rather than after, so the
    cost is a cheap predicate per draw instead of scoring a materialised
    population.

    `pins` (N7, from `chain_pins`): low-freedom composites placed like the TH.
    Per draw, after the TH, each gets one anchor off the TH (and off the other
    pins); its block is carved out of the region the roads grow in, the draw
    is joined to the trunk by a shortest road path to its contact edge (taken
    from the budget), and the anchors go to params["pins"] for the position
    model. None draws nothing extra from `rng`.

    `extra_gap` (see `spacing_gap`): after the usual draws, add up to
    `max_patterns` more whose branches are all exactly `extra_gap` apart, not
    filtered by the quality band (it was calibrated on the 10-18 spacing). Only
    with the default `gaps`; None draws nothing extra from `rng`.
    """
    if extra_gap is not None and tuple(gaps) == tuple(NONUNIFORM_GAPS):
        base = generate_nonuniform_patterns(
            region, tw, tl, k, rng, max_patterns, th_mode=th_mode, gaps=gaps, skew=skew,
            quality_index_band=quality_index_band, pins=pins, check_budget=check_budget)
        seen_roads = {p.roads for p in base}
        extra = generate_nonuniform_patterns(
            region, tw, tl, k, rng, max_patterns, th_mode=th_mode,
            gaps=(extra_gap, extra_gap), skew=skew, quality_index_band=None, pins=pins,
            check_budget=check_budget)
        return base + [p for p in extra if p.roads not in seen_roads]
    out: list[Pattern] = []
    seen: set[frozenset[Cell]] = set()
    anchors = th_anchor_candidates(region, tw, tl, mode=th_mode)
    if not anchors:
        return []
    gap_lo, gap_hi = gaps
    attempts = 0
    limit = max_patterns * 30
    full_region = region
    pinned: tuple = ()
    dist_cache: dict = {}
    while len(out) < max_patterns and attempts < limit:
        if check_budget is not None and attempts % 16 == 0:
            check_budget()
        attempts += 1
        th = rng.choice(anchors)
        th_cells = th.cells()
        if pins:
            drawn = _sample_pins(pins, th_cells, rng)
            if drawn is None:
                continue
            pinned, cut = drawn
            region = full_region - cut
        side = rng.choice(("top", "bottom", "left", "right"))
        trunk_raw = [c for c in _trunk(region, th, side) if c not in th_cells]
        if not trunk_raw:
            continue
        anchor = _th_anchor_cell(th, side)
        if anchor not in trunk_raw:
            continue
        a = trunk_raw.index(anchor)
        horiz = trunk_raw[0][1] == trunk_raw[-1][1]

        seed_idxs = []
        pos = a + rng.randint(gap_lo, gap_hi)
        while pos < len(trunk_raw):
            seed_idxs.append(pos)
            pos += rng.randint(gap_lo, gap_hi)
        pos = a - rng.randint(gap_lo, gap_hi)
        while pos >= 0:
            seed_idxs.append(pos)
            pos -= rng.randint(gap_lo, gap_hi)
        if not seed_idxs:
            continue
        seed_idxs.sort()

        use_stubs = rng.random() < 0.5
        roads: set[Cell] = set()
        stubs = _stub_cells(region, th, roads) if use_stubs else []
        budget = k - len(stubs)
        lo, hi = min(seed_idxs + [a]), max(seed_idxs + [a])
        trunk_used = trunk_raw[lo:hi + 1]
        if len(trunk_used) >= budget:
            continue
        roads |= set(trunk_used)
        remaining = budget - len(trunk_used)
        if pins:
            path = _pin_paths(pinned, pins, full_region, th_cells | (full_region - region),
                              roads, dist_cache)
            if path is None or len(path) >= remaining:
                continue
            roads |= path
            remaining -= len(path)

        cand_dirs = [(0, -1), (0, 1)] if horiz else [(-1, 0), (1, 0)]
        both_prob = rng.choice((0.6, 0.85, 1.0))
        fronts = []
        for i in seed_idxs:
            sc_ = trunk_raw[i]
            if rng.random() < both_prob:
                fronts += [(sc_, d) for d in cand_dirs]
            else:
                fronts.append((sc_, rng.choice(cand_dirs)))
        if not fronts:
            continue

        w = [rng.expovariate(1.0) ** skew + 1e-9 for _ in fronts]
        tot = sum(w)
        target = [max(1, int(remaining * x / tot)) for x in w]
        state = [(sc_, d, 1) for (sc_, d) in fronts]
        grown = [0] * len(fronts)
        for j, (sc_, d, _dist) in enumerate(state):
            dist = 1
            while grown[j] < target[j] and remaining > 0:
                c = (sc_[0] + d[0] * dist, sc_[1] + d[1] * dist)
                if c in region and c not in roads and c not in th_cells:
                    roads.add(c); grown[j] += 1; remaining -= 1; dist += 1
                else:
                    break
            state[j] = (sc_, d, dist)
        progress = True
        while remaining > 0 and progress:
            progress = False
            for j, (sc_, d, dist) in enumerate(state):
                if remaining == 0:
                    break
                c = (sc_[0] + d[0] * dist, sc_[1] + d[1] * dist)
                if c in region and c not in roads and c not in th_cells:
                    roads.add(c); state[j] = (sc_, d, dist + 1); remaining -= 1
                    progress = True
        if remaining != 0:
            continue
        roads |= set(stubs)
        key = frozenset(roads)
        if len(key) != k or key in seen:
            continue
        if quality_index_band is not None:
            qi = quality_index(region, th, key)
            if not (quality_index_band[0] <= qi <= quality_index_band[1]):
                continue
        seen.add(key)
        params = {"th": (th.x, th.y), "side": side, "gaps": f"{gap_lo}-{gap_hi}",
                  "skew": skew, "stubs": use_stubs, "n_fronts": len(fronts),
                  "trunk_len": len(trunk_used), "k": k}
        if pins:
            params["pins"] = pinned
        out.append(Pattern(th=th, roads=key, params=params))
    return out


def spacing_gap(consumers: list[Building]) -> int:
    """Branch spacing that fits two rows of the most common road building:
    2 x d + 1, d = the most common short side of the one-lane consumers.

    The nonuniform family draws branches 10-18 apart, which suits darkzig/FR16
    but can never fill a big city of 3x3s: on FR24 (81 3x3 among 146 road
    buildings) 0 of 40 metric-picked networks could fit, proven, while at
    spacing 7 -- what the FR24 record uses -- 7 of 22 did. With these extra
    draws plus `relaxed_probe`, FR24 without the uploaded city went from no
    layout to 211-214 roads (record 219) in 300 s runs; FR16/FR17/darkzig tied.
    """
    one = [b for b in consumers if b.road_level < 2] or list(consumers)
    if not one:
        return NONUNIFORM_GAPS[0]
    d = collections.Counter(min(b.footprint.width, b.footprint.length)
                            for b in one).most_common(1)[0][0]
    return 2 * d + 1


def _pattern_generator(family: str):
    # Resolved dynamically (not a frozen dict built at import time) so tests
    # that monkeypatch module-level generate_patterns/generate_lane_patterns
    # still take effect here.
    if family == "lane":
        return generate_lane_patterns
    if family == "nonuniform":
        return generate_nonuniform_patterns
    return generate_patterns


def prefilter(pattern: Pattern, region: set[Cell],
              consumers: list[Building],
              fillers: list[Building] | None = None) -> str | None:
    """Sound rejections only -- never rejects a pattern that could have worked.

    `fillers` (the non-road-needing buildings) are optional for backwards
    compatibility, but SHOULD be passed: they occupy region cells too, and
    without them the area check can pass a pattern that has room for the
    consumers and no room for everything else. That failure surfaces much later
    as SAT_FILLER_FAIL, after a full CP-SAT probe has been spent on it."""
    th_cells = pattern.th.cells()
    area_needed = sum(b.footprint.width * b.footprint.length for b in consumers)
    if fillers:
        area_needed += sum(b.footprint.width * b.footprint.length for b in fillers)
    if area_needed + len(pattern.roads) > len(region) - len(th_cells):
        return "area"
    free = region - pattern.roads - th_cells
    # Each road cell serves at most 3 consumers (bound_adjacency's argument:
    # 4 orthogonal neighbors, at least 1 taken by road/TH connectivity) --
    # but a specific cell may have fewer than 3 *actually* free neighbors
    # once this pattern's own roads/TH occupy some of them, so cap by the
    # real count instead of granting a flat 3 to any cell with >=1 free
    # neighbor. Strictly tighter than the old flat-3 check, still sound.
    capacity = sum(min(3, sum(1 for dx, dy in _ORTHO if (c[0] + dx, c[1] + dy) in free))
                   for c in pattern.roads)
    # Two-lane consumers (road_level >= 2) are served only by a 2x2 tile at the
    # TH (_position_model), never by skeleton cells, so they don't draw on this
    # capacity. (Their tile cells may lie off the skeleton and so take area, but
    # a tile can also sit wholly on skeleton cells: the area check's lower bound
    # stays sound without them.)
    if capacity < sum(1 for b in consumers if b.road_level < 2):
        return "adjacency-capacity"
    return None


from foeopt.chains import compose, expand, expand_buildings
from foeopt.legality import MILITARY_POLICIES, check as legality_check
from foeopt.profiling import Profile
from foeopt.packing import Grid, first_fit
from foeopt.router import RouteError, _prune, route
from foeopt.validate import canonical_dims, is_valid, rotated_buildings


def _check_pattern(p: Pattern, region: set[Cell], k: int) -> None:
    assert len(p.roads) == k, f"{len(p.roads)} != {k}"
    assert p.roads <= region and not (p.roads & p.th.cells())
    th_border = p.th.border_cells()
    seeds = [c for c in p.roads if c in th_border]
    assert seeds, "no road cell touches the TH border"
    seen = set(seeds)
    stack = list(seeds)
    while stack:
        cx, cy = stack.pop()
        for dx, dy in _ORTHO:
            n = (cx + dx, cy + dy)
            if n in p.roads and n not in seen:
                seen.add(n)
                stack.append(n)
    assert seen == set(p.roads), "pattern not connected to the TH"


def _anchor_candidates(b: Building, region: set[Cell], blocked: set[Cell],
                       roads: frozenset[Cell]) -> list[tuple[int, int]]:
    out = []
    w, l = b.footprint.width, b.footprint.length
    x0, y0, x1, y1 = _bbox(region)
    for y in range(y0, y1 - l + 2):
        for x in range(x0, x1 - w + 2):
            fp = Footprint(x, y, w, l)
            cells = fp.cells()
            if not (cells <= region) or (cells & blocked):
                continue
            if any(c in roads for c in contact_cells(b, x, y)):
                out.append((x, y))
    return out


def _add_symmetry_breaking(m, cand, xs, ys) -> None:
    """Buildings sharing a footprint size are interchangeable in this model
    (_anchor_candidates only looks at width/length), so the solver otherwise
    explores every permutation of them as distinct symmetric solutions. Chain
    a lexicographic (x, y) <= ordering across each size-group to collapse
    that permutation symmetry to one representative assignment."""
    groups: dict[tuple, list[int]] = {}
    for i, (b, _) in enumerate(cand):
        groups.setdefault(_class_key(b), []).append(i)
    for members in groups.values():
        for a, b_idx in zip(members, members[1:]):
            lt = m.NewBoolVar(f"symlt{a}_{b_idx}")
            eq = m.NewBoolVar(f"symeq{a}_{b_idx}")
            m.Add(xs[a] < xs[b_idx]).OnlyEnforceIf(lt)
            m.Add(xs[a] >= xs[b_idx]).OnlyEnforceIf(lt.Not())
            m.Add(xs[a] == xs[b_idx]).OnlyEnforceIf(eq)
            m.Add(xs[a] != xs[b_idx]).OnlyEnforceIf(eq.Not())
            m.AddBoolOr([lt, eq])
            m.Add(ys[a] <= ys[b_idx]).OnlyEnforceIf(eq)


def _nearest_opt(opts: list[tuple[int, int]], target: tuple[int, int]) -> tuple[int, int]:
    tx, ty = target
    return min(opts, key=lambda o: abs(o[0] - tx) + abs(o[1] - ty))


def _th_stub_cells_in_pattern(th: Footprint, roads) -> list[Cell]:
    """Which of the 4 candidate TH-flank cells (left/right x top/bottom row
    of the TH footprint -- the two the user's expert city stubs off of,
    each reaching load-3 "for free" via the TH edge) are actually road
    cells in this pattern. Works for any pattern regardless of which
    generator produced it or whether it used an explicit stub mechanism --
    it just looks at the final road-cell set."""
    out = []
    for row in (th.y, th.y + th.length - 1):
        for x in (th.x - 1, th.x + th.width):
            c = (x, row)
            if c in roads:
                out.append(c)
    return out


def _stub_priority_hints(pattern: Pattern,
                         cand: list[tuple[Building, list[tuple[int, int]]]]
                         ) -> dict[int, tuple[int, int]]:
    """Bias the largest buildings toward the TH-flank stub cells present in
    this pattern -- up to 3 buildings per cell, matching the load-3 ceiling
    a stub cell can serve. CP-SAT has no objective in this model, so without
    a nudge it seats whichever building happens to fit there first,
    regardless of size (memory/foe-layout-heuristics: the expert city
    deliberately puts ~3 big buildings next to each TH stub)."""
    stub_cells = _th_stub_cells_in_pattern(pattern.th, pattern.roads)
    if not stub_cells:
        return {}
    hints: dict[int, tuple[int, int]] = {}
    used: set[int] = set()
    for c in stub_cells:
        touching = []
        for i, (b, opts) in enumerate(cand):
            if i in used:
                continue
            w, l = b.footprint.width, b.footprint.length
            for (x, y) in opts:
                if c in contact_cells(b, x, y):
                    touching.append((w * l, i, (x, y)))
                    break
        touching.sort(key=lambda t: t[0], reverse=True)
        for _area, i, xy in touching[:3]:
            hints[i] = xy
            used.add(i)
    return hints


def probe(pattern: Pattern, region: set[Cell], consumers: list[Building],
          *, probe_limit: float, probe_workers: int = 1,
          symmetry_breaking: bool = False,
          hints: dict[int, tuple[int, int]] | None = None,
          stub_priority: bool = False,
          solver_overrides: dict[str, object] | None = None,
          diag: dict | None = None,
          model: str = "item", fillers=None,
          relaxed: bool = False) -> tuple[str, dict | None]:
    """`diag`, if given a dict, is filled with why this probe ended the way it
    did -- `reason` is one of:
      no_anchor  some consumer has zero road-adjacent anchors; returns UNSAT
                 without ever building a model (pure python cost).
      presolve   CP-SAT closed the problem with *zero* search branches.
      search     CP-SAT actually searched (branches > 0).
    plus the python-vs-solver time split and branch/conflict counts. Without
    this, a fast UNSAT and a slow one are indistinguishable in the logs even
    though they mean completely different things about the pattern.

    `relaxed` (position model only): see `_probe_position`."""
    from ortools.sat.python import cp_model

    if model == "position":
        return _probe_position(pattern, region, consumers, probe_limit=probe_limit,
                               probe_workers=probe_workers,
                               solver_overrides=solver_overrides, diag=diag,
                               fillers=fillers, relaxed=relaxed)
    t_start = time.monotonic()
    th_cells = set(pattern.th.cells())
    blocked = set(pattern.roads) | th_cells
    cand = []
    for b in consumers:
        opts = _anchor_candidates(b, region, blocked, pattern.roads)
        if not opts:
            if diag is not None:
                diag.update(reason="no_anchor", no_anchor_entity=b.entity_id,
                            cand_s=round(time.monotonic() - t_start, 3),
                            solve_s=0.0, branches=0, conflicts=0)
            return ("UNSAT", None)
        cand.append((b, opts))
    if diag is not None:
        diag.update(cand_s=round(time.monotonic() - t_start, 3),
                    opts_total=sum(len(o) for _, o in cand),
                    opts_min=min(len(o) for _, o in cand))

    stub_hints = _stub_priority_hints(pattern, cand) if stub_priority else {}

    m = cp_model.CpModel()
    x0b, y0b, x1b, y1b = _bbox(region)
    xs, ys, xiv, yiv = [], [], [], []
    for i, (b, opts) in enumerate(cand):
        w0, l0 = b.footprint.width, b.footprint.length
        x = m.NewIntVar(x0b, x1b, f"x{i}")
        y = m.NewIntVar(y0b, y1b, f"y{i}")
        m.AddAllowedAssignments([x, y], opts)
        xiv.append(m.NewFixedSizeIntervalVar(x, w0, f"xi{i}"))
        yiv.append(m.NewFixedSizeIntervalVar(y, l0, f"yi{i}"))
        xs.append(x); ys.append(y)
        if hints is not None and b.entity_id in hints:
            hx, hy = _nearest_opt(opts, hints[b.entity_id])
            m.AddHint(x, hx)
            m.AddHint(y, hy)
        elif i in stub_hints:
            hx, hy = stub_hints[i]
            m.AddHint(x, hx)
            m.AddHint(y, hy)
    m.AddNoOverlap2D(xiv, yiv)
    if symmetry_breaking:
        _add_symmetry_breaking(m, cand, xs, ys)

    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = probe_workers
    solver.parameters.random_seed = 0
    solver.parameters.max_time_in_seconds = probe_limit
    if solver_overrides:
        for key, value in solver_overrides.items():
            setattr(solver.parameters, key, value)
    t_solve = time.monotonic()
    with _cancellable(solver):
        st = solver.Solve(m)
    if diag is not None:
        branches = solver.NumBranches()
        diag.update(reason="presolve" if branches == 0 else "search",
                    solve_s=round(time.monotonic() - t_solve, 3),
                    branches=branches, conflicts=solver.NumConflicts(),
                    solver_status=solver.status_name(st))
    if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        pos = {}
        for i, (b, _) in enumerate(cand):
            w, l = b.footprint.width, b.footprint.length
            pos[b.entity_id] = (solver.Value(xs[i]), solver.Value(ys[i]), w, l)
        return ("SAT", pos)
    if st == cp_model.INFEASIBLE:
        return ("UNSAT", None)
    return ("UNKNOWN", None)


PROBE_MODELS = ("item", "position")
SCHEDULERS = ("batch", "queue")


def _class_key(b: Building) -> tuple:
    """Buildings are interchangeable in the placement model only if EVERY
    placement-relevant property matches: size, road-contact edge (composite
    chains) and road level. Size alone is not enough (review 2026-11-11)."""
    return (b.footprint.width, b.footprint.length, b.contact, b.road_level)


def _size_classes(consumers: list[Building]) -> dict[tuple, list[Building]]:
    out: dict[tuple, list[Building]] = {}
    for b in consumers:
        out.setdefault(_class_key(b), []).append(b)
    return out


# Two-lane roads (user-confirmed 2026-11-11): 2x2 tiles, and a road_level-2
# building needs an all-two-lane path to the TH. Modelled here as the layout the
# player uses: ONE tile touching the TH, with the building touching that tile.
# Longer two-lane paths are not modelled (no such skeleton -> UNSAT).
LANE_KEY = (2, 2, "two-lane tile", 2)   # lits key; [0], [1] are the tile size
LANE_PREFIX = "lane2:"                  # positions key prefix for chosen tiles


def _lane_tiles(pattern: Pattern, region: set[Cell]) -> list[tuple[int, int]]:
    """Top-left anchors of 2x2 tiles inside the region, off the TH, with at
    least one cell on the TH border. Tiles may overlap skeleton road cells
    (those just become two-lane)."""
    th = pattern.th
    th_cells, th_border = th.cells(), th.border_cells()
    out = []
    for tx in range(th.x - 2, th.x + th.width + 1):
        for ty in range(th.y - 2, th.y + th.length + 1):
            cells = Footprint(tx, ty, 2, 2).cells()
            if cells <= region and not (cells & th_cells) and (cells & th_border):
                out.append((tx, ty))
    return out


def lane_tiles_of(positions: dict) -> list[tuple[int, int]]:
    return [tuple(v[:2]) for k, v in positions.items()
            if isinstance(k, str) and k.startswith(LANE_PREFIX)]


def _filler_key(b: Building) -> tuple:
    """Class key of a building placed WITHOUT road contact (Phase D). Index 3
    is the road level (0), so the lane checks on key[3] never match it."""
    return (b.footprint.width, b.footprint.length, "filler", 0)


def _position_model(pattern: Pattern, region: set[Cell], consumers: list[Building],
                    needed: dict | None = None, m=None, fillers=None,
                    soft: bool = False, cost: list | None = None,
                    aux: dict | None = None):
    """Position-indexed placement: one boolean per (size class, anchor), a count
    per class, and at most one coverer per cell. Identical buildings have no
    identity here, so the N! permutation symmetry of the item model is gone.

    Measured 2026-11-11 on 11 FR17 skeletons (k=121, 52 identical 3x3s among 77
    consumers): the item model returned UNKNOWN on 11/11 at 30 s x 12 threads;
    this model decided all 11 in 0.1-0.3 s (6 UNSAT, 5 SAT). Same constraints --
    road-adjacent anchor per building, no overlap -- so UNSAT is a proof.

    With `needed` (skeleton-cell booleans), each anchor literal forces at least
    one needed cell on its border, as in minimize_needed. Returns
    (model, {size: [(xy, lit), ...]}, classes) or None if some class has fewer
    anchors than members (trivially UNSAT).

    `soft` (needs `needed`; Q2 superset skeletons): True, or a set of skeleton
    cells. Soft cells are not blocked: each is a road (needed), a building
    cell, or empty -- at most one -- so the cells a superset skeleton does not
    use stay available. True makes every TH-reachable cell soft; a set keeps
    the rest hard (much smaller model: soft cells multiply the anchors). A
    two-lane tile over a soft cell makes it a road too; `cost` receives the
    extra objective terms for such cells (the caller adds them)."""
    if soft and needed is None:
        raise ValueError("soft skeleton cells need `needed`")
    soft_cells = (set(needed) if soft is True else set(soft) & set(needed)) if soft else set()
    blocked = (set(pattern.roads) - soft_cells) | set(pattern.th.cells())
    contact_roads = frozenset(needed) if soft else pattern.roads
    classes = _size_classes(consumers)
    cover: dict[Cell, list] = {}
    lits: dict[tuple, list] = {}
    tiles: list = []                       # [((tx, ty), literal, tile cells)]
    road_at = {c: needed[c] for c in soft_cells}  # soft: the "this cell is road" literal
    if any(key[3] >= 2 for key in classes):
        tile_on: dict[Cell, list] = {}
        tile_xy: dict = {}
        on_skeleton: dict[Cell, list] = {}
        for (tx, ty) in _lane_tiles(pattern, region):
            cells = Footprint(tx, ty, 2, 2).cells()
            u = m.NewBoolVar(f"lane_{tx}_{ty}")
            tiles.append(((tx, ty), u, cells))
            # Off the skeleton, cover already excludes overlapping tiles.
            # On it, a tile can upgrade a road, but never share it with a
            # second 2x2 tile, even if this is a soft road.
            for c in cells & pattern.roads:
                on_skeleton.setdefault(c, []).append(u)
            for c in cells - blocked:      # tile cells off the skeleton occupy space
                if c in soft_cells:
                    tile_on.setdefault(c, []).append(u)
                    tile_xy.setdefault(c, set()).add((tx, ty))
                else:
                    cover.setdefault(c, []).append(u)
        for us in on_skeleton.values():
            if len(us) > 1:
                m.AddAtMostOne(us)
        for c, us in tile_on.items():      # road here if needed OR under a tile
            r = m.NewBoolVar(f"r{c[0]}_{c[1]}")
            m.AddImplication(needed[c], r)
            for u in us:
                m.AddImplication(u, r)
            road_at[c] = r
            if aux is not None:
                aux.setdefault("tile_road", {})[c] = (r, tile_xy[c])
            if cost is not None:
                cost.append(r - needed[c])
        if not tiles:
            return None
        lits[LANE_KEY] = [(xy, u) for xy, u, _ in tiles]
    # Free space and road contact are independent: soft road cells can host
    # buildings, and a two-lane consumer must reach a candidate tile.
    grid = AnchorGrid(*_bbox(region))
    free = grid.mask(region - blocked)
    roads = grid.mask(contact_roads)
    lane_cells = grid.mask(c for _, _, cells in tiles for c in cells)
    tile_users: dict = {}
    for key, members in classes.items():
        w, l = key[0], key[1]
        lane = key[3] >= 2
        opts = grid.cells(grid.adjacent(free, lane_cells if lane else roads, members[0]))
        row = []
        for (x, y) in opts:
            touch = None
            if lane:
                ctc = contact_cells(members[0], x, y)
                users = [(xy, u) for xy, u, cells in tiles if cells & ctc
                         and not (cells & Footprint(x, y, w, l).cells())]
                if not users:
                    continue
                v = m.NewBoolVar(f"z{w}x{l}L_{x}_{y}")
                m.AddBoolOr([u for _, u in users]).OnlyEnforceIf(v)
                for xy, _ in users:
                    tile_users.setdefault(xy, []).append(v)
                row.append(((x, y), v))
                for c in Footprint(x, y, w, l).cells():
                    cover.setdefault(c, []).append(v)
                continue
            if needed is not None:
                touch = [needed[c] for c in contact_cells(members[0], x, y)
                         if c in needed]
                if not touch:
                    continue
            v = m.NewBoolVar(f"z{w}x{l}_{x}_{y}")
            if touch is not None:
                m.AddBoolOr(touch).OnlyEnforceIf(v)
            row.append(((x, y), v))
            for c in Footprint(x, y, w, l).cells():
                cover.setdefault(c, []).append(v)
        if len(row) < len(members):
            return None
        m.Add(sum(v for _, v in row) == len(members))
        lits[key] = row
    # N7: a pinned composite sits at its skeleton's sampled anchor.
    by_id = {b.entity_id: b for b in consumers}
    for eid, x, y in (pattern.params or {}).get("pins", ()):
        v = dict(lits[_class_key(by_id[eid])]).get((x, y))
        if v is None:
            return None   # no road touches it there: trivially UNSAT
        m.Add(v == 1)
    for xy, u, _ in tiles:                 # a tile exists only to serve a building
        m.AddBoolOr(tile_users.get(xy, [])).OnlyEnforceIf(u)
    # Phase D: the buildings that need no road are placed by the model too, so a
    # SAT always leaves them room (dense cities fail filler packing otherwise).
    for b in fillers or ():
        key = _filler_key(b)
        if key in lits:
            classes[key].append(b)
            continue
        row = []
        for (x, y) in grid.cells(grid.fits(free, key[0], key[1])):
            v = m.NewBoolVar(f"f{key[0]}x{key[1]}_{x}_{y}")
            row.append(((x, y), v))
            for c in Footprint(x, y, key[0], key[1]).cells():
                cover.setdefault(c, []).append(v)
        lits[key] = row
        classes[key] = [b]
    for key in lits:
        if key[2] == "filler":
            if len(lits[key]) < len(classes[key]):
                return None
            m.Add(sum(v for _, v in lits[key]) == len(classes[key]))
    for c, v in road_at.items():           # soft: road and building exclude
        cover.setdefault(c, []).append(v)
    for vs in cover.values():
        if len(vs) > 1:
            m.AddAtMostOne(vs)
    return m, lits, classes


def _position_solution(solver, lits, classes) -> dict:
    """Map chosen anchors back to entity ids. Members of a size class are
    interchangeable, so the assignment within a class is arbitrary but
    deterministic (sorted anchors, input order of buildings)."""
    pos = {}
    for size, members in classes.items():
        chosen = sorted(xy for xy, v in lits[size] if solver.Value(v))
        for b, (x, y) in zip(members, chosen):
            pos[b.entity_id] = (x, y, size[0], size[1])
    for i, (tx, ty) in enumerate(sorted(xy for xy, v in lits.get(LANE_KEY, ())
                                        if solver.Value(v))):
        pos[f"{LANE_PREFIX}{i}"] = (tx, ty, 2, 2)
    return pos


def _relax_counts(m, lits, classes) -> int | None:
    """Turn each size class's `sum == n` into `sum <= n` and maximise the total
    placed. Returns that total, or None if the model does not have the expected
    shape (then nothing is changed)."""
    groups = {k: (row, len(classes[k])) for k, row in lits.items() if k != LANE_KEY}
    idx_of = {v.Index(): k for k, (row, _) in groups.items() for _, v in row}
    found = []
    for ct in m.Proto().constraints:
        if not ct.has_linear():
            continue
        vs = list(ct.linear.vars)
        keys = {idx_of.get(v) for v in vs}
        if vs and len(keys) == 1 and None not in keys:
            k = next(iter(keys))
            n = groups[k][1]
            if list(ct.linear.domain) == [n, n] and len(vs) == len(groups[k][0]):
                found.append(ct)
    if len(found) != len(groups):
        return None
    for ct in found:
        ct.linear.domain[0] = 0
    m.Maximize(sum(v for row, _ in groups.values() for _, v in row))
    return sum(n for _, n in groups.values())


def _probe_position(pattern, region, consumers, *, probe_limit, probe_workers=1,
                    solver_overrides=None, diag=None, fillers=None, relaxed=False):
    """Feasibility of one skeleton on the position model.

    `relaxed`: instead of asking for every building at once, maximise how many
    are placed (same model, each class's `== n` relaxed to `<= n`). All placed
    is SAT; a proven optimum below the total is UNSAT, as much a proof as
    before. On big, tight cities the all-or-nothing question stalls: FR24's own
    record network was UNKNOWN after 60 s, the relaxed one OPTIMAL in 3-5 s; on
    FR16/FR17/darkzig it settled 97 of 98 old 30 s UNKNOWNs in ~0.2-1.2 s and
    agreed with every known SAT/UNSAT. Probes that also place decorations
    (`fillers`) keep the plain question."""
    from ortools.sat.python import cp_model
    t0 = time.monotonic()
    built = _position_model(pattern, region, consumers, m=cp_model.CpModel(),
                            fillers=fillers)
    if built is None:
        if diag is not None:
            diag.update(reason="no_anchor", cand_s=round(time.monotonic() - t0, 3),
                        solve_s=0.0, branches=0, conflicts=0)
        return ("UNSAT", None)
    m, lits, classes = built
    total = _relax_counts(m, lits, classes) if relaxed and not fillers else None
    if diag is not None:
        diag.update(cand_s=round(time.monotonic() - t0, 3),
                    opts_total=sum(len(r) for r in lits.values()))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = probe_workers
    solver.parameters.random_seed = 0
    solver.parameters.max_time_in_seconds = probe_limit
    if solver_overrides:
        for key, value in solver_overrides.items():
            setattr(solver.parameters, key, value)
    t1 = time.monotonic()
    if total is None:
        with _cancellable(solver):
            st = solver.Solve(m)
    else:
        class _StopWhenAllPlaced(cp_model.CpSolverSolutionCallback):
            def on_solution_callback(self):
                if self.ObjectiveValue() >= total:
                    self.StopSearch()
        with _cancellable(solver):
            st = solver.Solve(m, _StopWhenAllPlaced())
    if diag is not None:
        branches = solver.NumBranches()
        diag.update(reason="presolve" if branches == 0 else "search",
                    solve_s=round(time.monotonic() - t1, 3), branches=branches,
                    conflicts=solver.NumConflicts(), solver_status=solver.status_name(st))
    if total is not None:
        ok = st in (cp_model.OPTIMAL, cp_model.FEASIBLE)
        placed = int(solver.ObjectiveValue()) if ok else -1
        if diag is not None:
            diag.update(placed=placed, placed_total=total)
        if ok and placed >= total:
            return ("SAT", _position_solution(solver, lits, classes))
        if st in (cp_model.OPTIMAL, cp_model.INFEASIBLE):
            return ("UNSAT", None)
        return ("UNKNOWN", None)
    if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return ("SAT", _position_solution(solver, lits, classes))
    if st == cp_model.INFEASIBLE:
        return ("UNSAT", None)
    return ("UNKNOWN", None)


def skeleton_parents(pattern: Pattern) -> dict[Cell, Cell | None]:
    """BFS parent of every skeleton cell on its path to the Townhall (roots --
    cells touching the TH footprint -- map to None). Cells not reachable from
    the TH are absent."""
    roads = pattern.roads
    th_cells = pattern.th.cells()
    roots = sorted(c for c in roads
                   if any((c[0] + dx, c[1] + dy) in th_cells for dx, dy in _ORTHO))
    parent: dict[Cell, Cell | None] = {r: None for r in roots}
    queue = list(roots)
    i = 0
    while i < len(queue):
        c = queue[i]
        i += 1
        for dx, dy in _ORTHO:
            nb = (c[0] + dx, c[1] + dy)
            if nb in roads and nb not in parent:
                parent[nb] = c
                queue.append(nb)
    return parent


def skeleton_layers(pattern: Pattern) -> dict[Cell, int]:
    """BFS distance of every TH-reachable skeleton cell from the TH border,
    inside the skeleton's own cells (roots = cells touching the TH: 0)."""
    parent = skeleton_parents(pattern)
    dist: dict[Cell, int] = {}
    for c in parent:                      # BFS order: a parent precedes its child
        p = parent[c]
        dist[c] = 0 if p is None else dist[p] + 1
    return dist


# How `needed[c]` is kept connected to the TH in minimize_needed (Q2 step 1).
#  "bfs":     needed[c] => needed[parent(c)], one BFS parent per cell. Exact on
#             trees; on cyclic skeletons it forbids every other route to the TH.
#  "layered": needed[c] => OR(needed[p], p a skeleton neighbour one layer closer
#             to the TH). Sound (distances strictly decrease to a root) and the
#             same as bfs on trees, but still not exact on general graphs: a cell
#             whose only kept route to the TH goes through a cell at the SAME or
#             a LARGER distance is excluded.
#  "flow":    single-commodity flow from the TH border; each needed cell absorbs
#             one unit and flow only crosses needed cells. Exact (any connected
#             needed set is allowed), but O(4k) integer arc variables.
CLOSURES = ("bfs", "layered", "flow")


def _needed_vars(m, pattern: Pattern, closure: str = "bfs", aux: dict | None = None) -> dict:
    """`needed[c]` booleans for the TH-reachable skeleton cells, kept connected
    to the TH by `closure` (see CLOSURES). With "flow", `aux["flows"]` gets the
    arc variables {(p or None for the TH, c): IntVar} (for hinting)."""
    if closure not in CLOSURES:
        raise ValueError(f"closure must be one of {CLOSURES}")
    dist = skeleton_layers(pattern)
    needed = {c: m.NewBoolVar(f"n{c[0]}_{c[1]}") for c in sorted(dist)}

    def nbrs(c):
        return [(c[0] + dx, c[1] + dy) for dx, dy in _ORTHO
                if (c[0] + dx, c[1] + dy) in needed]

    if closure == "bfs":
        for c, p in skeleton_parents(pattern).items():
            if p is not None:
                m.AddImplication(needed[c], needed[p])
    elif closure == "layered":
        for c, d in dist.items():
            if d > 0:
                m.AddBoolOr([needed[p] for p in nbrs(c)
                             if dist[p] == d - 1]).OnlyEnforceIf(needed[c])
    else:
        big = len(needed)
        inflow: dict[Cell, list] = {c: [] for c in needed}
        outflow: dict[Cell, list] = {c: [] for c in needed}
        arcs: dict = {}
        for c in needed:
            if dist[c] == 0:               # arc from the TH (the source)
                f = m.NewIntVar(0, big, f"fs{c[0]}_{c[1]}")
                m.Add(f == 0).OnlyEnforceIf(needed[c].Not())
                inflow[c].append(f)
                arcs[(None, c)] = f
            for p in nbrs(c):              # arc p -> c
                f = m.NewIntVar(0, big, f"f{p[0]}_{p[1]}_{c[0]}_{c[1]}")
                m.Add(f == 0).OnlyEnforceIf(needed[c].Not())
                m.Add(f == 0).OnlyEnforceIf(needed[p].Not())
                inflow[c].append(f)
                outflow[p].append(f)
                arcs[(p, c)] = f
            # redundant but cheap: a kept non-root cell has a kept neighbour
            if dist[c] > 0:
                m.AddBoolOr([needed[p] for p in nbrs(c)]).OnlyEnforceIf(needed[c])
        for c, v in needed.items():
            m.Add(sum(inflow[c]) - sum(outflow[c]) == v)
        if aux is not None:
            aux["flows"] = arcs
    return needed


def _hint_closure(m, needed: dict, hint_roads, aux: dict) -> None:
    """Hint `needed` from a known network; under "flow" also hint a feasible
    flow (BFS tree inside the network, arc value = subtree size), so the hint
    is a COMPLETE solution of the closure and CP-SAT starts from it."""
    arcs = aux.get("flows")
    keep = {c for c in hint_roads if c in needed}
    if arcs is None:
        for c, v in needed.items():
            m.AddHint(v, c in keep)
        return
    succ: dict = {}
    for (p, c) in arcs:
        succ.setdefault(p, []).append(c)
    parent: dict = {}
    order = []
    for c in sorted(succ.get(None, [])):
        if c in keep and c not in parent:
            parent[c] = None
            order.append(c)
    i = 0
    while i < len(order):
        p = order[i]
        i += 1
        for c in sorted(succ.get(p, [])):
            if c in keep and c not in parent:
                parent[c] = p
                order.append(c)
    size = {c: 1 for c in order}
    for c in reversed(order):
        if parent[c] is not None:
            size[parent[c]] += size[c]
    for c, v in needed.items():
        m.AddHint(v, c in parent)
    for (p, c), f in arcs.items():
        m.AddHint(f, size[c] if c in parent and parent[c] == p else 0)


def needed_skeleton_cells(pattern: Pattern, positions: dict) -> int | None:
    """Exact objective of `minimize_needed` for a FIXED placement: the fewest
    skeleton cells, closed under the path to the TH, such that every consumer
    borders at least one of them. Brute force over choices is exponential, so
    this is only for tests on toy instances -- returns None above 12 consumers."""
    parent = skeleton_parents(pattern)
    touch = []
    for (x, y, w, l) in positions.values():
        t = [c for c in Footprint(x, y, w, l).border_cells() if c in parent]
        if not t:
            return None
        touch.append(t)
    if len(touch) > 12:
        return None
    best = None
    for choice in itertools.product(*touch):
        keep: set[Cell] = set()
        for c in choice:
            cur: Cell | None = c
            while cur is not None and cur not in keep:
                keep.add(cur)
                cur = parent[cur]
        if best is None or len(keep) < best:
            best = len(keep)
    return best


def minimize_needed(pattern: Pattern, region: set[Cell], consumers: list[Building],
                    positions: dict, *, limit: float, workers: int = 1,
                    seed: int = 0, diag: dict | None = None,
                    model: str = "item", fillers=None, closure: str = "bfs",
                    soft: bool = False, hint_roads=None,
                    max_anchors: int | None = None) -> dict | None:
    """Re-place the consumers on `pattern` minimizing the skeleton cells they
    actually NEED, hinted from a known-feasible `positions` (from `probe`).

    Why: `probe` is pure feasibility, so the routed road count is whatever the
    first satisfying placement happens to give -- up to 10 roads of spread on
    one skeleton (lessons 2026-07-22). The objective here is exact for the
    skeleton: `needed[c]` booleans closed under the BFS parent toward the TH,
    and each anchor option forces >= 1 needed cell on its border. `route()`
    searches all free cells, so it can only match or beat this count.

    Cold, the one-hot model did not find a first solution in 120 s on darkzig;
    hinted, it improves immediately (2026-11-11: every stored record beaten,
    darkzig 94 -> 91 and 97 -> 90, FR16 76 -> 71). Hence two phases: the cheap
    table-constraint `probe` finds feasibility, this pushes quality.

    The 2026-07-21 study that closed this lever measured proxy P2, which kept
    EVERY touched cell -- in a dense packing that is always k, so it could not
    correlate. That is a different (degenerate) quantity from this objective.

    `closure` picks how needed cells stay connected to the TH (CLOSURES).
    `soft` (position model only, Q2 superset skeletons; True or a set of
    cells): a soft skeleton cell that is not needed may hold a building, so a
    superset skeleton costs no space for the cells the solution does not use.
    `hint_roads`: skeleton cells to hint as needed (e.g. the hint placement's
    own network); under closure "flow" a matching flow is hinted too, so a
    connected `hint_roads` makes the hint a complete solution. `max_anchors`:
    return None (diag status SKIP_CAPS) instead of solving a bigger model.

    Returns new positions, or None if the solver produced nothing (the caller
    keeps the hint placement, so this can never lose a feasible result)."""
    from ortools.sat.python import cp_model

    blocked = set(pattern.roads) | set(pattern.th.cells())
    m = cp_model.CpModel()
    aux: dict = {}
    needed = _needed_vars(m, pattern, closure, aux)
    if model == "position":
        return _minimize_needed_position(m, needed, pattern, region, consumers,
                                         positions, limit, workers, seed, diag, fillers,
                                         soft=soft, hint_roads=hint_roads,
                                         max_anchors=max_anchors, aux=aux)
    if soft:
        raise ValueError("soft skeleton cells need model='position'")
    x0b, y0b, x1b, y1b = _bbox(region)
    xiv, yiv, lits = [], [], []
    for i, b in enumerate(consumers):
        w, l = b.footprint.width, b.footprint.length
        opts = _anchor_candidates(b, region, blocked, pattern.roads)
        hint_xy = tuple(positions[b.entity_id][:2])
        ol = []
        for (x, y) in opts:
            touch = [needed[c] for c in contact_cells(b, x, y) if c in needed]
            if not touch:
                continue  # borders only TH-unreachable skeleton cells
            o = m.NewBoolVar(f"o{i}_{x}_{y}")
            m.AddBoolOr(touch).OnlyEnforceIf(o)
            m.AddHint(o, (x, y) == hint_xy)
            ol.append(((x, y), o))
        if not ol:
            return None
        m.AddExactlyOne([o for _, o in ol])
        xv = m.NewIntVar(x0b, x1b, f"x{i}")
        yv = m.NewIntVar(y0b, y1b, f"y{i}")
        m.Add(xv == sum(xy[0] * o for xy, o in ol))
        m.Add(yv == sum(xy[1] * o for xy, o in ol))
        xiv.append(m.NewFixedSizeIntervalVar(xv, w, f"xi{i}"))
        yiv.append(m.NewFixedSizeIntervalVar(yv, l, f"yi{i}"))
        lits.append((b, ol))
    m.AddNoOverlap2D(xiv, yiv)
    m.Minimize(sum(needed.values()))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = workers
    solver.parameters.random_seed = seed
    solver.parameters.max_time_in_seconds = limit
    t0 = time.monotonic()
    with _cancellable(solver):
        st = solver.Solve(m)
    ok = st in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    if diag is not None:
        diag.update(objective_status=solver.status_name(st),
                    objective_s=round(time.monotonic() - t0, 3),
                    objective=solver.ObjectiveValue() if ok else None,
                    objective_bound=solver.BestObjectiveBound() if ok else None)
    if not ok:
        return None
    if diag is not None:
        diag["witness"] = frozenset(c for c, v in needed.items() if solver.Value(v))
    out = {}
    for b, ol in lits:
        for xy, o in ol:
            if solver.Value(o):
                out[b.entity_id] = (xy[0], xy[1], b.footprint.width, b.footprint.length)
                break
    return out


def _minimize_needed_position(m, needed, pattern, region, consumers, positions,
                              limit, workers, seed, diag, fillers=None,
                              soft=False, hint_roads=None, max_anchors=None, aux=None):
    from ortools.sat.python import cp_model
    extra: list = []
    built = _position_model(pattern, region, consumers, needed=needed, m=m,
                            fillers=fillers, soft=soft, cost=extra, aux=aux)
    if built is None:
        if diag is not None:
            diag["objective_status"] = "NO_ANCHOR"
        return None
    m, lits, classes = built
    anchors = sum(len(r) for r in lits.values())
    if diag is not None:
        diag["model_size"] = {"needed": len(needed), "anchors": anchors}
    if max_anchors is not None and anchors > max_anchors:
        if diag is not None:
            diag["objective_status"] = "SKIP_CAPS"
        return None
    used = {(x, y, w, l) for (x, y, w, l) in positions.values()}
    hint_fillers = any(b.entity_id in positions for b in fillers or ())
    for key, row in lits.items():
        if key[2] == "filler" and not hint_fillers:
            continue                       # no known filler placement to hint
        w, l = key[0], key[1]
        for (x, y), v in row:
            m.AddHint(v, (x, y, w, l) in used)
    if hint_roads is not None:
        _hint_closure(m, needed, hint_roads, aux or {})
        tiles = {xy for xy, v in lits.get(LANE_KEY, ())
                 if (xy[0], xy[1], 2, 2) in used}
        for c, (r, us_xy) in (aux or {}).get("tile_road", {}).items():
            m.AddHint(r, c in hint_roads or bool(us_xy & tiles))
    # a two-lane tile's cells off the skeleton are extra road
    on_skel = set(pattern.roads)
    tile_cost = [len(Footprint(x, y, 2, 2).cells() - on_skel) * u
                 for (x, y), u in lits.get(LANE_KEY, ())]
    m.Minimize(sum(needed.values()) + sum(tile_cost) + sum(extra))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = workers
    solver.parameters.random_seed = seed
    solver.parameters.max_time_in_seconds = limit
    t0 = time.monotonic()
    cb = None
    if diag is not None and isinstance(diag.get("trail"), list):
        # Q4: every improving solution as (objective, positions, witness), so a caller
        # can fall back to a less tight one (e.g. when the fillers do not fit)
        trail = diag["trail"]

        class _Trail(cp_model.CpSolverSolutionCallback):
            def on_solution_callback(self):
                trail.append((self.ObjectiveValue(),
                              _position_solution(self, lits, classes),
                              frozenset(c for c, v in needed.items() if self.Value(v))))
        cb = _Trail()
    with _cancellable(solver):
        st = solver.Solve(m, cb)
    ok = st in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    if diag is not None:
        diag.update(objective_status=solver.status_name(st),
                    objective_s=round(time.monotonic() - t0, 3),
                    objective=solver.ObjectiveValue() if ok else None,
                    objective_bound=solver.BestObjectiveBound() if ok else None)
    if not ok:
        return None
    if diag is not None:  # the selected forest (Codex T1); tile cells are in positions
        diag["witness"] = frozenset(c for c, v in needed.items() if solver.Value(v))
    return _position_solution(solver, lits, classes)


def _place_fillers(grid: Grid, fillers: list[Building], cand: Layout) -> list[Building]:
    """Pack the non-road-needing buildings into whatever the consumers left.

    Returns the ones that did not fit (empty list == success). Appends the
    placed ones to `cand.buildings`.

    Best fit recovered 6 of 12 otherwise failed FR16 layouts. Keep going after
    a miss so the caller can report every unplaced building. Each score is a
    count of neighbouring cells, including repeated contact with one building.
    """
    if not fillers:
        return []
    unplaced: list[Building] = []
    # Same size: one building type after another, most common first, so the
    # tie-break below can grow blocks of identical buildings.
    count = collections.Counter(b.cityentity_id for b in fillers)
    order = sorted(fillers, key=lambda b: (-(b.footprint.width * b.footprint.length),
                                           b.footprint.width, b.footprint.length,
                                           -count[b.cityentity_id], b.cityentity_id))
    board = AnchorGrid(0, 0, grid.width - 1, grid.height - 1)
    free = board.mask((x, y) for y in range(grid.height) for x in range(grid.width)
                      if grid.is_available((x, y)))
    by_type = collections.defaultdict(int)
    by_size = collections.defaultdict(int)

    def remember(b: Building) -> int:
        cells = board.mask(b.footprint.cells())
        by_type[b.cityentity_id] |= cells
        by_size[b.footprint.width, b.footprint.length] |= cells
        return cells

    for p in cand.buildings:
        remember(p)
    for b in order:
        bw, bl = b.footprint.width, b.footprint.length
        best = board.fits(free, bw, bl)
        if not best:
            unplaced.append(b)
            continue
        # Most enclosed first, then neighbours of the same type, then size.
        # The first remaining bit breaks exact ties in the old scan order.
        border = Footprint(0, 0, bw, bl).border_cells()
        best = board.most_contacts(best, ~free, border)
        best = board.most_contacts(best, by_type[b.cityentity_id] & ~free, border)
        best = board.most_contacts(best, by_size[bw, bl] & ~free, border)
        x, y = next(board.cells(best))
        grid.occupy(x, y, bw, bl)
        nb = replace(b, footprint=Footprint(x, y, bw, bl))
        cand.buildings.append(nb)
        free &= ~remember(nb)
    return unplaced


def witness_network(cand: Layout, witness, fixed: dict | None) -> dict | None:
    """The probe's skeleton or the objective's forest as a network for `cand`:
    the supplied cells at level 1 plus the fixed two-lane tiles, pruned like
    route() output. None unless it is a legal network for `cand` (every cell in
    the region and off every footprint, every consumer served from the TH)."""
    if not witness:
        return None
    occupied = set()
    for b in cand.buildings:
        occupied |= b.footprint.cells()
    roads = {c: 1 for c in witness}
    roads.update(fixed or {})
    if any(c in occupied or c not in cand.region.cells for c in roads):
        return None
    roads = _prune(cand, roads, keep=set(fixed or ()))
    if not is_valid(Layout(cand.region, cand.buildings, cand.townhall, roads)):
        return None
    return roads


def validate(layout_src: Layout, pattern: Pattern, positions: dict,
             exact_repair: float = 0.0, exact_workers: int = 8,
             exact_objective: str = "count",
             diag: dict | None = None, witness=None, *,
             try_pattern: bool = False) -> tuple[str, Layout | None, int]:
    """Turn a SAT consumer placement into a full, legal layout.

    `diag`, if given, is filled with how the filler stage went -- `placed`,
    `total` and the names of what did not fit. `_place_fillers` never exits
    early, so on failure this is a real "placed N of M" rather than a bare
    rejection, and the webapp can say which buildings had nowhere to go.

    `exact_repair` > 0 gives the CP-SAT filler packer that many seconds to
    rescue layouts the greedy packer cannot finish. It runs *only* on layouts
    that would otherwise be thrown away as SAT_FILLER_FAIL, and is hinted with
    the greedy packing so it can never do worse. See foeopt/exact_packing.py.

    `try_pattern`: before the objective runs, the original skeleton already
    serves the placement. Pruning it can beat rebuilding routes from scratch.
    `witness`: the skeleton cells `minimize_needed` selected. When
    their pruned network is legal and SMALLER than the greedy route, it is
    tried first and the greedy route is the fallback if its fillers fail
    (a smaller network is not always more packable). Measured 2026-11-12: the
    witness is never larger, and smaller by 1-3 roads in ~10% of darkzig/FR17
    objective solves (the earlier "1.3 roads" gap was mostly 2x2 tile cells the
    objective does not count).
    """
    consumers = layout_src.road_needing()
    fillers = [b for b in layout_src.buildings
               if not b.needs_road and not b.is_townhall]
    placed = []
    for b in consumers:
        x, y, w, l = positions[b.entity_id]
        placed.append(replace(b, footprint=Footprint(x, y, w, l)))
    # Composite chains become their real members before routing: the router
    # and validators only ever see real buildings (foeopt/chains.py).
    # Phase D: fillers the model already placed are obstacles for the router and
    # are not repacked; only the rest go through _place_fillers.
    preplaced = [replace(b, footprint=Footprint(*positions[b.entity_id]))
                 for b in fillers if b.entity_id in positions]
    fillers = [b for b in fillers if b.entity_id not in positions]
    placed = expand_buildings(placed) + preplaced
    th = replace(layout_src.townhall, footprint=pattern.th)
    cand = Layout(layout_src.region, [th, *placed], th, {})
    # Two-lane buildings: the placement's chosen 2x2 tiles are fixed level-2
    # roads; with none chosen, route() refuses rather than fake a 1x1 tile.
    fixed = None
    if any(b.road_level >= 2 for b in placed if b.needs_road):
        tiles = lane_tiles_of(positions)
        fixed = {c: 2 for tx, ty in tiles for c in Footprint(tx, ty, 2, 2).cells()}
        if len(fixed) != 4 * len(tiles):
            return ("INVALID", None, 0)  # overlapping tiles in a saved placement
    t_route = time.monotonic()
    try:
        roads = route(cand, fixed=fixed)
    except RouteError:
        roads = None
    finally:
        if diag is not None:
            diag["route_s"] = time.monotonic() - t_route
    networks = [] if roads is None else [roads]
    use_pattern = try_pattern and witness is None
    if use_pattern:
        witness = pattern.roads
    wnet = witness_network(cand, witness, fixed) if witness is not None else None
    if wnet is not None and (roads is None or len(wnet) < len(roads)):
        networks.insert(0, wnet)
    if diag is not None and witness is not None:
        diag["witness_roads"] = None if wnet is None else len(wnet)
        diag["greedy_roads"] = None if roads is None else len(roads)
    if not networks:
        return ("ROUTE_FAIL", None, 0)
    if roads is not None and not is_valid(Layout(cand.region, cand.buildings, th, roads)):
        networks.remove(roads)
        if not networks:
            return ("INVALID", None, 0)
    result = None
    for net in networks:
        # The extra probe candidate only gets the fast packer. If it fails,
        # keep the entire exact-repair budget for the original route.
        quick = use_pattern and net is wnet and len(networks) > 1
        result = _finish_layout(layout_src, cand, th, placed, fillers, net,
                                0.0 if quick else exact_repair, exact_workers, exact_objective, diag)
        if result[0] == "OK":
            if diag is not None and witness is not None:
                diag["witness_used"] = net is wnet
            break
    return result


def _finish_layout(layout_src, cand, th, placed, fillers, roads, exact_repair,
                   exact_workers, exact_objective, diag):
    """Pack the fillers around one road network (validate's second half)."""
    cand = Layout(cand.region, list(cand.buildings), th, roads)
    region = set(layout_src.region.cells)
    x0, y0, x1, y1 = _bbox(region)
    w, h = x1 + 1, y1 + 1
    occupied = set(roads) | set(th.footprint.cells())
    for b in placed:
        occupied |= b.footprint.cells()
    free = region - occupied
    grid = Grid(w, h, {(x, y) for x in range(w) for y in range(h)} - free)
    n_before = len(cand.buildings)
    t_fill = time.monotonic()
    unplaced = _place_fillers(grid, fillers, cand)
    if diag is not None:
        diag["fillers_s"] = time.monotonic() - t_fill
    if unplaced and exact_repair > 0:
        t_rep = time.monotonic()
        hint = [(b, b.footprint.x, b.footprint.y)
                for b in cand.buildings[n_before:]]
        placements, still = exact_pack(free, w, h, fillers, exact_repair,
                                       workers=exact_workers, hint=hint,
                                       objective=exact_objective)
        if len(still) < len(unplaced):
            del cand.buildings[n_before:]
            cand.buildings.extend(apply_placements(placements))
            unplaced = still
        if diag is not None:
            diag["repair_s"] = time.monotonic() - t_rep
    if diag is not None:
        diag["fillers_total"] = len(fillers)
        diag["fillers_placed"] = len(fillers) - len(unplaced)
        diag["unplaced"] = sorted(b.name for b in unplaced)
        diag["repair_ran"] = bool(exact_repair > 0)
    if unplaced:
        return ("SAT_FILLER_FAIL", None, len(roads))
    cand.buildings = expand_buildings(cand.buildings)
    bad = rotated_buildings(cand, canonical_dims(expand(layout_src)))
    if bad:
        return ("SAT_ROTATED", None, len(roads))
    return ("OK", cand, len(roads))


# --- cooperative cancellation (scheduler="queue") ----------------------------
# Every CP-SAT solve of a probe task registers here while it runs, so a watcher
# thread in a work-queue worker can stop it (CpSolver.stop_search is documented
# as asynchronous and thread-safe) instead of the parent killing the process.
# Outside a work-queue worker nothing ever calls _stop_active_solvers(), so the
# registry is inert.
_ACTIVE_SOLVERS: set = set()
_SOLVER_LOCK = threading.Lock()


@contextmanager
def _cancellable(solver):
    with _SOLVER_LOCK:
        _ACTIVE_SOLVERS.add(solver)
    try:
        yield solver
    finally:
        with _SOLVER_LOCK:
            _ACTIVE_SOLVERS.discard(solver)


def _stop_active_solvers() -> int:
    with _SOLVER_LOCK:
        solvers = list(_ACTIVE_SOLVERS)
    for solver in solvers:
        solver.stop_search()
    return len(solvers)


# The task being run by a work-queue worker, or None (batch pool / sequential
# path: _run_probe then behaves exactly as before). Keys: "deadline" (the
# level's effective deadline; every solve is clamped to it), "stopped"
# (callable -> bool: the run's cooperative stop flag) and "early" (None, or a
# callable(achieved, layout, pos) that publishes the validated probe layout
# before the in-walk objective runs -- option early_publish, backlog S3).
_TASK_CTX: dict | None = None
PROBE_MIN_S = 0.2  # a queue task with less time than this left is not started


_WORKER_LAYOUT: Layout | None = None
_WORKER_PROBE_LIMIT: float = 30.0
_WORKER_PROBE_WORKERS: int = 1
_WORKER_SYMMETRY_BREAKING: bool = False
_WORKER_HINTS: dict[int, tuple[int, int]] | None = None
_WORKER_STUB_PRIORITY: bool = False
_WORKER_SOLVER_OVERRIDES: dict[str, object] | None = None
_WORKER_EXACT_REPAIR: float = 0.0
_WORKER_OBJECTIVE_LIMIT: float = 0.0
# Below this many banded skeletons a level is topped up with unbanded ones.
BAND_MIN_PATTERNS = 10
_WORKER_MODEL: str = "item"
_WORKER_ROAD_WITNESS: bool = False  # also try the probe and objective networks
_WORKER_FILLERS_IN_MODEL: bool = False  # Phase D: the position model places fillers too
_WORKER_RELAXED: bool = False  # position probe maximises the buildings placed (relaxed_probe)
# Seconds kept back for validate() after the objective solve, and the smallest
# objective budget worth starting (hinted, it improves within seconds).
OBJECTIVE_MARGIN_S = 3.0
PHASES = ("seed", "rebased_first", "walk", "objective_polish", "union_polish", "rebased_polish",
          "mutation_polish", "seed_polish", "exact")   # names run()'s on_phase reports
BOUNDARY_LEVELS = 4        # levels probed below the walk's lowest when nothing was feasible
EXACT_FINISH_S = 10.0      # exact_route cap on the final layout
EXACT_FINISH_MIN_S = 1.0  # below this, skip exact finish rather than start it
OBJECTIVE_MIN_S = 2.0


def _worker_init(layout: Layout, probe_limit: float, probe_workers: int,
                 symmetry_breaking: bool = False, hints=None,
                 stub_priority: bool = False,
                 solver_overrides: dict[str, object] | None = None,
                 exact_repair: float = 0.0, objective_limit: float = 0.0,
                 model: str = "item", road_witness: bool = False,
                 fillers_in_model: bool = False, relaxed_probe: bool = False) -> None:
    global _WORKER_LAYOUT, _WORKER_PROBE_LIMIT, _WORKER_PROBE_WORKERS, _WORKER_RELAXED
    global _WORKER_SYMMETRY_BREAKING, _WORKER_HINTS, _WORKER_STUB_PRIORITY
    global _WORKER_SOLVER_OVERRIDES, _WORKER_EXACT_REPAIR, _WORKER_OBJECTIVE_LIMIT
    global _WORKER_MODEL, _WORKER_ROAD_WITNESS, _WORKER_FILLERS_IN_MODEL
    _WORKER_MODEL = model
    _WORKER_ROAD_WITNESS = road_witness
    _WORKER_FILLERS_IN_MODEL = fillers_in_model
    _WORKER_RELAXED = relaxed_probe
    _WORKER_LAYOUT = layout
    _WORKER_PROBE_LIMIT = probe_limit
    _WORKER_PROBE_WORKERS = probe_workers
    _WORKER_SYMMETRY_BREAKING = symmetry_breaking
    _WORKER_HINTS = hints
    _WORKER_STUB_PRIORITY = stub_priority
    _WORKER_SOLVER_OVERRIDES = solver_overrides
    _WORKER_EXACT_REPAIR = exact_repair
    _WORKER_OBJECTIVE_LIMIT = objective_limit


def model_fillers(layout: Layout, on: bool, model: str) -> list[Building] | None:
    """The buildings the position model places without road contact (Phase D),
    or None when that mode is off (or the item model is used)."""
    if not on or model != "position":
        return None
    return [b for b in layout.buildings if not b.needs_road and not b.is_townhall]


def _run_probe(payload: tuple) -> dict:
    pat, k, pat_index = payload[:3]
    deadline = payload[3] if len(payload) > 3 else None
    layout = _WORKER_LAYOUT
    region = set(layout.region.cells)
    consumers = layout.road_needing()
    mfill = model_fillers(layout, _WORKER_FILLERS_IN_MODEL, _WORKER_MODEL)
    t0 = time.monotonic()
    # scheduler="queue" only (None otherwise, and then nothing below changes):
    # every solve is clamped to the level's deadline instead of being killed
    # with its process, and the stop flag is honoured between phases.
    ctx = _TASK_CTX
    plimit = _WORKER_PROBE_LIMIT
    if ctx is not None:
        plimit = min(plimit, ctx["deadline"] - t0)
        if plimit < PROBE_MIN_S or ctx["stopped"]():
            return _cancelled_result(pat, k, pat_index, t0, {})
    pdiag: dict = {}
    st, pos = probe(pat, region, consumers,
                   probe_limit=plimit,
                   probe_workers=_WORKER_PROBE_WORKERS,
                   symmetry_breaking=_WORKER_SYMMETRY_BREAKING,
                   hints=_WORKER_HINTS,
                   stub_priority=_WORKER_STUB_PRIORITY,
                   solver_overrides=_WORKER_SOLVER_OVERRIDES,
                   diag=pdiag,
                   # only when non-default: the item-model call stays identical
                   **({"model": _WORKER_MODEL} if _WORKER_MODEL != "item" else {}),
                   **({"fillers": mfill} if mfill is not None else {}),
                   **({"relaxed": True} if _WORKER_RELAXED else {}))
    secs = round(time.monotonic() - t0, 1)
    # Phase timings travel back with the result (worker seconds; see profiling.py).
    phases = {"probe_total": time.monotonic() - t0,
              "probe_build": pdiag.get("cand_s", 0.0), "probe_solve": pdiag.get("solve_s", 0.0),
              f"probe_{st.lower()}": time.monotonic() - t0}
    if (ctx is not None and st == "UNKNOWN"
            and (plimit < _WORKER_PROBE_LIMIT or ctx["stopped"]())):
        # Cut short by the deadline or a stop, not by its own limit: no more
        # evidence about the pattern than a probe that never ran (the batch
        # scheduler loses the same probe to pool.terminate()).
        return _cancelled_result(pat, k, pat_index, t0, phases)
    if st != "SAT":
        phases["task_total"] = time.monotonic() - t0
        return {"k": k, "params": pat.params, "status": st,
                "achieved": None, "secs": secs, "layout": None,
                "pat_index": pat_index, "pos": None, "phases": phases}
    # Clamped to one probe's own limit so a rescue can at worst DOUBLE the cost
    # of the probe that produced it. The repair is charged per rescued layout,
    # not once per run, so an unclamped value would let N filler failures add
    # N x exact_repair seconds to the box -- the same defect class as the
    # seed_polish overrun (tasks/lessons.md 2026-07-30).
    vdiag: dict = {}
    t_val = time.monotonic()
    vstat, vlay, achieved = validate(
        layout, pat, pos,
        exact_repair=_repair_limit(ctx),
        exact_workers=_WORKER_PROBE_WORKERS, diag=vdiag,
        try_pattern=_WORKER_ROAD_WITNESS)
    phases["validate_total"] = time.monotonic() - t_val
    for key in ("route_s", "fillers_s", "repair_s"):
        if key in vdiag:
            phases["validate_" + key[:-2]] = vdiag[key]
    if ctx is not None and ctx.get("early") is not None and vstat == "OK":
        # early_publish: the probe's own placement passed the same validate()
        # as every published layout, so it can be shown now rather than after
        # the objective has held this worker for up to objective_limit.
        ctx["early"](achieved, vlay, pos)
    objective_cmp = None
    # Clamped to one probe's own limit, for the same reason as exact_repair
    # above (charged per SAT, an unclamped value lets N SATs add N x limit),
    # AND to the caller's deadline less a margin for validate(): a result that
    # arrives after the deadline is thrown away with the pool.
    olimit = min(_WORKER_OBJECTIVE_LIMIT, _WORKER_PROBE_LIMIT)
    if deadline is not None:
        olimit = min(olimit, deadline - time.monotonic() - OBJECTIVE_MARGIN_S)
    if (_WORKER_OBJECTIVE_LIMIT > 0 and olimit >= OBJECTIVE_MIN_S
            and not (ctx is not None and ctx["stopped"]())):
        odiag: dict = {}
        t_obj = time.monotonic()
        opos = minimize_needed(pat, region, consumers, pos, limit=olimit,
                               workers=_WORKER_PROBE_WORKERS, diag=odiag,
                               model=_WORKER_MODEL,
                               **({"fillers": mfill} if mfill is not None else {}))
        obj_total = time.monotonic() - t_obj
        phases["objective_total"] = obj_total
        phases["objective_solve"] = odiag.get("objective_s", 0.0)
        phases["objective_build"] = max(0.0, obj_total - odiag.get("objective_s", 0.0))
        if opos is not None:
            t_val2 = time.monotonic()
            ostat, olay, oach = validate(
                layout, pat, opos,
                exact_repair=_repair_limit(ctx),
                exact_workers=_WORKER_PROBE_WORKERS,
                witness=odiag.get("witness") if _WORKER_ROAD_WITNESS else None)
            phases["objective_validate"] = time.monotonic() - t_val2
            if ostat == "OK":
                objective_cmp = (odiag.get("objective"), oach,
                                 achieved if vstat == "OK" else None)
            # Keep the better LEGAL layout; the feasibility one is never lost.
            if ostat == "OK" and (vstat != "OK" or oach < achieved):
                vstat, vlay, achieved, pos = ostat, olay, oach, opos
        secs = round(time.monotonic() - t0, 1)
    phases["worker_total"] = time.monotonic() - t0
    phases["task_total"] = phases["worker_total"]
    if vstat == "OK":
        return {"k": k, "params": pat.params, "status": "SAT",
                "achieved": achieved, "secs": secs, "layout": vlay,
                "pat_index": pat_index, "pos": pos, "phases": phases,
                "objective_cmp": objective_cmp}
    return {"k": k, "params": pat.params, "status": vstat,
            "achieved": None, "secs": secs, "layout": None, "filler": vdiag,
            "pat_index": pat_index, "pos": pos, "phases": phases,
            "objective_cmp": objective_cmp}


def _repair_limit(ctx) -> float:
    """exact_repair budget for one validate(): clamped to one probe's limit
    (see _run_probe) and, for a queue task, to the time left before its
    deadline -- nothing kills it there, so it must stop by itself."""
    limit = min(_WORKER_EXACT_REPAIR, _WORKER_PROBE_LIMIT)
    if ctx is not None:
        limit = min(limit, max(0.0, ctx["deadline"] - time.monotonic()))
    return limit


def _cancelled_result(pat, k, pat_index, t0, phases) -> dict:
    """A queue task stopped (or never started) because its level's deadline
    passed or the run was stopped. It carries no evidence about the pattern:
    the parent neither logs it nor counts it as probed, so the level classifies
    exactly as if the task had been dropped (UNDERSAMPLED)."""
    phases = dict(phases)
    phases["task_total"] = time.monotonic() - t0
    return {"k": k, "params": pat.params, "status": "CANCELLED", "achieved": None,
            "secs": round(time.monotonic() - t0, 1), "layout": None,
            "pat_index": pat_index, "pos": None, "phases": phases}


def _run_probe_seq(payload: tuple) -> dict:
    global _WORKER_LAYOUT, _WORKER_PROBE_LIMIT, _WORKER_PROBE_WORKERS
    global _WORKER_SYMMETRY_BREAKING, _WORKER_HINTS, _WORKER_STUB_PRIORITY
    global _WORKER_SOLVER_OVERRIDES, _WORKER_EXACT_REPAIR, _WORKER_OBJECTIVE_LIMIT
    global _WORKER_MODEL, _WORKER_ROAD_WITNESS, _WORKER_FILLERS_IN_MODEL, _WORKER_RELAXED
    pat, k, layout, probe_limit, probe_workers, *rest = payload
    _WORKER_LAYOUT = layout
    _WORKER_PROBE_LIMIT = probe_limit
    _WORKER_PROBE_WORKERS = probe_workers
    _WORKER_SYMMETRY_BREAKING = rest[0] if rest else False
    _WORKER_HINTS = rest[1] if len(rest) > 1 else None
    _WORKER_STUB_PRIORITY = rest[2] if len(rest) > 2 else False
    _WORKER_SOLVER_OVERRIDES = rest[3] if len(rest) > 3 else None
    _WORKER_EXACT_REPAIR = rest[4] if len(rest) > 4 else 0.0
    _WORKER_OBJECTIVE_LIMIT = rest[5] if len(rest) > 5 else 0.0
    # Only forwarded when the objective is on: off stays byte-identical.
    deadline = rest[6] if len(rest) > 6 and _WORKER_OBJECTIVE_LIMIT > 0 else None
    _WORKER_MODEL = rest[7] if len(rest) > 7 else "item"
    _WORKER_ROAD_WITNESS = rest[8] if len(rest) > 8 else False
    _WORKER_FILLERS_IN_MODEL = rest[9] if len(rest) > 9 else False
    _WORKER_RELAXED = rest[10] if len(rest) > 10 else False
    try:
        return _run_probe((pat, k, 0) if deadline is None else (pat, k, 0, deadline))
    finally:
        _WORKER_LAYOUT = None
        _WORKER_ROAD_WITNESS = False
        _WORKER_FILLERS_IN_MODEL = False
        _WORKER_RELAXED = False

LEVEL_STATUSES = ("FEASIBLE", "INFEASIBLE", "INCONCLUSIVE", "UNDERSAMPLED")


def _sample_counts(st):
    # The queue only needs counts once each task owns its pattern.
    if "sample_counts" in st:
        return st["sample_counts"]
    return len(st["pats"]), len(st["surviving"])


def classify_level(st: dict) -> tuple[str, int | None]:
    """Four outcomes, distinguished by WHY no layout was found.

    The distinction is not cosmetic. Before 2026-08-03 a level that was
    never probed -- or barely probed -- reported INFEASIBLE, because it had
    seen no non-proof failure to contradict it. When the deadline fires the
    pool terminates and *every* level is classified, so levels with ZERO
    probes were reporting a refutation on no evidence whatsoever. That
    produced two wrong conclusions in tasks/remaining-work.md, and made the
    same k on FR17 read FEASIBLE, INCONCLUSIVE or INFEASIBLE depending only
    on the order the walk happened to reach it (section 9).

      FEASIBLE      a legal layout was found.
      INFEASIBLE    every surviving pattern was probed and refuted. Still
                    only a statement about THIS SAMPLE, never about the
                    family -- but it is at least exhaustive over the sample.
      INCONCLUSIVE  fully probed, but some probes came back undecided
                    (UNKNOWN/ROUTE_FAIL/...). Act on it by raising
                    `probe_limit`: the solver ran out of time per pattern.
      UNDERSAMPLED  the sample was not finished. Says nothing at all about
                    feasibility. Act on it by raising `time_box`.
    """
    if st["best_achieved"] is not None:
        return ("FEASIBLE", st["best_achieved"])
    if st.get("generation_cut"):
        return ("UNDERSAMPLED", None)
    generated, surviving = _sample_counts(st)
    if not generated:
        return ("INCONCLUSIVE", None)
    if st["order"] < surviving:
        return ("UNDERSAMPLED", None)
    return ("INCONCLUSIVE" if st["saw_nonproof_failure"] else "INFEASIBLE", None)



def _fill_coverage(state: dict, ks, coverage: dict | None) -> None:
    """How much of each level's sample actually got probed.

    Without this a caller cannot tell an exhaustive negative from a level that
    the deadline cut off after two patterns -- which is exactly the confusion
    UNDERSAMPLED exists to remove.
    """
    if coverage is None:
        return
    for k in ks:
        st = state.get(k)
        if st is None:
            continue
        generated, surviving = _sample_counts(st)
        coverage[k] = {"generated": generated, "surviving": surviving,
                       "probed": min(st["order"], surviving)}


def new_filler_stats() -> dict:
    """Running tally of the SAT_FILLER_FAIL population for one run."""
    return {"failures": 0, "placed": 0, "total": 0, "worst": None,
            "by_building": {}}


def summarise_fillers(fs: dict) -> dict | None:
    """Human-facing summary, or None when no layout died this way."""
    if not fs or not fs["failures"]:
        return None
    worst_names = sorted(fs["by_building"].items(), key=lambda kv: -kv[1])[:5]
    return {
        "failures": fs["failures"],
        "mean_placed": round(fs["placed"] / fs["failures"], 1),
        "mean_total": round(fs["total"] / fs["failures"], 1),
        "worst_placed": fs["worst"],
        "top_unplaced": [{"name": n, "times": c} for n, c in worst_names],
    }


def _effective_deadline(params) -> float:
    """The walk deadline, capped by the current level slice if one is set.

    A slice caps ONE probing call, so one level cannot eat the whole box.
    Measured on FR17 at k_start=117: the first level alone could consume 525 s
    of a 600 s box (35 patterns x 90 s / 6 workers) and then return
    INCONCLUSIVE, leaving every later level with one probe or none."""
    slice_deadline = getattr(params, "slice_deadline", None)
    return (params.deadline if slice_deadline is None
            else min(params.deadline, slice_deadline))


class _GenerationStopped(Exception):
    """Unwind a nested pattern draw without returning a partial sample."""


def _generate_levels(layout, region, consumers, ks, rng, params, log, *,
                     scorer=None, score_threshold=None, should_stop=None) -> dict[int, dict]:
    """Generate + prefilter (+ score) every level of `ks`, in order, against
    the shared `rng`: the per-level probing state both schedulers consume."""
    th = layout.townhall.footprint
    th_mode = getattr(params, "th_anchors", "coarse")
    family = getattr(params, "pattern_family", "comb")
    gen_fn = _pattern_generator(family)

    # Fillers occupy region cells too; without them the prefilter's area check
    # passes patterns with no room for everything, which then burn a full probe
    # before failing as SAT_FILLER_FAIL. (Documented as shipped 2026-07-31 but
    # never passed on this, the production path, until 2026-11-11.)
    fillers = [b for b in layout.buildings if not b.needs_road and not b.is_townhall]
    profile = getattr(params, "profile", None)
    # N7: low-freedom composites are placed like the TH (nonuniform only).
    pins = (chain_pins(region, consumers, params.chain_anchors)
            if getattr(params, "chain_anchors", 0) and family == "nonuniform" else None)
    deadline = _effective_deadline(params) if hasattr(params, "deadline") else float("inf")

    def check_budget():
        if time.monotonic() >= deadline or (should_stop is not None and should_stop()):
            raise _GenerationStopped

    def generate(k):
        check_budget()
        t_gen = time.monotonic()
        gen_kwargs = {"th_mode": th_mode, "check_budget": check_budget}
        if family == "lane":
            gen_kwargs["max_lane_len"] = getattr(params, "lane_cap", None)
            if getattr(params, "lane_pitches", None) is not None:
                gen_kwargs["pitches"] = params.lane_pitches
        elif family == "nonuniform":
            gen_kwargs["quality_index_band"] = getattr(params, "quality_index_band", None)
            if pins:
                gen_kwargs["pins"] = pins
            if getattr(params, "spacing_draws", False):
                gen_kwargs["extra_gap"] = spacing_gap(consumers)
        elif family == "comb" and getattr(params, "comb_modes", None) is not None:
            gen_kwargs["modes"] = params.comb_modes
        pats = gen_fn(region, th.width, th.length, k, rng, params.patterns,
                      **gen_kwargs)
        if (family == "nonuniform" and gen_kwargs.get("quality_index_band") is not None
                and len(pats) < BAND_MIN_PATTERNS):
            # The band was calibrated on darkzig/FR16 and can be EMPTY elsewhere:
            # on FR24 it yields 0 skeletons at every k >= 220, so every level
            # was empty and the run ended FAMILY_TOO_WEAK in 4 s without one
            # probe. Top up with unbanded skeletons. The threshold is below
            # every measured city's banded count (FR17: 21-51 per level), so
            # their behaviour is unchanged.
            seen_roads = {p.roads for p in pats}
            extra = gen_fn(region, th.width, th.length, k, rng, params.patterns,
                           **{**gen_kwargs, "quality_index_band": None})
            pats = pats + [p for p in extra if p.roads not in seen_roads]
        if profile is not None:
            profile.add("generate", time.monotonic() - t_gen)
        t_pre = time.monotonic()
        surviving = []
        for i, pat in enumerate(pats):
            if i % 16 == 0:
                check_budget()
            reason = prefilter(pat, region, consumers, fillers)
            if reason is not None:
                log({"k": k, "params": pat.params, "status": "PREFILTERED",
                     "reason": reason, "secs": 0.0, "order": 0})
                continue
            surviving.append(pat)
        if profile is not None:
            profile.add("prefilter", time.monotonic() - t_pre)
        if scorer is not None and surviving:
            scored = []
            for i, pat in enumerate(surviving):
                if i % 16 == 0:
                    check_budget()
                scored.append((scorer(pat), pat))
            if score_threshold is not None:
                scored = [sp for sp in scored if sp[0] >= score_threshold]
            scored.sort(key=lambda sp: sp[0], reverse=True)
            surviving = [pat for _, pat in scored]
        check_budget()
        return pats, surviving

    state: dict[int, dict] = {}
    cut = False
    for k in ks:
        pats, surviving = [], []
        if not cut:
            try:
                pats, surviving = generate(k)
            except _GenerationStopped:
                cut = True
        state[k] = {"pats": pats, "surviving": surviving, "best_achieved": None,
                    "saw_nonproof_failure": False, "order": 0, "generation_cut": cut}
    return state


def note_callback_error(errors: dict | None, name: str) -> None:
    """Record a swallowed callback exception (count + first message) and print
    its traceback to stderr once per callback per run."""
    if errors is None:
        return
    exc = sys.exc_info()[1]
    errors["count"] += 1
    if errors["first"] is None:
        errors["first"] = f"{name}: {exc!r}"
    if name not in errors["printed"]:
        errors["printed"].add(name)
        traceback.print_exc()


def _callback_errors(errors: dict) -> dict:
    return {"count": errors["count"], "first": errors["first"]}


def report_pattern(owner, pat: Pattern) -> None:
    """Count a completed probe in the parent, including unsuccessful fits."""
    cb = getattr(owner, "_on_pattern", None)
    if cb is not None:
        try:
            cb(pat)
        except Exception:
            note_callback_error(getattr(owner, "_cb_errors", None), "on_pattern")


def report_layout(owner, layout: Layout, k, achieved: int) -> None:
    """Offer one validated layout to the run's `on_layout` (read off `owner`:
    the search, or the walk's params), before any strict-improvement test.
    A broken callback must never break the run."""
    cb = getattr(owner, "_on_layout", None)
    if cb is None:
        return
    try:
        cb(layout, k, achieved)
    except Exception:
        note_callback_error(getattr(owner, "_cb_errors", None), "on_layout")


def _result_handler(state, params, log, *, on_improvement=None, corpus=None,
                    filler_stats=None):
    """Returns `handle_result(k, result, pat)`, which books one probe result
    into `state[k]` (order, best, non-proof failures), logs it, and publishes
    a strictly better SAT through `on_improvement`."""
    profile = getattr(params, "profile", None)
    if filler_stats is None:
        filler_stats = new_filler_stats()

    def handle_result(k, result, pat):
        st = state[k]
        st["order"] += 1
        if result["status"] != "CANCELLED":
            report_pattern(params, pat)
        if profile is not None:
            profile.merge(result.get("phases"))
            if result.get("objective_cmp"):
                profile.objective_row(*result["objective_cmp"])
            if result["status"] == "SAT":
                profile.event("first_sat")
        status = result["status"]
        achieved = result["achieved"]
        row = {"k": k, "params": pat.params, "status": status,
               "achieved": achieved, "secs": result["secs"], "order": st["order"]}
        if result.get("filler"):
            row["filler"] = result["filler"]
        log(row)
        if status == "SAT_FILLER_FAIL" and result.get("filler"):
            # Accumulated so the run can report WHY it found nothing, instead of
            # a bare "no layout". _place_fillers never exits early, so these are
            # real "placed N of M" counts.
            f = result["filler"]
            fs = filler_stats
            fs["failures"] += 1
            fs["placed"] += f.get("fillers_placed", 0)
            fs["total"] += f.get("fillers_total", 0)
            fs["worst"] = (f.get("fillers_placed", 0) if fs["worst"] is None
                           else min(fs["worst"], f.get("fillers_placed", 0)))
            for nm in f.get("unplaced", []):
                fs["by_building"][nm] = fs["by_building"].get(nm, 0) + 1
        if corpus is not None:
            corpus.record(k=k, roads=pat.roads, th=pat.th, status=status,
                          secs=result["secs"], pos=result.get("pos"))
        if status == "SAT":
            vlay = result["layout"]
            sat_recorder = getattr(params, "sat_recorder", None)
            if sat_recorder is not None:
                sat_recorder(k, achieved, pat, result.get("pos"))
            report_layout(params, vlay, k, achieved)
            if st["best_achieved"] is None or achieved < st["best_achieved"]:
                st["best_achieved"] = achieved
                if on_improvement is not None:
                    on_improvement(vlay, k, achieved)
                recorder = getattr(params, "best_recorder", None)
                if recorder is not None:
                    recorder(k, achieved, pat, vlay)
        elif status in ("UNKNOWN", "ROUTE_FAIL", "INVALID", "SAT_FILLER_FAIL", "SAT_ROTATED"):
            st["saw_nonproof_failure"] = True

    return handle_result


def _probe_levels_batch(layout, region, consumers, ks, rng, params, log, pool=None,
                        on_improvement=None, corpus=None, scorer=None,
                        score_threshold=None,
                        filler_stats: dict | None = None,
                        coverage: dict | None = None,
                        runtime: dict | None = None) -> dict[int, tuple[str, int | None]]:
    """Generate + probe several k-levels' patterns in one shared pool dispatch
    instead of draining one level's ~200 patterns before the next level's are
    even generated. `_run_probe`'s payload/result already carry `k`, so this
    only changes dispatch/demux, not the worker-side probe logic.

    Levels are generated in `ks` order against the *same* `rng` stream, so
    pattern content for a given k is identical to what a sequential run of
    `_probe_level` would have produced -- this is the determinism invariant
    that makes batching a pure speed change, not a different search."""
    if filler_stats is None:
        filler_stats = new_filler_stats()
    effective_deadline = _effective_deadline(params)
    state = _generate_levels(layout, region, consumers, ks, rng, params, log,
                             scorer=scorer, score_threshold=score_threshold,
                             should_stop=getattr(params, "should_stop", None))
    if any(st["generation_cut"] for st in state.values()):
        _fill_coverage(state, ks, coverage)
        return {k: classify_level(state[k]) for k in ks}
    handle_result = _result_handler(state, params, log, on_improvement=on_improvement,
                                    corpus=corpus, filler_stats=filler_stats)
    if pool is None:
        for i, k in enumerate(ks):
            interrupted = False
            for pat in state[k]["surviving"]:
                result = _run_probe_seq((pat, k, layout, params.probe_limit, params.probe_workers,
                                         getattr(params, "symmetry_breaking", False),
                                         getattr(params, "hints", None),
                                         getattr(params, "stub_priority", False),
                                         None,
                                         getattr(params, "exact_repair", 0.0),
                                         getattr(params, "objective_limit", 0.0),
                                         effective_deadline,
                                         getattr(params, "probe_model", "item"),
                                         getattr(params, "road_witness", False),
                                         getattr(params, "fillers_in_model", False),
                                         getattr(params, "relaxed_probe", False)))
                handle_result(k, result, pat)
                if time.monotonic() > effective_deadline:
                    interrupted = True
                    break
            if interrupted:
                # classify() already reports UNDERSAMPLED for the interrupted
                # level and for every level after it (probed 0 of N), so there
                # is nothing to special-case here any more.
                _fill_coverage(state, ks, coverage)
                return {kk: classify_level(state[kk]) for kk in ks}
    else:
        # Round-robin across levels, not grouped by level. Grouped payloads make
        # imap_unordered drain k1 entirely before touching k2, so a "concurrent"
        # batch is concurrent only in generation -- exactly what this function's
        # docstring says it exists to avoid. Measured consequence: on a deadline
        # the later levels of a batch had probed 0 of 28 patterns and were still
        # being classified (see tasks/remaining-work.md section 10).
        if getattr(params, "interleave_levels", True):
            _by_level = [[(pat, k, idx) for idx, pat in enumerate(state[k]["surviving"])]
                         for k in ks]
            payloads = [p for row in itertools.zip_longest(*_by_level) for p in row
                        if p is not None]
        else:
            # Pre-2026-08-03 order, retained ONLY so the A/B can reproduce it.
            payloads = [(pat, k, idx) for k in ks
                        for idx, pat in enumerate(state[k]["surviving"])]
        if getattr(params, "objective_limit", 0.0) > 0:
            # The objective phase must know the deadline: probe + objective can
            # exceed a level slice, and a slice expiry terminates the pool,
            # killing every in-flight SAT with it (measured: FR16 at a 60 s box
            # found NOTHING with the objective on). time.monotonic is
            # system-wide on Linux, so it is comparable inside the workers.
            payloads = [(*p, effective_deadline) for p in payloads]
        for result in pool.imap_unordered(_run_probe, payloads):
            k = result["k"]
            idx = result["pat_index"]
            pat = state[k]["surviving"][idx]
            handle_result(k, result, pat)
            if time.monotonic() > effective_deadline:
                # Kills in-flight probes, which is what we want -- but it also
                # leaves the pool permanently unusable. Before slicing this only
                # ever happened at the walk deadline, when the pool was about to
                # be discarded anyway; a slice fires mid-run, so the caller MUST
                # be told to rebuild or every later level dies with
                # "ValueError: Pool not running".
                pool.terminate()
                if runtime is not None:
                    runtime["pool_terminated"] = True
                break

    _fill_coverage(state, ks, coverage)
    return {k: classify_level(state[k]) for k in ks}


def _probe_level(layout, region, consumers, k, rng, params, log, pool=None,
                 on_improvement=None, corpus=None, scorer=None, score_threshold=None,
                 filler_stats=None, coverage=None, runtime=None) -> tuple[str, int | None]:
    return _probe_levels_batch(layout, region, consumers, [k], rng, params, log, pool=pool,
                               on_improvement=on_improvement, corpus=corpus,
                               scorer=scorer, score_threshold=score_threshold,
                               filler_stats=filler_stats, coverage=coverage,
                               runtime=runtime)[k]


class RoadsFirstSearch:
    _cb_errors = None
    _on_layout = None   # run()'s on_layout; polish phases read it off the search

    def __init__(self, layout: Layout, *, time_box: float, patterns: int = 200,
                 probe_limit: float = 60.0, workers: int = 4,
                 probe_workers: int = 4, th_anchors: str = "full",
                 k_start="auto", corpus_dir=None, scorer=None, score_threshold=None,
                 skeleton_rank: bool = False,
                 symmetry_breaking: bool = False, hint_layout: Layout | None = None,
                 pattern_family: str = "comb", stub_priority: bool = False,
                 lane_cap: int | None = None, concurrent_levels: int = 1,
                 seed_polish: int = 0, lane_pitches: tuple[int, ...] | None = None,
                 quality_index_band: tuple[int, int] | None = None,
                 exact_repair: float = 0.0,
                 comb_modes: tuple[str, ...] | None = None,
                 level_slice_frac: float | None = 0.35,
                 interleave_levels: bool = True,
                 objective_limit: float = 0.0,
                 objective_polish: float = 0.0,
                 polish_top: int = 3,
                 polish_parallel: int = 0,
                 polish_threads: int | None = None,
                 exact_finish: bool = False,
                 exact_finish_workers: int = 0,
                 probe_model: str = "position",
                 keep_chains: bool = True,
                 military: str = "connect",
                 off_road: frozenset[int] = frozenset(),
                 rebase_s: float = 0.0,
                 rebase_iterate: bool = False,
                 road_witness: bool = False,
                 fillers_in_model: bool = False,
                 seed_input: bool = False,
                 scheduler: str = "batch",
                 early_publish: bool = False,
                 closure: str = "bfs",
                 union_polish: float = 0.0,
                 union_m: int = 3,
                 mutation_polish: bool = False,
                 mutation_reserve: float = 0.0,
                 mutation_starts: int = 1,
                 mutation_reserve_min_box: float = 0.0,
                 chain_anchors: int = 0,
                 rebase_first: float = 0.0,
                 relaxed_probe: bool = False,
                 spacing_draws: bool = False,
                 full_lanes: bool = False, trim_roads: bool = False):
        # Linked chains are placed as rigid composites so their links survive
        # (user-confirmed rule, 2026-11-11); every emitted layout is expanded
        # back to real buildings inside validate().
        if military not in MILITARY_POLICIES:
            raise ValueError(f"military must be one of {MILITARY_POLICIES}")
        self.military = military
        # Codex T4: seconds of the objective-polish window given to re-solving on
        # the incumbent's accepted road network (foeopt/incumbent_polish.py).
        self.rebase_s = rebase_s
        # Q4: rebased polish runs to a fixed point instead of MAX_SOLVES.
        self.rebase_iterate = rebase_iterate
        # Codex T1: validate() also tries the objective's selected roads.
        self.road_witness = road_witness
        # Phase D: the position model places the no-road buildings too.
        self.fillers_in_model = fillers_in_model
        # Start from the uploaded city when it is game-legal: it is the first
        # incumbent, and the end-of-run rebased polish improves whichever layout
        # is best (2026-11-13: FR24 232 -> 227, where every skeleton family fails).
        self.seed_input = seed_input
        self.trim_roads = trim_roads
        # Q2: how the end-of-run polishes keep needed cells connected (CLOSURES).
        if closure not in CLOSURES:
            raise ValueError(f"closure must be one of {CLOSURES}")
        self.closure = closure
        # Q2 step 2: seconds (taken from the polish window, after objective
        # polish, before rebased polish) for re-solving UNIONS of solved road
        # networks that share the TH (foeopt/union_polish.py). 0 = off.
        self.union_polish = union_polish
        self.union_m = union_m
        self.solved_networks: list = []   # (roads, layout, skeleton) from polish
        # N6: skeleton-mutation hill climb (foeopt/mutation_polish.py) after
        # every other polish phase, in the time left before the deadline.
        # mutation_reserve seconds come off the walk AND the polish window's
        # end (the window keeps its length), so a city that uses its whole box
        # still gets a climb; 0 = leftover time only. mutation_starts: the
        # incumbent's network, plus up to N-1 skeletons objective polish solved.
        self.mutation_polish = mutation_polish
        self.mutation_reserve = mutation_reserve if mutation_polish else 0.0
        self.mutation_starts = mutation_starts
        # The reserve applies only to boxes of at least this many seconds: at 120 s
        # it costs the walk half its time (FR17 104 -> 105), at 600 s it gains
        # (FR16 67 -> 66, FR17 103 -> 102, output/bench/m1.jsonl). 0 = always.
        self.mutation_reserve_min_box = mutation_reserve_min_box
        # N7: a composite chain with fewer than this many positions in the
        # region is placed like the TH -- one sampled anchor per skeleton,
        # carved out of the skeleton's region, fixed in the position model.
        # 0 = off. Needs the nonuniform family and the position model.
        if chain_anchors and (pattern_family != "nonuniform" or probe_model != "position"):
            raise ValueError("chain_anchors needs pattern_family='nonuniform' "
                             "and probe_model='position'")
        self.chain_anchors = chain_anchors
        self.source_layout = layout
        # Buildings the player keeps off the road: packed like any building
        # that needs none; every legality check exempts them.
        self.off_road = frozenset(off_road)
        if military == "unconnected" or self.off_road:
            # Explicit per-run choice: two-lane buildings (military="unconnected")
            # and the off-road ones are left off the road and packed like any
            # building that needs none.
            src = layout
            layout = Layout(src.region,
                            [replace(b, needs_road=False)
                             if b.needs_road and (b.entity_id in self.off_road or (
                                 military == "unconnected" and b.road_level >= 2))
                             else b
                             for b in src.buildings],
                            src.townhall, dict(src.roads))
            layout.catalog_known = getattr(src, "catalog_known", True)
        if probe_model != "position" and any(
                b.road_level >= 2 for b in layout.road_needing()):
            raise ValueError("a two-lane building with military='connect' needs "
                             "probe_model='position' (the item model has no "
                             "two-lane tiles); or pass military='unconnected'")
        self.layout = compose(layout) if keep_chains else layout
        if probe_model not in PROBE_MODELS:
            raise ValueError(f"probe_model must be one of {PROBE_MODELS}")
        # "position": symmetry-free CP-SAT encoding (see _position_model). The
        # item-model-only levers (symmetry_breaking, hints, stub_priority) are
        # ignored under it.
        self.probe_model = probe_model
        # Re-route the final best layout with exact_route (min connected road
        # cover for the fixed placement, typically < 0.1 s) and keep it when it
        # is strictly smaller. route() is greedy: on 2026-11-11 A/B layouts it
        # left one road on the table in both arms (99 -> 98, 94 -> 93).
        self.exact_finish = exact_finish
        # 0: the historical exact finish (1 CP-SAT worker, cold start). N >= 1:
        # N workers, hinted with the incumbent's own network (a complete
        # feasible solution), so the solve starts at the incumbent's count.
        self.exact_finish_workers = exact_finish_workers
        # Backlog S2. polish_parallel > 1 solves up to that many polish
        # candidates at once in threads (CP-SAT releases the GIL in Solve),
        # each with polish_threads // N workers, against the same deadline.
        # 0/1 = the historical sequential loop. polish_threads defaults to
        # workers x probe_workers (the pool idles during polish).
        self.polish_parallel = polish_parallel
        self.polish_threads = polish_threads
        # > 0: reserve this FRACTION of the box, after the walk, to re-solve the
        # best `polish_top` distinct SAT skeletons with minimize_needed
        # using every solver thread (workers x probe_workers). The in-walk
        # objective_limit gets one probe's threads and is clamped to probe_limit;
        # the record-breaking runs used 120 s x 12 threads on one skeleton.
        self.objective_polish = objective_polish
        self.polish_top = polish_top
        # > 0: after every SAT, spend up to this many seconds (clamped to
        # probe_limit) minimizing the skeleton cells the placement needs. See
        # minimize_needed. 0 = feasibility only, the historical behaviour.
        self.objective_limit = objective_limit
        self.time_box = time_box
        self.patterns = patterns
        self.probe_limit = probe_limit
        self.workers = workers
        self.probe_workers = probe_workers
        self.th_anchors = th_anchors
        self.k_start = k_start
        self.corpus_dir = corpus_dir
        if scorer is None and skeleton_rank:
            # Probe roomiest skeletons first (foeopt.skeleton_rank); an explicit
            # `scorer` wins.
            from foeopt.skeleton_rank import make_tight_ratio_scorer
            scorer = make_tight_ratio_scorer(layout)
        self.scorer = scorer
        self.score_threshold = score_threshold
        self.relaxed_probe = relaxed_probe
        self.spacing_draws = spacing_draws
        # Full-lane networks (foeopt/full_lanes.py), only while there is no
        # layout: first, for half the box, in lane cities (big cities of small
        # road buildings, no uploaded city to start from), and for the rest of
        # the box in any city whose walk found no layout.
        self.full_lanes = full_lanes
        self.symmetry_breaking = symmetry_breaking
        self.hints = ({b.entity_id: (b.footprint.x, b.footprint.y) for b in hint_layout.buildings}
                     if hint_layout is not None else None)
        self.pattern_family = pattern_family
        self.stub_priority = stub_priority
        self.lane_cap = lane_cap
        self.lane_pitches = lane_pitches
        self.quality_index_band = quality_index_band
        self.concurrent_levels = concurrent_levels
        self.seed_polish = seed_polish
        self.exact_repair = exact_repair
        self.comb_modes = comb_modes
        # Caps each probing call at this share of the REMAINING budget, so one
        # level cannot consume the box. None restores the pre-2026-08-03
        # behaviour.
        #
        # 0.35 from the 24-cell A/B (tasks/remaining-work.md section 11). From a
        # k_start below the productive region the unsliced walk returns NOTHING
        # on all three cities; 0.35 returns 101 / 81 / 130. From the correct
        # k_start it changes no result on any city (104 / 77 / 115 either way),
        # so it is insurance with no measured cost. 0.50 was rejected: it costs
        # a road on FR16's correct start and fails to rescue FR17 at all.
        self.level_slice_frac = level_slice_frac
        # Measurement knob only: False restores the level-grouped payload order
        # that made a "concurrent" batch drain one level at a time.
        self.interleave_levels = interleave_levels
        # How probe tasks reach the workers (backlog S1). "batch": one Pool
        # dispatch per level batch, drained fully, terminated on slice expiry
        # (the historical behaviour). "queue": persistent workers fed from one
        # queue across levels, cooperative cancel, no terminate; same walk
        # decisions (foeopt/work_queue.py). "queue" always uses worker
        # processes, even with workers=1.
        if scheduler not in SCHEDULERS:
            raise ValueError(f"scheduler must be one of {SCHEDULERS}")
        self.scheduler = scheduler
        # Backlog S3: publish each SAT probe's validated layout as soon as it
        # exists, before the in-walk objective improves it (first layout at
        # ~1 s instead of ~objective_limit). Needs the queue's result channel.
        if early_publish and scheduler != "queue":
            raise ValueError("early_publish needs scheduler='queue'")
        self.early_publish = early_publish
        # Seconds of rebased polish on the uploaded city BEFORE the walk, taken
        # off the box (at most a quarter of it); 0 = off. A better layout then
        # shows within ~20 s instead of after the walk (140-170 s on a 4-core
        # laptop), and the walk's own polishes start from that better incumbent.
        self.rebase_first = rebase_first

    def _apply_exact_finish(self, latest: dict, on_improvement,
                            deadline: float | None = None, should_stop=None) -> dict:
        """exact_route on the best layout; emit it only if strictly smaller and
        still valid. Capped at EXACT_FINISH_S and at the time left before
        `deadline`; skipped (never started) when stopped or out of time."""
        from foeopt.exact_router import exact_route
        lay, before = latest["layout"], latest["achieved"]
        limit = EXACT_FINISH_S
        if deadline is not None:
            limit = min(limit, deadline - time.monotonic())
        if (should_stop is not None and should_stop()) or limit < EXACT_FINISH_MIN_S:
            return {"before": before, "after": before, "status": "SKIPPED",
                    "optimal": False}
        lane = {c: lvl for c, lvl in lay.roads.items() if lvl >= 2}
        kw = {"fixed": lane} if lane else {}
        if self.exact_finish_workers >= 1:
            kw.update(workers=self.exact_finish_workers, hint=set(lay.roads))
        t0 = time.monotonic()
        res = exact_route(lay, time_limit=limit, **kw)
        wall = round(time.monotonic() - t0, 2)
        after = before
        if res.roads is not None and res.count is not None:
            cand = Layout(lay.region, lay.buildings, lay.townhall, dict(res.roads))
            if is_valid(cand) and len(cand.roads) == res.count:
                report_layout(self, cand, latest["k"], res.count)
                if res.count < before:
                    after = res.count
                    on_improvement(cand, latest["k"], after)
        return {"before": before, "after": after, "status": res.status,
                "optimal": res.optimal, "wall_s": wall,
                "workers": max(1, self.exact_finish_workers),
                "hinted": self.exact_finish_workers >= 1}

    def _seed_from_input(self, on_improvement) -> dict:
        """Publish the uploaded layout as the first incumbent if it passes the
        full legality gate; k is its own road count (it is its own skeleton)."""
        src = self.source_layout
        if not src.roads or src.townhall is None:
            return {"used": False, "reason": "no roads"}
        rep = legality_check(src, src, military=self.military, off_road=self.off_road)
        if rep.status != "valid":
            return {"used": False, "reason": rep.status, "violations": rep.violations[:3]}
        n = len(src.roads)
        # Off-road buildings carry needs_road=False as in the search's own
        # layouts, so the finishing phases never route a road to them.
        buildings = [replace(b, needs_road=False) if b.entity_id in self.off_road else b
                     for b in src.buildings]
        on_improvement(Layout(src.region, buildings, src.townhall, dict(src.roads)), n, n)
        return {"used": True, "roads": n}

    def _polish_threads(self) -> int:
        return max(1, self.polish_threads or self.workers * self.probe_workers)

    def _polish_one(self, cand, limit: float, threads: int):
        """One objective-polish solve + validation. Returns (layout | None,
        roads | None, per-candidate telemetry row)."""
        ach, k, pat, pos = cand
        region = set(self.layout.region.cells)
        consumers = self.layout.road_needing()
        t_solve = time.monotonic()
        odiag: dict = {}
        opos = minimize_needed(pat, region, consumers, pos, limit=limit,
                               workers=threads, model=self.probe_model, diag=odiag,
                               fillers=model_fillers(self.layout, self.fillers_in_model,
                                                     self.probe_model),
                               closure=self.closure)
        report_pattern(self, pat)
        solve_s = time.monotonic() - t_solve
        got = vlay = None
        if opos is not None:
            vst, vlay, vach = validate(self.layout, pat, opos,
                                       exact_repair=min(self.exact_repair, limit),
                                       exact_workers=threads,
                                       witness=odiag.get("witness") if self.road_witness else None)
            if vst == "OK":
                got = vach
                self.solved_networks.append((vach, vlay, pat))  # union polish members
            else:
                vlay = None
        # solve_s < limit_s means CP-SAT proved the skeleton's optimum early
        row = {"k": k, "before": ach, "after": got, "limit_s": round(limit, 1),
               "solve_s": round(solve_s, 1),
               "wall_s": round(time.monotonic() - t_solve, 1),
               "status": odiag.get("objective_status"), "threads": threads}
        return vlay, got, row

    def _apply_objective_polish(self, cands, best, on_improvement, end,
                                should_stop=None) -> dict:
        """Re-solve the top distinct SAT skeletons with minimize_needed, all
        solver threads, splitting the time left before `end` evenly across the
        candidates still to go. Keeps only fully validated strict improvements.
        polish_parallel > 1 runs them concurrently (_polish_concurrent)."""
        t_phase = time.monotonic()
        top = cands[:max(1, self.polish_top)]
        if self.polish_parallel > 1 and len(top) > 1:
            info = self._polish_concurrent(top, best, on_improvement, end, should_stop)
        else:
            threads = self._polish_threads()
            tried, after, per = 0, best, []
            for i, cand in enumerate(top):
                if should_stop is not None and should_stop():
                    break
                limit = (end - time.monotonic() - OBJECTIVE_MARGIN_S) / (len(top) - i)
                if limit < OBJECTIVE_MIN_S:
                    break
                tried += 1
                vlay, got, row = self._polish_one(cand, limit, threads)
                if got is not None:
                    report_layout(self, vlay, cand[1], got)
                if got is not None and (after is None or got < after):
                    after = got
                    if on_improvement is not None:
                        on_improvement(vlay, cand[1], got)
                per.append(row)
            info = {"before": best, "after": after, "tried": tried, "per_skeleton": per,
                    "parallel": 1}
        info.update(candidates=len(cands), wall_s=round(time.monotonic() - t_phase, 2))
        return info

    def _polish_concurrent(self, top, best, on_improvement, end, should_stop) -> dict:
        """Up to `polish_parallel` candidates at once, in threads: CP-SAT
        releases the GIL inside Solve (measured: 3 threads x 2 workers burn 3x
        the CPU of one 2-worker solve in the same wall time), and threads share
        the layout without pickling. Each gets polish_threads // N workers.

        A candidate's limit is the time left over the number of WAVES still to
        run (ceil(unstarted / N), itself included), so a top larger than N
        splits the window like the sequential loop does. Candidates start in
        list order (the executor queue is FIFO). Results are emitted only
        after all finish, best (roads, candidate index) first, so the outcome
        never depends on completion order."""
        from concurrent.futures import ThreadPoolExecutor
        n = min(self.polish_parallel, len(top))
        threads = max(1, self._polish_threads() // n)

        def task(i, cand):
            if should_stop is not None and should_stop():
                return None
            waves = -(-(len(top) - i) // n)
            limit = (end - time.monotonic() - OBJECTIVE_MARGIN_S) / waves
            if limit < OBJECTIVE_MIN_S:
                return None
            return self._polish_one(cand, limit, threads)

        with ThreadPoolExecutor(max_workers=n, thread_name_prefix="polish") as ex:
            outs = list(ex.map(task, range(len(top)), top))
        done = [(i, o) for i, o in enumerate(outs) if o is not None]
        after = best
        ok = [(o[1], i, o[0]) for i, o in done if o[1] is not None]
        for got, i, vlay in ok:
            report_layout(self, vlay, top[i][1], got)
        if ok:
            got, i, vlay = min(ok, key=lambda t: (t[0], t[1]))
            if after is None or got < after:
                after = got
                if on_improvement is not None:
                    on_improvement(vlay, top[i][1], got)
        return {"before": best, "after": after, "tried": len(done),
                "per_skeleton": [o[2] for _, o in done], "parallel": n,
                "threads_each": threads}

    def _apply_seed_polish(self, best_holder: dict, on_improvement,
                           should_stop=None, incumbent: int | None = None) -> dict | None:
        """Opt-in (seed_polish>0): re-solve the best skeleton under N CP-SAT
        seeds and keep a strictly-lower legal road count. probe() has no
        objective, so the placement it returns -- and thus route()'s count --
        varies with the solver seed; this samples that spread on the single
        best skeleton found. Returns an info dict (or None if it didn't run),
        and emits the improved layout through on_improvement so streaming
        callers see it.

        `should_stop` is polled before every seed, so this phase is bounded by
        the caller's REMAINING budget rather than by `seed_polish x probe_limit`.
        Without it a 120 s box with seed_polish=12 measured 281 s (2.34x) for a
        one-road gain, and the Stop button did nothing during the phase."""
        if self.seed_polish <= 0 or best_holder.get("pattern") is None:
            return None
        from foeopt.seed_search import seed_minimize_roads
        res = seed_minimize_roads(self.layout, best_holder["pattern"],
                                  seeds=range(self.seed_polish),
                                  probe_limit=self.probe_limit,
                                  probe_workers=self.probe_workers,
                                  should_stop=should_stop)
        # Compare against the GLOBAL incumbent (objective polish may already
        # have beaten the walk's best skeleton), not just that skeleton's count.
        baseline = best_holder.get("achieved")
        if incumbent is not None and (baseline is None or incumbent < baseline):
            baseline = incumbent
        if res.layout is not None and res.achieved is not None:
            report_layout(self, res.layout, best_holder.get("k"), res.achieved)
        improved = (res.achieved is not None and baseline is not None
                    and res.achieved < baseline)
        if improved and on_improvement is not None:
            on_improvement(res.layout, best_holder.get("k"), res.achieved)
        return {"before": baseline, "after": res.achieved if improved else baseline,
                "improved": improved, "seed": res.seed if improved else None,
                "seeds_tried": res.n_tried, "n_legal": res.n_legal,
                "stopped_early": res.n_tried < self.seed_polish}

    def run(self, on_improvement=None, on_status=None, should_stop=None,
            on_phase=None, on_layout=None, on_pattern=None) -> dict:
        # ONE incumbent for every phase (walk, objective polish, seed polish,
        # exact finish): a layout reaches the caller only if it strictly beats
        # everything published before, so emitted counts never go up and the
        # returned best is the last emitted layout. (Before: seed polish compared
        # against the stale walk best and could publish 95 after 90.)
        latest: dict = {"layout": None, "k": None, "achieved": None}
        user_cb = on_improvement
        profile = Profile()
        self.profile = profile
        self._on_pattern = on_pattern
        self._on_layout = on_layout          # every validated layout (report_layout)
        last_phase: list[str | None] = [None]
        cb_errors = {"count": 0, "first": None, "printed": set()}
        self._cb_errors = cb_errors

        def _phase(name: str) -> None:
            """Report a phase start once; a phase re-entered back to back
            (rebased polish in a loop) is not reported again. A broken
            callback must never break the run."""
            if on_phase is None or name == last_phase[0]:
                return
            last_phase[0] = name
            try:
                on_phase(name)
            except Exception:
                note_callback_error(cb_errors, "on_phase")
        profile.on_enter = lambda name: _phase(name.removeprefix("finish_"))

        def on_improvement(vlay, k, achieved):  # noqa: F811 -- wraps the caller's
            if latest["achieved"] is not None and achieved >= latest["achieved"]:
                return
            profile.event("first_valid")
            profile.events["last_improvement"] = round(time.monotonic() - profile.t0, 2)
            latest.update(layout=vlay, k=k, achieved=achieved)
            if user_cb is not None:
                user_cb(vlay, k, achieved)

        def trim_latest(end):
            # Charge both attempts to the time box. Stop between road cells,
            # including on a user cancellation, and never replace a better plan.
            if not self.trim_roads or latest["layout"] is None:
                return
            from foeopt.trim_roads import trim_roads

            def stopped():
                return time.monotonic() >= end or (should_stop is not None and should_stop())

            t = time.monotonic()
            out = trim_roads(latest["layout"], military=self.military,
                             off_road=self.off_road, should_stop=stopped)
            profile.add("trim_roads", time.monotonic() - t)
            if (len(out.roads) < latest["achieved"] and
                    legality_check(out, self.source_layout, military=self.military,
                                   off_road=self.off_road).ok):
                report_layout(self, out, latest["k"], len(out.roads))
                on_improvement(out, latest["k"], len(out.roads))

        self.solved_networks = []
        if self.seed_input:
            _phase("seed")
        seed_info = self._seed_from_input(on_improvement) if self.seed_input else None
        first_info = None
        first_spent = 0.0
        if self.trim_roads and latest["layout"] is not None:
            start = time.monotonic()
            trim_latest(start + min(0.25, self.time_box * 0.05))
            first_spent = time.monotonic() - start
        seed_layout = latest["layout"]
        if self.rebase_first > 0 and seed_info and seed_info.get("used"):
            from foeopt.incumbent_polish import polish_rebased
            t_first = time.monotonic()
            with profile.timed("finish_rebased_first"):
                first_info = polish_rebased(
                    self, latest["layout"], latest["achieved"],
                    t_first + min(self.rebase_first, self.time_box * 0.25),
                    on_improvement, should_stop, k=latest["k"])
            first_spent += time.monotonic() - t_first
        layout = self.layout
        region = set(layout.region.cells)
        consumers = layout.road_needing()
        rng = random.Random(0)
        # A phase that is bounded by the remaining budget does nothing when the
        # budget is already spent -- so if seed_polish is requested, RESERVE a
        # slice for it rather than letting the walk consume everything. Without
        # this the parameter is silently inert (measured: seeds_tried=0 at a
        # 120 s box). Capped at a quarter of the box so polish can never starve
        # the search that finds the skeleton it polishes.
        polish_reserve = 0.0
        if self.seed_polish > 0:
            want = min(self.seed_polish * self.probe_limit, self.time_box * 0.25)
            # Only take the reserve if it can actually fit a seed. A reserve
            # smaller than one probe shortens the walk and then gets refused by
            # _stop_polish, spending nothing -- measured 92 s on a 120 s box
            # (0.77x) with seeds_tried=0, strictly worse than not reserving.
            # The margin covers the walk's own probe-granularity overshoot.
            polish_reserve = want if want >= self.probe_limit * 1.2 else 0.0
        objective_reserve = 0.0
        if self.objective_polish > 0:
            objective_reserve = self.time_box * self.objective_polish
            if objective_reserve < OBJECTIVE_MIN_S + OBJECTIVE_MARGIN_S:
                objective_reserve = 0.0  # cannot fit one useful solve
        # exact_finish runs last, inside the box: reserve its (small) solve.
        exact_reserve = min(EXACT_FINISH_S, self.time_box * 0.05) if self.exact_finish else 0.0
        deadline = time.monotonic() + self.time_box - exact_reserve - first_spent
        mutation_reserve = (min(self.mutation_reserve, self.time_box * 0.5)
                            if self.time_box >= self.mutation_reserve_min_box else 0.0)
        walk_deadline = deadline - polish_reserve - objective_reserve - mutation_reserve
        # objective polish ends here; the mutation climb may run to mutation_end
        polish_deadline = deadline - polish_reserve - mutation_reserve
        mutation_end = deadline - polish_reserve
        hard_deadline = deadline + exact_reserve
        filler_stats = new_filler_stats()
        level_coverage: dict[int, dict] = {}

        init_args = (layout, self.probe_limit, self.probe_workers,
                     self.symmetry_breaking, self.hints, self.stub_priority,
                     None, self.exact_repair, self.objective_limit,
                     self.probe_model, self.road_witness,
                     self.fillers_in_model, self.relaxed_probe)

        def _new_pool():
            return multiprocessing.Pool(
                self.workers,
                initializer=_worker_init,
                initargs=init_args)

        use_queue = self.scheduler == "queue"
        pool = _new_pool() if self.workers > 1 and not use_queue else None
        queue = None  # the LevelQueue, created once the corpus exists

        corpus = None

        params = SimpleNamespace(
            patterns=self.patterns,
            probe_limit=self.probe_limit,
            probe_workers=self.probe_workers,
            deadline=walk_deadline,
            th_anchors=self.th_anchors,
            symmetry_breaking=self.symmetry_breaking,
            hints=self.hints,
            pattern_family=self.pattern_family,
            stub_priority=self.stub_priority,
            lane_cap=self.lane_cap,
            lane_pitches=self.lane_pitches,
            quality_index_band=self.quality_index_band,
            exact_repair=self.exact_repair,
            objective_limit=self.objective_limit,
            probe_model=self.probe_model,
            road_witness=self.road_witness,
            fillers_in_model=self.fillers_in_model,
            comb_modes=self.comb_modes,
            interleave_levels=self.interleave_levels,
            chain_anchors=self.chain_anchors,
            spacing_draws=self.spacing_draws,
            relaxed_probe=self.relaxed_probe,
        )
        params.profile = profile
        params.should_stop = should_stop
        params._on_pattern = on_pattern
        params._on_layout = self._on_layout
        params._cb_errors = cb_errors

        results: dict[int, tuple[str, int | None]] = {}

        # Capture the single best skeleton for optional seed-polish. Read off
        # `params` by handle_result via getattr, so no probe-plumbing signature
        # changes -- and it only records when seed_polish is on.
        best_holder: dict = {"achieved": None, "pattern": None, "k": None,
                             "layout": None}

        def _record_best(k, achieved, pat, vlay):
            if best_holder["achieved"] is None or achieved < best_holder["achieved"]:
                best_holder.update(achieved=achieved, pattern=pat, k=k, layout=vlay)

        if self.seed_polish > 0:
            params.best_recorder = _record_best

        # Every SAT, for objective polish: the best feasibility count is a poor
        # predictor of the best count after the objective, so keep several.
        sat_cands: list[tuple[int, int, Pattern, dict]] = []

        def _record_sat(k, achieved, pat, pos):
            if pos is None or any(c[2].roads == pat.roads for c in sat_cands):
                return
            sat_cands.append((achieved, k, pat, pos))
            sat_cands.sort(key=lambda c: (c[0], c[1]))
            del sat_cands[max(1, self.polish_top) * 3:]

        if objective_reserve > 0:
            params.sat_recorder = _record_sat

        def _walk_end():
            """The walk leaves the objective-polish reserve free only once there
            is something to polish. With no layout yet, it may use the reserve
            (measured on the 97%-full city: 30% of the box sat idle after a
            fruitless walk). The seed-polish reserve is never touched.
            "Something" is a road network the walk found itself: an uploaded
            city (seed_input) is not one, and counting it made every level's
            slice smaller with "start from my city" on (FR24, 4 cores, 300 s:
            walk best 234/227/230/none against 220/221/223/221)."""
            if objective_reserve > 0 and not sat_cands:
                return polish_deadline
            return walk_deadline

        def _should_stop():
            """Walk phase: stops early enough to leave the polish reserve."""
            if should_stop is not None and should_stop():
                return True
            return time.monotonic() >= _walk_end()

        def _stop_polish():
            """Polish phase: may use the reserve, but not exceed the real box.

            Stops before starting a seed it cannot finish. The polish loop is
            sequential and each seed costs up to `probe_limit`, so checking only
            `now >= deadline` lets the last seed run past the box by up to a
            full probe -- measured 141.7 s on a 120 s box (1.18x). Requiring
            room for a whole seed converts that overshoot into an early stop.
            (The k-walk cannot do this as cleanly: its probes are dispatched in
            a pool batch, so its granularity remains one probe.)"""
            if should_stop is not None and should_stop():
                return True
            return time.monotonic() + self.probe_limit >= deadline

        attempts: dict[int, int] = {}
        runtime: dict = {}

        def _restore_pool():
            """A slice expiry terminates the pool mid-run, which leaves it
            permanently unusable -- every later level would raise "Pool not
            running". Rebuild it, but only while there is still budget to use it
            for; at the walk deadline the run is over anyway."""
            nonlocal pool
            if not runtime.pop("pool_terminated", False):
                return
            if pool is not None and not _should_stop():
                pool = _new_pool()

        def _set_slice():
            """Cap the next probing call at a share of what is left."""
            if self.level_slice_frac is None:
                params.slice_deadline = None
                return
            params.deadline = _walk_end()
            remaining = params.deadline - time.monotonic()
            params.slice_deadline = (time.monotonic()
                                     + max(self.probe_limit,
                                           remaining * self.level_slice_frac))

        def _needs_probe(kk):
            """Re-probe a level that merely ran out of slice, at most twice.

            Without this, D1 turns every truncated level into a permanent
            'not feasible' and the walk gives up with budget still on the clock
            -- trading one bug for a worse one."""
            if kk not in results:
                return True
            return (self.level_slice_frac is not None
                    and results[kk][0] == "UNDERSAMPLED"
                    and attempts.get(kk, 0) < 2
                    and not _should_stop())

        def level(k):
            if _needs_probe(k):
                attempts[k] = attempts.get(k, 0) + 1
                _set_slice()
                if queue is not None:
                    results[k] = queue.levels([k])[k]
                else:
                    results[k] = _probe_level(layout, region, consumers, k, rng,
                                              params, lambda r: None, pool=pool,
                                              on_improvement=on_improvement, corpus=corpus,
                                              scorer=self.scorer,
                                              score_threshold=self.score_threshold,
                                              filler_stats=filler_stats,
                                              coverage=level_coverage, runtime=runtime)
                    _restore_pool()
                if on_status is not None:
                    on_status(k, results[k][0], 0, 0)
            return results[k]

        def levels(ks):
            missing = [kk for kk in ks if _needs_probe(kk)]
            if missing:
                for kk in missing:
                    attempts[kk] = attempts.get(kk, 0) + 1
                _set_slice()
                if queue is not None:
                    batch = queue.levels(missing)
                else:
                    batch = _probe_levels_batch(layout, region, consumers, missing, rng,
                                                params, lambda r: None, pool=pool,
                                                on_improvement=on_improvement,
                                                corpus=corpus, scorer=self.scorer,
                                                score_threshold=self.score_threshold,
                                                filler_stats=filler_stats,
                                                coverage=level_coverage,
                                                runtime=runtime)
                    _restore_pool()
                for kk, res in batch.items():
                    results[kk] = res
                    if on_status is not None:
                        on_status(kk, res[0], 0, 0)
            return {kk: results[kk] for kk in ks}

        def _probe_ks(ks):
            if self.concurrent_levels > 1:
                return levels(ks)
            return {kk: level(kk) for kk in ks}

        def _boundary_search(k_top):
            """The ascent ended without a feasible level. Before giving up:
            (1) finish levels that merely ran out of slice (bounded by
            _needs_probe), then (2) search DOWNWARD from the top level. At or
            near k_max the skeleton fills almost every free cell, so the walk
            had nowhere to climb (the 97%-full user city: k_start = k_max = 145,
            the player's own city uses 142). Fewer roads leave spare cells
            for packing, so feasibility is not monotone here. Returns the
            lowest feasible k found, or None."""
            retry = sorted(kk for kk in results if _needs_probe(kk))
            if retry:
                ok = [kk for kk, r in _probe_ks(retry).items() if r[0] == "FEASIBLE"]
                if ok:
                    return min(ok)
            # Bounded window: 4 levels below the lowest tried. Far below the
            # cap the skeleton is too short to serve every consumer, and
            # marching on only spreads the budget thinner (measured: the user
            # city went down to k=97 with every level unfinished).
            lowest = min(results) if results else k_top
            window = [kk for kk in (lowest - 4 * i for i in range(1, BOUNDARY_LEVELS + 1))
                      if kk >= 1]
            step = max(1, self.concurrent_levels)
            for i in range(0, len(window), step):
                if _should_stop():
                    return None
                ks = window[i:i + step]
                boundary_info["probed"].extend(ks)
                ok = [kk for kk, r in _probe_ks(ks).items() if r[0] == "FEASIBLE"]
                if ok:
                    return min(ok)
            # Then spend what is left finishing unfinished levels, top first.
            while not _should_stop():
                retry = sorted((kk for kk in results if _needs_probe(kk)), reverse=True)
                if not retry:
                    return None
                ok = [kk for kk, r in _probe_ks(retry[:step]).items() if r[0] == "FEASIBLE"]
                if ok:
                    return min(ok)
            return None

        boundary_info: dict = {"probed": []}

        def _mutation():
            """N6: the skeleton-mutation climb, last polish before seed polish
            and the exact finish, until mutation_end. None when off or idle."""
            if not self.mutation_polish or latest["layout"] is None:
                return None
            from foeopt.mutation_polish import polish_mutation
            with profile.timed("finish_mutation_polish"):
                return polish_mutation(self, latest["layout"], latest["achieved"],
                                       mutation_end, list(self.solved_networks),
                                       on_improvement, should_stop,
                                       starts=self.mutation_starts, init_args=init_args)

        def finish():
            if latest["layout"] is not seed_layout:
                trim_latest(hard_deadline)
            if self.exact_finish and latest["layout"] is not None:
                with profile.timed("finish_exact"):
                    return self._apply_exact_finish(latest, on_improvement, hard_deadline,
                                                    should_stop)
            return None

        full_lanes_info = None
        try:
            if (self.full_lanes and latest["layout"] is None
                    and not (should_stop is not None and should_stop())):
                from foeopt.full_lanes import START_SHARE, lane_city, run_phase
                if lane_city(layout):
                    _phase("full_lanes")
                    with profile.timed("full_lanes"):
                        full_lanes_info = run_phase(
                            self, min(time.monotonic() + START_SHARE * self.time_box,
                                      _walk_end()),
                            on_improvement, should_stop,
                            record_sat=getattr(params, "sat_recorder", None))
                    full_lanes_info["when"] = "start"
            if self.corpus_dir:
                corpus = CorpusWriter(self.corpus_dir, layout)
            if use_queue:
                from foeopt.work_queue import LevelQueue

                def _level_update(kk, res):
                    # the rest of an answered level found a (better) layout
                    results[kk] = res
                    if on_status is not None:
                        on_status(kk, res[0], 0, 0)

                queue = LevelQueue(layout, region, consumers, rng, params,
                                   workers=self.workers, init_args=init_args,
                                   on_improvement=on_improvement, corpus=corpus,
                                   scorer=self.scorer,
                                   score_threshold=self.score_threshold,
                                   filler_stats=filler_stats, coverage=level_coverage,
                                   on_level_update=_level_update,
                                   should_stop=should_stop,
                                   early_publish=self.early_publish)

            def _end_walk():
                """Queue only: book the leftover tasks (the rest of FEASIBLE
                levels, which the batch path would have finished before moving
                on) until the live walk end, then stop the workers -- polish
                runs in this process with every thread."""
                if queue is not None:
                    queue.drain(until=_walk_end())
                    queue.close()
                profile.event("walk_end")

            truncated = False

            if self.k_start == "auto":
                k = pick_k_start(layout, self.pattern_family)
            else:
                k = self.k_start

            _phase("walk")
            st, _ = level(k)
            if st != "FEASIBLE":
                k_max = len(layout.region.cells) - sum(
                    b.footprint.width * b.footprint.length for b in layout.buildings)
                if self.concurrent_levels > 1:
                    while st != "FEASIBLE" and k < k_max:
                        if _should_stop():
                            truncated = True
                            break
                        batch_ks = [kk for kk in
                                   (k + 4 * i for i in range(1, self.concurrent_levels + 1))
                                   if kk <= k_max]
                        if not batch_ks:
                            break
                        batch = levels(batch_ks)
                        feasible_ks = [kk for kk in batch_ks if batch[kk][0] == "FEASIBLE"]
                        if feasible_ks:
                            k = min(feasible_ks)
                            st = "FEASIBLE"
                        elif any(batch[kk][0] == "UNDERSAMPLED" and _needs_probe(kk)
                                 for kk in batch_ks):
                            # Levels that merely ran out of slice are not
                            # refutations. Climbing past them would abandon
                            # untested ground AND move away from the good k.
                            continue
                        else:
                            k = max(batch_ks)
                            st = batch[k][0]
                else:
                    while st != "FEASIBLE" and k < k_max:
                        if _should_stop():
                            truncated = True
                            break
                        k += 4
                        st, _ = level(k)
                if st != "FEASIBLE" and not _should_stop():
                    found = _boundary_search(k)
                    if found is not None:
                        k, st = found, "FEASIBLE"
                if st != "FEASIBLE":
                    _end_walk()
                    if (self.full_lanes and latest["layout"] is None
                            and not (should_stop is not None and should_stop())
                            and mutation_end - time.monotonic() > 20):
                        # Fallback for big, nearly full cities whose players build
                        # straight lanes (foeopt/full_lanes.py): only when the walk
                        # found nothing, so every other city is unchanged.
                        from foeopt.full_lanes import run_phase
                        _phase("full_lanes")
                        with profile.timed("full_lanes"):
                            start_info = full_lanes_info
                            full_lanes_info = run_phase(
                                self, mutation_end, on_improvement, should_stop,
                                record_sat=getattr(params, "sat_recorder", None),
                                seed=1 if start_info else 0)
                        full_lanes_info["when"] = "fallback"
                        if start_info:
                            full_lanes_info["start"] = start_info
                    # The walk found nothing, but a seeded incumbent (the uploaded
                    # city) still gets the rebased polish and the exact finish.
                    rebase_info = None
                    if self.rebase_s > 0 and latest["layout"] is not None:
                        from foeopt.incumbent_polish import polish_rebased
                        with profile.timed("finish_rebased_polish"):
                            rebase_info = polish_rebased(
                                self, latest["layout"], latest["achieved"], polish_deadline,
                                on_improvement, should_stop, k=latest["k"])
                    mutation_info = _mutation()
                    exact_info = finish()
                    return {"verdict": "FAMILY_TOO_WEAK", "walk_complete": not truncated,
                            "full_lanes": full_lanes_info,
                            "rebased_first": first_info,
                            "best_achieved": latest["achieved"], "seed_input": seed_info,
                            "rebased_polish": rebase_info, "exact_finish": exact_info,
                            "mutation_polish": mutation_info,
                            "deadline_hit": _should_stop(), "results": results,
                            "boundary_descent": boundary_info["probed"],
                            "profile": profile.as_dict(self.workers),
                            "callback_errors": _callback_errors(cb_errors),
                            "filler_failures": summarise_fillers(filler_stats),
                            "level_coverage": level_coverage,
                            "undersampled_levels": sum(
                                1 for r in results.values() if r[0] == "UNDERSAMPLED")}

            lo_feasible = k
            if self.concurrent_levels > 1:
                while True:
                    if _should_stop():
                        truncated = True
                        break
                    batch_ks = [kk for kk in
                               (lo_feasible - 4 * i for i in range(1, self.concurrent_levels + 1))
                               if kk >= 1]
                    if not batch_ks:
                        break
                    batch = levels(batch_ks)
                    feasible_ks = [kk for kk in batch_ks if batch[kk][0] == "FEASIBLE"]
                    if len(feasible_ks) == len(batch_ks):
                        lo_feasible = min(batch_ks)
                    elif any(batch[kk][0] == "UNDERSAMPLED" and _needs_probe(kk)
                             for kk in batch_ks):
                        # Do not end the descent on levels we never finished
                        # probing -- that is giving up with budget on the clock.
                        continue
                    elif feasible_ks:
                        lo_feasible = min(feasible_ks)
                        break
                    else:
                        break
            else:
                while True:
                    if _should_stop():
                        truncated = True
                        break
                    nxt = lo_feasible - 4
                    if nxt < 1:
                        break
                    st, _ = level(nxt)
                    if st == "FEASIBLE":
                        lo_feasible = nxt
                    else:
                        break

            lo, hi = lo_feasible - 4, lo_feasible
            while hi - lo > 1:
                if _should_stop():
                    truncated = True
                    break
                mid = (lo + hi) // 2
                st, _ = level(mid)
                if st == "FEASIBLE":
                    hi = mid
                else:
                    lo = mid

            _end_walk()
            best = min((r[1] for r in results.values() if r[1] is not None), default=None)
            objective_info = None
            # rebase_s, and before it union_polish, come off the END of the
            # polish window (same deadline): objective | union | rebase.
            rebase_cut = min(self.rebase_s, objective_reserve)
            union_cut = min(self.rebase_s + self.union_polish, objective_reserve)
            if best is not None and objective_reserve > 0:
                with profile.timed("finish_objective_polish"):
                    objective_info = self._apply_objective_polish(
                        sat_cands, best, on_improvement,
                        polish_deadline - union_cut, should_stop)
                # summed candidate wall vs the phase wall shows the overlap
                for row in objective_info.get("per_skeleton", ()):
                    profile.add("polish_candidate", row.get("wall_s", 0.0))
                if objective_info["after"] is not None and objective_info["after"] < best:
                    best = objective_info["after"]
            union_info = None
            if self.union_polish > 0 and latest["layout"] is not None:
                from foeopt.union_polish import polish_union
                with profile.timed("finish_union_polish"):
                    union_info = polish_union(self, latest["layout"], latest["achieved"],
                                              polish_deadline - rebase_cut,
                                              list(self.solved_networks), on_improvement,
                                              should_stop, k=latest["k"])
            rebase_info = None
            if self.rebase_s > 0 and latest["layout"] is not None:
                from foeopt.incumbent_polish import polish_rebased
                with profile.timed("finish_rebased_polish"):
                    rebase_info = polish_rebased(self, latest["layout"], latest["achieved"],
                                                 polish_deadline, on_improvement,
                                                 should_stop, k=latest["k"])
            mutation_info = _mutation()
            polish_info = None
            if best is not None and self.seed_polish > 0:
                with profile.timed("finish_seed_polish"):
                    polish_info = self._apply_seed_polish(best_holder, on_improvement,
                                                          should_stop=_stop_polish,
                                                          incumbent=latest["achieved"])
            exact_info = finish()
            if latest["achieved"] is not None:
                best = latest["achieved"] if best is None else min(best, latest["achieved"])
            # UNDERSAMPLED counts as unknown: the level was not finished, so it
            # is no more a refutation than an undecided probe is.
            unknowns = sum(1 for r in results.values()
                           if r[0] in ("INCONCLUSIVE", "UNDERSAMPLED"))
            return {"verdict": "DONE", "rebased_first": first_info,
                    "full_lanes": full_lanes_info,
                    "lowest_feasible_k_probed": hi if best is not None else None,
                    "best_achieved": best, "inconclusive_levels": unknowns,
                    "walk_complete": not truncated, "deadline_hit": _should_stop(),
                    "seed_polish": polish_info,
                    "boundary_descent": boundary_info["probed"],
                    "profile": profile.as_dict(self.workers),
                    "callback_errors": _callback_errors(cb_errors),
                    "objective_polish": objective_info,
                    "rebased_polish": rebase_info,
                    "union_polish": union_info,
                    "mutation_polish": mutation_info,
                    "seed_input": seed_info,
                    "exact_finish": exact_info,
                    "filler_failures": summarise_fillers(filler_stats),
                    "level_coverage": level_coverage,
                    "undersampled_levels": sum(
                        1 for r in results.values() if r[0] == "UNDERSAMPLED"),
                    "results": results}
        finally:
            if queue is not None:
                queue.close(abort=True)  # no-op after a normal walk end
            if corpus is not None:
                corpus.close()
            if pool is not None:
                pool.close()
                pool.join()
