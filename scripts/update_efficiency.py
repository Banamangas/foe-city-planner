"""Build the numeric offline snapshot from the authenticated bulk catalogue.

Run as python -m scripts.update_efficiency. Only the scheduled publisher needs
FOE_API_KEY. The player app never imports this module.
"""
import argparse
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
from urllib.request import Request, urlopen

from foeopt.efficiency import ASSET, MANIFEST, METRICS, ORDER, SCHEMA, decode
from scripts.statistics_quality import check, read_previous, report_chains, verify_chains

BASE = "https://foe-buildings.duckdns.org/api/v1/catalogue/"


def request(path):
    req = Request(BASE + path, headers={"X-API-Key": os.environ["FOE_API_KEY"]})
    with urlopen(req, timeout=90) as response:
        return json.load(response)


def compact(item):
    a = item["analysis"]
    cid, era = a["building_id"], a["era"]
    if (item["building_id"], item["era"]) != (cid, era):
        raise ValueError("Mismatched analysis keys")
    width, height = a["dimensions"]["width"], a["dimensions"]["height"]
    if era not in ORDER or not width or not height:
        return None
    # Only whitelisted numeric fields may leave the builder. The API puts
    # combat, unit and consumable columns in extra, resources in metrics.
    raw = {**a["extra"], **a["metrics"]}
    if "population" in raw:
        raw["Population"] = raw["population"]
    values = []
    for i, key in enumerate(METRICS):
        n = raw.get(key, 0)
        if type(n) not in (float, int) or not math.isfinite(n):
            raise ValueError(f"Bad numeric field {key}")
        if n:
            values.extend((i, n))
    if not any(k in raw for k in METRICS):
        return None
    limited = str(a.get("limited") or "").lower() not in ("", "no", "false", "0")
    return [cid, era, width, height, a["needs_road"], limited, values]


def collect_chain(chains, item):
    analysis = item["analysis"]
    chain = analysis.get("chain")
    if not chain:
        return
    cid, era = analysis["building_id"], analysis["era"]
    member = chains.setdefault(cid, {"id": chain["id"], "role": chain["role"]})
    if member["id"] != chain["id"] or member["role"] != chain["role"]:
        raise ValueError("Inconsistent chain metadata")
    if member["role"] == "link":
        values = []
        for i, key in enumerate(METRICS):
            n = chain.get("bonuses", {}).get(key, 0)
            if n:
                values.extend((i, n))
        if not values:
            raise ValueError(f"No supported chain bonus for {cid} at {era}")
        member.setdefault("bonuses", {})[era] = values


def build(output, previous=None, force=False, fetch=request, *, catalog=None):
    meta = fetch("manifest")
    version = meta["data_updated_at"]
    chain_version = meta.get("chain_bonus_version", 0)
    if catalog is not None and chain_version != 1:
        raise ValueError("Chain-aware API required for publication")
    if chain_version not in (0, 1) or (previous or {}).get("chain_version", 0) > chain_version:
        raise ValueError("Chain-aware API required. Keeping previous statistics.")
    total = meta["record_counts"]["building_eras"]
    if not version or not 0 < total <= 250_000:
        raise ValueError("Invalid source manifest")
    if (not force and previous and not previous.get("bootstrap")
            and previous.get("schema") == SCHEMA
            and previous.get("chain_version") == chain_version
            and previous.get("version") == version and previous.get("total") == total):
        return False

    offset, rows = 0, []
    source_keys = set()
    chains = {}
    while offset < total:
        page = fetch(f"buildings?view=analysis&include_raw=false&limit=1000&offset={offset}")
        items = page["buildings"]
        if (page["data_updated_at"] != version or page["total"] != total
                or page["offset"] != offset or page["count"] != len(items)
                or not items or offset + len(items) > total):
            raise ValueError("Catalogue changed or incomplete during refresh")
        for item in items:
            row = compact(item)
            if row is not None:
                rows.append(row)
                collect_chain(chains, item)
                for section in ("metrics", "extra"):
                    source_keys.update(k for k, v in item["analysis"][section].items()
                                       if type(v) in (float, int))
        offset += len(items)
    if len(rows) < total * .9 or (previous and len(rows) < previous["count"] * .9):
        raise ValueError("Unexpected loss of statistics")
    quality = check(rows, previous, source_keys)
    links = {cid for cid, member in chains.items() if member["role"] == "link"}
    if (chain_version and not links) or len(links) < (previous or {}).get("chain_links", 0):
        raise ValueError("Incomplete chain data")
    data = {"schema": SCHEMA, "version": version, "metrics": METRICS, "rows": rows, "chains": chains}
    blob = gzip.compress(json.dumps(data, separators=(",", ":"), allow_nan=False).encode(), mtime=0)
    decode(blob)
    if catalog is not None:
        verify_chains(catalog, data)
    else:
        report_chains(chains)
    manifest = {"schema": SCHEMA, "version": version, "count": len(rows),
                "chain_version": chain_version, "chain_links": len(links),
                "total": total, "quality": quality, "sha256": hashlib.sha256(blob).hexdigest()}
    output.mkdir(parents=True, exist_ok=True)
    (output / ASSET).write_bytes(blob)
    (output / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    print(f"{len(rows)} of {total} rows, {len(blob)} bytes")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("dist"))
    parser.add_argument("--catalog", type=Path, required=True, help="Published catalog.json.gz")
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    prior = read_previous(args.previous) if args.previous else None
    with gzip.open(args.catalog, "rt", encoding="utf-8") as source:
        catalog = json.load(source)
    build(args.out, prior, args.force, catalog=catalog)
