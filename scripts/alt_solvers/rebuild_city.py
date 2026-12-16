"""Rebuild an approximate city from the saved record layouts (docs/records).

The real city exports are gitignored, so the benchmark of alternative solvers
rebuilds each city from every record layout saved for it:

- region: the union of 4x4 expansion blocks that any record occupies (for
  darkzig, FR16 and FR17 the records fill those blocks exactly, so this is very
  likely the real unlocked area);
- buildings: the record footprints (same ids and sizes in every record);
- road need: a building needs a road iff it touches a road in EVERY record of
  the city (records are legal, so a road-needing building always touches one);
  level 2 iff it touches a 2-lane tile in every record that stores lane levels;
- chains are NOT rebuilt (no catalog ids in the records), so the rebuilt city is
  slightly easier than the real one, for every solver alike.

The output is a FOE Helper "combined" export the normal loader reads, with the
starting layout taken from one chosen record (default: the worst one).
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def records(city: str) -> list[dict]:
    out = []
    for f in sorted(glob.glob(str(ROOT / "docs/records" / f"{city.lower()}-*.json"))):
        d = json.loads(pathlib.Path(f).read_text())
        d["_file"] = pathlib.Path(f).name
        out.append(d)
    return out


def _border(x, y, w, h):
    own = {(x + i, y + j) for i in range(w) for j in range(h)}
    return {(cx + dx, cy + dy) for cx, cy in own
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))} - own


def rebuild(city: str, start: str | None = None) -> tuple[dict, dict]:
    recs = records(city)
    if not recs:
        raise SystemExit(f"no records for {city}")
    occ: set = set()
    for d in recs:
        occ |= {(r[0], r[1]) for r in d["roads"]}
        for x, y, w, h in d["buildings"].values():
            occ |= {(x + i, y + j) for i in range(w) for j in range(h)}
    blocks = sorted({(x // 4, y // 4) for x, y in occ})
    areas = [{"x": bx * 4, "y": by * 4, "width": 4, "length": 4} for bx, by in blocks]

    ids = sorted(recs[0]["buildings"], key=int)
    need = {i: True for i in ids}
    lvl2 = {i: None for i in ids}
    for d in recs:
        roads = {(r[0], r[1]): (r[2] if len(r) > 2 else None) for r in d["roads"]}
        has_lv = any(v is not None for v in roads.values())
        for i in ids:
            x, y, w, h = d["buildings"][i]
            touch = [roads[c] for c in _border(x, y, w, h) if c in roads]
            if not touch:
                need[i] = False
            elif has_lv:
                two = any(v == 2 for v in touch)
                lvl2[i] = two if lvl2[i] is None else (lvl2[i] and two)

    th = str(ids[0]) if "th" not in recs[0] else None
    th_id = "1"
    pick = (max(recs, key=lambda d: d["achieved"]) if start is None
            else next(d for d in recs if d["_file"].startswith(start)))
    ents = {}
    for i in ids:
        x, y, w, h = pick["buildings"][i]
        is_th = i == th_id
        n = 0 if is_th else ((2 if lvl2[i] else 1) if need[i] else 0)
        ents[i] = {"id": int(i), "cityentity_id": f"R_{w}x{h}", "type":
                   "main_building" if is_th else "generic_building",
                   "coords": {"x": x, "y": y}, "size": {"width": w, "length": h},
                   "needsStreet": n}
    nid = 900000
    for r in pick["roads"]:
        lv = r[2] if len(r) > 2 else 1
        ents[str(nid)] = {"id": nid, "cityentity_id": "S_road", "type": "street",
                          "coords": {"x": r[0], "y": r[1]},
                          "size": {"width": 1, "length": 1}, "needsStreet": lv}
        nid += 1
    # Non-empty definitions make the catalog "known" (no chains to check), so
    # the legality gate can return "valid" and seed_input can use the start.
    defs = {e["cityentity_id"]: {"name": e["cityentity_id"], **e["size"]}
            for e in ents.values()}
    data = {"CityMapData": ents, "UnlockedAreas": areas, "CityEntities": defs}
    info = {"city": city, "start_record": pick["_file"], "start_roads": pick["achieved"],
            "best_record": min(d["achieved"] for d in recs),
            "best_file": min(recs, key=lambda d: d["achieved"])["_file"],
            "region_cells": len(blocks) * 16, "buildings": len(ids) - 1,
            "road_needing": sum(need[i] for i in ids if i != th_id),
            "two_lane": sum(bool(lvl2[i]) for i in ids if i != th_id),
            "n_records": len(recs)}
    return data, info


def load(city: str, start: str | None = None):
    import sys
    sys.path.insert(0, str(ROOT))
    from foeopt.loader import load_layout_from_dict
    data, info = rebuild(city, start)
    return load_layout_from_dict(data), info


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("city")
    ap.add_argument("--start")
    ap.add_argument("-o")
    a = ap.parse_args()
    data, info = rebuild(a.city, a.start)
    print(json.dumps(info))
    if a.o:
        pathlib.Path(a.o).write_text(json.dumps(data))
