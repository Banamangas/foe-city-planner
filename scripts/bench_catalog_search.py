"""Measure /api/catalog, including city lookup and response serialization.

    FOEOPT_NO_UPDATE=1 python -m scripts.bench_catalog_search
"""
import hashlib
import json
import statistics
import time

from scripts.bench import machine_lock
from tests.test_export_v3 import _v3
from webapp.app import create_app


def benchmark():
    client = create_app(db_path=":memory:").test_client()
    data = _v3()
    data["storedBuildings"] = [{"metaId": "W_MultiAge_GR25A2"}] * 2
    city = client.post("/api/load", json=data).get_json()["city_id"]
    queries = ("", "a", "m", "mo", "mou", "moul", "moulin", "gr25", "no-such-item")

    def sweep():
        responses = []
        for lang in ("fr", "en"):
            for q in queries:
                r = client.get("/api/catalog", query_string={"city_id": city, "lang": lang, "q": q})
                if r.status_code != 200:
                    raise RuntimeError(r.status_code)
                responses.append(r.data)
        return responses

    t = time.perf_counter()
    first = sweep()
    first_s = time.perf_counter() - t
    elapsed = []
    for _ in range(7):
        t = time.perf_counter()
        rows = sweep()
        elapsed.append(time.perf_counter() - t)
        if rows != first:
            raise ValueError("Catalog changed during benchmark")
    return {"queries": len(first), "first_ms": round(first_s * 1000, 2),
            "median_ms": round(statistics.median(elapsed) * 1000, 2),
            "digest": hashlib.sha256(b"".join(first)).hexdigest()[:16]}


if __name__ == "__main__":
    with machine_lock(True, "catalog search"):
        print(json.dumps(benchmark()))
