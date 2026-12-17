"""Re-solve sampled probes (default: the UNKNOWN ones) under another budget or
solver setting. Resumable: rows already in --out (same k, idx) are skipped.

    .venv/bin/python scripts/unknown_probes/resolve.py fr16 output/unknown_probes/fr16-sample.jsonl \
        --limit 300 --probe-workers 2 --procs 2 --out output/unknown_probes/fr16-resolve300.jsonl
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import sample


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("city")
    ap.add_argument("src")
    ap.add_argument("--status", default="UNKNOWN")
    ap.add_argument("--limit", type=float, default=300)
    ap.add_argument("--probe-workers", type=int, default=2)
    ap.add_argument("--procs", type=int, default=2)
    ap.add_argument("--overrides", default="{}")
    ap.add_argument("--max-wall", type=float, default=560)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = pathlib.Path(a.out)
    done = set()
    if out.exists():
        done = {(r["k"], r["idx"]) for r in map(json.loads, out.read_text().splitlines())}
    statuses = set(a.status.split(","))
    src = [json.loads(x) for x in pathlib.Path(a.src).read_text().splitlines()]
    ov = json.loads(a.overrides)
    jobs = [(r["k"], r["idx"], r["pattern"], a.limit, a.probe_workers, ov)
            for r in src if r["status"] in statuses and (r["k"], r["idx"]) not in done]
    est = len(jobs) * a.limit / a.procs
    print(f"{len(jobs)} to do (<= {est:.0f} s)", flush=True)
    t0 = time.monotonic()
    n = 0
    with mp.get_context("fork").Pool(a.procs, initializer=sample._init, initargs=(a.city,)) as pool, \
            out.open("a") as fh:
        it = pool.imap_unordered(sample._probe, jobs)
        for r in it:
            r["overrides"] = ov
            fh.write(json.dumps(r) + "\n")
            fh.flush()
            n += 1
            if time.monotonic() - t0 + a.limit > a.max_wall and n < len(jobs):
                print(f"stopping after {n}; rerun to resume", flush=True)
                pool.terminate()
                break
    print(f"{n} written, {len(jobs) - n} left", flush=True)


if __name__ == "__main__":
    main()
