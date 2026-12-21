"""Time just the local cleanup on one export or a folder of city exports.

    python -m scripts.bench_trim_roads /path/to/cities

The timer excludes loading, serialization and independent verification.
Saved layouts contain entity IDs. Keep them out of source control.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

from foeopt.legality import check
from foeopt.loader import UnknownBuildings, load_layout
from foeopt.trim_roads import trim_roads
from scripts.bench import machine_lock
from scripts.verify_layout_file import verify
from webapp.collector import layout_to_dict


def benchmark(source: Path, output: Path) -> dict:
    paths = sorted(source.rglob("*.json")) if source.is_dir() else [source]
    elapsed = []
    before = after = improved = unknown = 0
    for path in paths:
        # Do not feed previous benchmark output back into the loader.
        if output.resolve() in path.resolve().parents:
            continue
        try:
            city = load_layout(str(path))
        except UnknownBuildings as exc:
            print(f"Skipping {path} (missing definitions for {', '.join(exc.ids)})", file=sys.stderr)
            unknown += 1
            continue
        if not check(city, city).ok:
            raise ValueError(f"Invalid starting layout in {path}")
        start = time.perf_counter()
        result = trim_roads(city)
        elapsed.append(time.perf_counter() - start)
        n = len(result.roads)
        target = output / (path.relative_to(source) if source.is_dir() else path.name)
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_text(json.dumps({**layout_to_dict(result), "achieved": n}), encoding="utf-8")
        if n > len(city.roads) or not verify(city, json.loads(target.read_text(encoding="utf-8")))["ok"]:
            raise ValueError(f"Invalid or worse saved layout in {target}")
        before += len(city.roads)
        after += n
        improved += n < len(city.roads)
    if not elapsed:
        raise ValueError("No supported city exports found")
    return {"cities": len(elapsed), "unknown": unknown, "improved": improved,
            "before": before, "after": after, "saved": before - after,
            "median_ms": round(1000 * statistics.median(elapsed), 2),
            "total_s": round(sum(elapsed), 4)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    with machine_lock(True, "trim-roads"):
        print(json.dumps(benchmark(args.source, Path("output/trim-roads"))))
