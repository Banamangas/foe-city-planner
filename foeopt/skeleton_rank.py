"""Rank candidate road skeletons before they are probed.

A skeleton is scored by its *tight ratio*: for each size class of one-lane
road buildings, count the anchor spots where a member of that class would fit
(inside the region, on no road or Town Hall cell, with a road on its border),
divide by the number of members, and take the minimum over classes. A small
tight ratio means some class barely fits, so CP-SAT is likely to need extra
roads or to fail. Ties break on the total number of spots.

Measured on rebuilt FR16 (100 skeletons x 3 solver seeds, Dec 2026): Spearman
rho -0.64 between tight ratio and final road count (-0.87 at a fixed k), the
best of ~20 skeleton features tried. End to end, ranking the queue by it gave
16 better / 6 worse / 17 tied runs over 39 seeded 300 s pairs, and ~6 fewer
roads per run when the uploaded city cannot be used as a start.

`make_tight_ratio_scorer` computes the score with integral images (numpy is
already required by ortools), 9-12x faster than the set-based reference
`tight_ratio`, which the tests use to check that both agree.
"""
from __future__ import annotations

import numpy as np

from foeopt import roads_first as rf
from foeopt.model import Footprint, contact_cells


def _one_lane_classes(layout):
    """[(representative building, member count)] for one-lane size classes."""
    out = []
    for members in rf._size_classes(layout.road_needing()).values():
        b = members[0]
        if b.road_level < 2:
            out.append((b, len(members)))
    return out


def tight_ratio(layout, pat) -> float:
    """Reference (set-based) tight ratio of skeleton `pat`. Slow; for tests."""
    region = set(layout.region.cells)
    x0, y0, x1, y1 = rf._bbox(region)
    roads = pat.roads
    blocked = set(roads) | set(pat.th.cells())
    ratios, tot = [], 0
    for b, n in _one_lane_classes(layout):
        w, l = b.footprint.width, b.footprint.length
        fit = {(x, y) for y in range(y0, y1 - l + 2) for x in range(x0, x1 - w + 2)
               if Footprint(x, y, w, l).cells() <= region}
        contact = list(contact_cells(b, 0, 0))
        touch = {(rx - dx, ry - dy) for rx, ry in roads for dx, dy in contact} & fit
        cover = {(cx - i, cy - j) for cx, cy in blocked for i in range(w) for j in range(l)}
        spots = len(touch - cover)
        ratios.append(spots / n)
        tot += n * spots
    return (min(ratios) if ratios else 0.0) + tot * 1e-6


def _integral(a):
    s = np.zeros((a.shape[0] + 1, a.shape[1] + 1), dtype=np.int32)
    s[1:, 1:] = a.cumsum(0).cumsum(1)
    return s


def _box(s, h, w, rows, cols, dr, dc):
    """Sums of the h x w boxes with top-left (r + dr, c + dc), r < rows, c < cols."""
    return (s[dr + h:dr + h + rows, dc + w:dc + w + cols] - s[dr:dr + rows, dc + w:dc + w + cols]
            - s[dr + h:dr + h + rows, dc:dc + cols] + s[dr:dr + rows, dc:dc + cols])


def make_tight_ratio_scorer(layout):
    """Return score(pat) -> float, equal to `tight_ratio(layout, pat)`.

    Region fit masks are built once; each call builds two integral images
    (roads, roads + Town Hall) and takes vectorised box sums. Composite
    buildings with a declared contact edge fall back to the set-based count.
    """
    region = set(layout.region.cells)
    x0, y0, x1, y1 = rf._bbox(region)
    width, height = x1 - x0 + 1, y1 - y0 + 1
    pad = 1                                   # keeps the border slices inside the array
    shape = (height + 2 * pad, width + 2 * pad)
    reg = np.zeros(shape, dtype=np.int8)
    for (x, y) in region:
        reg[y - y0 + pad, x - x0 + pad] = 1
    reg_sum = _integral(reg)
    grid, sets = [], []
    for b, n in _one_lane_classes(layout):
        w, l = b.footprint.width, b.footprint.length
        if b.contact is not None:
            fit = {(x, y) for y in range(y0, y1 - l + 2) for x in range(x0, x1 - w + 2)
                   if Footprint(x, y, w, l).cells() <= region}
            sets.append((fit, list(contact_cells(b, 0, 0)), w, l, n))
            continue
        rows, cols = height - l + 1, width - w + 1
        fit = (_box(reg_sum, l, w, rows, cols, pad, pad) == w * l
               if rows > 0 and cols > 0 else None)
        grid.append((fit, w, l, n))

    def score(pat) -> float:
        roads = np.zeros(shape, dtype=np.int8)
        for (x, y) in pat.roads:
            roads[y - y0 + pad, x - x0 + pad] = 1
        blocked = roads.copy()
        for (x, y) in pat.th.cells():
            blocked[y - y0 + pad, x - x0 + pad] = 1
        r_sum, b_sum = _integral(roads), _integral(blocked)
        ratios, tot = [], 0
        for fit, w, l, n in grid:
            if fit is None:
                ratios.append(0.0)
                continue
            rows, cols = fit.shape
            free = _box(b_sum, l, w, rows, cols, pad, pad) == 0
            touch = (_box(r_sum, 1, w, rows, cols, pad - 1, pad)       # row above
                     + _box(r_sum, 1, w, rows, cols, pad + l, pad)     # row below
                     + _box(r_sum, l, 1, rows, cols, pad, pad - 1)     # column left
                     + _box(r_sum, l, 1, rows, cols, pad, pad + w)) > 0  # column right
            spots = int(np.count_nonzero(fit & free & touch))
            ratios.append(spots / n)
            tot += n * spots
        if sets:
            rset = pat.roads
            blk = set(rset) | set(pat.th.cells())
            for fit, contact, w, l, n in sets:
                touch = {(rx - dx, ry - dy) for rx, ry in rset for dx, dy in contact} & fit
                cover = {(cx - i, cy - j) for cx, cy in blk for i in range(w) for j in range(l)}
                spots = len(touch - cover)
                ratios.append(spots / n)
                tot += n * spots
        return (min(ratios) if ratios else 0.0) + tot * 1e-6

    return score
