"""Run BEST_PRESET on a rebuilt city and keep every probe in a corpus.

    .venv/bin/python scripts/unknown_probes/collect.py fr16 --box 540 \
        --workers 2 --probe-workers 2 --out output/unknown_probes/fr16

Writes <out>/manifest.json + instances.jsonl (foeopt.corpus format) and
<out>/run.json (result summary). Used by the UNKNOWN-probe study (S6).
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(HERE))

from bench import search_kwargs
from rebuild_city import load

from foeopt.roads_first import RoadsFirstSearch


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("city")
    ap.add_argument("--box", type=float, default=540)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--probe-workers", type=int, default=2)
    ap.add_argument("--seed-input", default="true")
    ap.add_argument("--maxplace", action="store_true", help="use the max-placement probe")
    ap.add_argument("--extra", default="{}", help="JSON overrides on top of BEST_PRESET")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.maxplace:
        import maxplace
        maxplace.install()
    lay, info = load(a.city)
    over = {"workers": a.workers, "probe_workers": a.probe_workers,
            "seed_input": a.seed_input == "true", **json.loads(a.extra)}
    kw = search_kwargs(over, a.box)
    kw["corpus_dir"] = a.out
    t0 = time.monotonic()
    events = []
    res = RoadsFirstSearch(lay, **kw).run(
        on_improvement=lambda L, k, ach: events.append([round(time.monotonic() - t0, 1), ach]))
    out = {"city": a.city, "info": info, "box": a.box, "maxplace": a.maxplace,
           "extra": json.loads(a.extra), "workers": a.workers,
           "probe_workers": a.probe_workers, "best": res.get("best_achieved"),
           "events": events, "wall_s": round(time.monotonic() - t0, 1),
           "levels": {str(k): v[0] for k, v in (res.get("results") or {}).items()},
           "profile": res.get("profile")}
    pathlib.Path(a.out, "run.json").write_text(json.dumps(out, default=str))
    print(json.dumps({k: out[k] for k in ("city", "best", "events", "wall_s", "levels")}))


if __name__ == "__main__":
    main()
