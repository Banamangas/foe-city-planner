"""Cheap pre-launch features of a skeleton (no solver), for the UNKNOWN study."""
from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from foeopt import roads_first as rf
from foeopt.model import Footprint

_ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))


def features(pat, lay) -> dict:
    region = set(lay.region.cells)
    cons = lay.road_needing()
    fillers = [b for b in lay.buildings if not b.needs_road and not b.is_townhall]
    th_cells = set(pat.th.cells())
    roads = set(pat.roads)
    blocked = roads | th_cells
    free = region - blocked
    c_area = sum(b.footprint.width * b.footprint.length for b in cons)
    f_area = sum(b.footprint.width * b.footprint.length for b in fillers)
    classes = rf._size_classes(cons)
    coverable = set()
    ratios = []
    anchors_total = 0
    per_class = {}
    for key, members in classes.items():
        if key[3] >= 2:
            continue
        opts = rf._anchor_candidates(members[0], region, blocked, pat.roads)
        anchors_total += len(opts)
        w, l = key[0], key[1]
        cov = set()
        for x, y in opts:
            cov |= Footprint(x, y, w, l).cells()
        coverable |= cov
        ratios.append(len(opts) / len(members))
        per_class[f"{w}x{l}"] = (len(members), len(opts), len(cov))
    frontage = {c for c in free if any((c[0] + dx, c[1] + dy) in roads for dx, dy in _ORTHO)}
    cap = sum(min(3, sum(1 for dx, dy in _ORTHO if (c[0] + dx, c[1] + dy) in free))
              for c in roads)
    n1 = sum(1 for b in cons if b.road_level < 2)
    return {
        "k": len(roads),
        "free": len(free),
        "slack_all": len(free) - c_area - f_area,
        "slack_cons": len(free) - c_area,
        "coverable": len(coverable),
        "cover_slack": len(coverable) - c_area,
        "cover_ratio": round(c_area / max(1, len(coverable)), 4),
        "frontage": len(frontage),
        "cap_slack": cap - n1,
        "min_anchor_ratio": round(min(ratios), 2) if ratios else None,
        "anchors_total": anchors_total,
        "per_class": per_class,
        "qi": (pat.params or {}).get("quality_index"),
    }
