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

`make_tight_ratio_scorer` counts the position model's placement masks.
`tight_ratio` is the independent set-based reference used in tests.
"""
from __future__ import annotations

from foeopt import roads_first as rf
from foeopt.anchor_grid import AnchorGrid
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


def make_tight_ratio_scorer(layout):
    """Return score(pat) -> float, equal to `tight_ratio(layout, pat)`."""
    grid = AnchorGrid(*rf._bbox(layout.region.cells))
    region = grid.mask(layout.region.cells)
    classes = _one_lane_classes(layout)

    def score(pat) -> float:
        roads = grid.mask(pat.roads)
        free = region & ~(roads | grid.mask(pat.th.cells()))
        ratios, tot = [], 0
        for b, n in classes:
            spots = grid.adjacent(free, roads, b).bit_count()
            ratios.append(spots / n)
            tot += n * spots
        return (min(ratios) if ratios else 0.0) + tot * 1e-6

    return score
