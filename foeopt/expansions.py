"""Expansion plots of a city: unlocked, still locked, and never available.

FoE Helper v3 exports list the unlocked areas (`mapData`) and the plots of the
map that can never be built on (`blockedAreas`). What is in neither list is a
plot the player has not unlocked yet. Read-only: the search never sees this.
"""
from __future__ import annotations

SIZE = 4  # squares per side of an expansion


def _plots(areas, default=None) -> set[tuple[int, int]] | None:
    """Areas as plot coordinates. None if one is off the expansion grid."""
    if not isinstance(areas, list):
        return None
    out = set()
    for a in areas:
        if not isinstance(a, dict):
            return None
        # The export leaves out a coordinate that is zero.
        box = [a.get("x", 0), a.get("y", 0), a.get("width", default), a.get("length", default)]
        if any(type(n) is not int or n % SIZE or not 0 <= n <= 400 for n in box) or not box[2] or not box[3]:
            return None
        x, y, w, h = (n // SIZE for n in box)
        out.update((i, j) for i in range(x, x + w) for j in range(y, y + h))
    return out


def expansions(payload: dict) -> dict | None:
    """None when the file has no usable map boundary. The boundary is the extent
    of the blocked plots, which must enclose every unlocked one."""
    unlocked, blocked = _plots(payload.get("mapData")), _plots(payload.get("blockedAreas"), SIZE)
    if not unlocked or not blocked or unlocked & blocked:
        return None
    width, height = (max(p[i] for p in blocked) + 1 for i in (0, 1))
    # Each supported boundary has all four corners blocked. A partial
    # export can still have the same maximum x and y as a complete one.
    if not all((x, y) in blocked for x in (0, width - 1) for y in (0, height - 1)):
        return None
    if any(x >= width or y >= height for x, y in unlocked):
        return None
    locked = {(x, y) for x in range(width) for y in range(height)} - unlocked - blocked
    return dict(width=width, height=height, unlocked=sorted(unlocked),
                locked=sorted(locked), blocked=sorted(blocked))
