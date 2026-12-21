"""Reproduce the offline analysis benchmark with generated data only.

Run python -m scripts.bench_efficiency after npm ci in frontend.
"""
import gzip
import json
import random
import statistics
import subprocess
from pathlib import Path
from time import perf_counter

from foeopt.efficiency import ERAS, METRICS, SCHEMA, decode, project
from scripts.bench import machine_lock


def fixture():
    rng = random.Random(2026)
    definitions, entities, buildings, rows = {}, [], [], []
    for i in range(1100):
        cid = f"W_MultiAge_TEST{i:04d}A1"
        w, h = rng.randint(2, 6), rng.randint(2, 6)
        definitions[cid] = {"type": "residential", "width": w, "length": h}
        for era in ERAS:
            values = []
            for index in sorted(rng.sample(range(len(METRICS)), 8)):
                values.extend((index, rng.randint(1, 200)))
            rows.append([cid, era, w, h, i % 4 != 0, False, values])
        if i < 400:
            entities.append({"id": i, "era": rng.choice(ERAS), "cityentity_id": cid})
            buildings.append({"entity_id": i, "cityentity_id": cid, "width": w,
                              "length": h, "is_townhall": False})
    city = {"payload": {"currentEra": ERAS[-1], "cityData": entities}, "buildings": buildings}
    return city, definitions, {"version": "generated", "schema": SCHEMA, "metrics": METRICS, "rows": rows}


def dump(obj):
    return json.dumps(obj, separators=(",", ":"), allow_nan=False).encode()


def measure(fn, repetitions):
    timings = []
    for _ in range(repetitions):
        start = perf_counter()
        fn()
        timings.append((perf_counter() - start) * 1000)
    return round(statistics.median(timings), 2)


def main():
    city, definitions, stats = fixture()
    blob = gzip.compress(dump(stats), mtime=0)
    data = decode(blob)
    assert data["rows"] == stats["rows"]

    def response():
        return dump(project(city, data, definitions))

    body = response()
    print(json.dumps({"rows": len(data["rows"]), "snapshot_bytes_gzip": len(blob),
                      "city_response_bytes": len(body), "decode_ms": measure(lambda: decode(blob), 5),
                      "project_and_encode_ms": measure(response, 15)}), flush=True)
    subprocess.run(["node", "bench-efficiency.mjs"], input=body, check=True,
                   cwd=Path(__file__).resolve().parents[1] / "frontend")


if __name__ == "__main__":
    with machine_lock(True, "efficiency"):
        main()
