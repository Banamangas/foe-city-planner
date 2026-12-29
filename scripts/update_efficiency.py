"""Build the numeric offline snapshot from the authenticated bulk catalogue.

Run as python -m scripts.update_efficiency. Only the scheduled publisher needs
FOE_API_KEY. The player app never imports this module.
"""
import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path

from foeopt.efficiency import ASSET, BOOSTS, MANIFEST, METRICS, ORDER, SCHEMA, decode
from scripts.catalog_api import Client
from scripts.statistics_quality import check, read_previous, report_chains, verify_chains

PAGE_SIZE = 1000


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
    # "Pick one of these productions": the plain totals add up every option.
    # The API gives the totals of the 24h option as replacements, not deltas.
    if "production_choice" in a:
        choice = a["production_choice"]
        if isinstance(choice, dict) and choice.get("status") == "unresolved":
            # Never score mutually exclusive alternatives as a single reward.
            return None
        if (not isinstance(choice, dict) or choice.get("status") != "resolved"
                or choice.get("selected_seconds") != 86400
                or not isinstance(choice.get("values"), dict) or not choice["values"]):
            raise ValueError(f"Unusable production choice for {cid} at {era}")
        raw.update(choice["values"])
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


def boost_values(source, where):
    values = [0 if source.get(key) is None else source[key] for key in BOOSTS]
    if any(type(n) not in (float, int) or not math.isfinite(n) for n in values):
        raise ValueError(f"Bad production boost for {where}")
    return values if any(values) else None


def collect_boosts(boosts, item):
    a = item["analysis"]
    values = boost_values({**a["extra"], **a["metrics"]}, a["building_id"])
    if values:
        boosts.setdefault(a["building_id"], {})[a["era"]] = values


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
        if boosts := boost_values(chain["bonuses"], cid):
            member.setdefault("boosts", {})[era] = boosts


def previous_coverage(prior):
    """Bridge the first upgrade from the verified, count-only #34 snapshot."""
    if "choice_coverage" in prior:
        return prior["choice_coverage"]
    if not prior.get("choices"):
        return {}
    baseline = json.loads(Path(__file__).with_name("choice_baseline.json").read_bytes())
    return baseline["choice_coverage"] if prior.get("sha256") == baseline["sha256"] else {}


def pages_needed(meta, previous, force, *, require_chains=True):
    version = meta["data_updated_at"]
    chain_version = meta.get("chain_bonus_version", 0)
    if require_chains and chain_version != 1:
        raise ValueError("Chain-aware API required for publication")
    if chain_version not in (0, 1) or (previous or {}).get("chain_version", 0) > chain_version:
        raise ValueError("Chain-aware API required. Keeping previous statistics.")
    # An API without the 24h totals is accepted until the first snapshot has them.
    choice_version = meta.get("production_choice_version", 0)
    if (type(choice_version) is not int or choice_version not in (0, 1)
            or (previous or {}).get("choice_version", 0) > choice_version):
        raise ValueError("The API no longer reports 24h productions. Keeping previous statistics.")
    total = meta["record_counts"]["building_eras"]
    if not version or type(total) is not int or not 0 < total <= 250_000:
        raise ValueError("Invalid source manifest")
    if (not force and previous and not previous.get("bootstrap")
            and previous.get("schema") == SCHEMA
            and previous.get("chain_version") == chain_version
            and previous.get("choice_version", 0) == choice_version
            # Snapshots published before the boosts are rebuilt once.
            and "boosts" in previous and (not require_chains or previous["boosts"] > 0)
            and previous.get("version") == version and previous.get("total") == total):
        return 0
    return math.ceil(total / PAGE_SIZE)


def build(output, previous=None, force=False, fetch=None, *, catalog=None, meta=None, client=None):
    if fetch is None:
        client = client or Client()
        fetch = client.catalogue
    if meta is None:
        meta = fetch("manifest")
    if not pages_needed(meta, previous, force, require_chains=catalog is not None):
        return False
    version = meta["data_updated_at"]
    chain_version = meta.get("chain_bonus_version", 0)
    choice_version = meta.get("production_choice_version", 0)
    # Bit i represents the era at index i in the snapshot's stable era order.
    # A new variant must never hide the loss of an older one in the total.
    coverage = {}
    unresolved = 0
    total = meta["record_counts"]["building_eras"]
    offset, rows = 0, []
    source_keys = set()
    chains, boosts = {}, {}
    while offset < total:
        if client is not None:
            client.require(math.ceil((total - offset) / PAGE_SIZE))
        page = fetch(f"buildings?view=analysis&include_raw=false&limit={PAGE_SIZE}&offset={offset}")
        items = page["buildings"]
        if (page["data_updated_at"] != version or page["total"] != total
                or page["offset"] != offset or page["count"] != len(items)
                or not items or offset + len(items) > total):
            raise ValueError("Catalogue changed or incomplete during refresh")
        for item in items:
            row = compact(item)
            choice = item["analysis"].get("production_choice")
            if row is None:
                if isinstance(choice, dict) and choice.get("status") == "unresolved":
                    unresolved += 1
            else:
                rows.append(row)
                if choice:
                    cid, era = row[:2]
                    coverage[cid] = coverage.get(cid, 0) | (1 << ORDER[era])
                collect_chain(chains, item)
                collect_boosts(boosts, item)
                for section in ("metrics", "extra"):
                    source_keys.update(k for k, v in item["analysis"][section].items()
                                       if type(v) in (float, int))
        offset += len(items)
    resolved = sum(mask.bit_count() for mask in coverage.values())
    prior = previous or {}
    if choice_version and (resolved < max(1, prior.get("choices", 0))
                           or any(coverage.get(cid, 0) & mask != mask
                                  for cid, mask in previous_coverage(prior).items())):
        raise ValueError("Incomplete 24h production data. Keeping previous statistics.")
    boost_count = sum(map(len, boosts.values()))
    if catalog is not None and not boost_count:
        raise ValueError("No production boosts in the catalogue. Keeping previous statistics.")
    if boost_count < prior.get("boosts", 0) * .9:
        raise ValueError("Unexpected loss of production boosts")
    if len(rows) < total * .9 or (previous and len(rows) < previous["count"] * .9):
        raise ValueError("Unexpected loss of statistics")
    quality = check(rows, previous, source_keys)
    links = {cid for cid, member in chains.items() if member["role"] == "link"}
    if (chain_version and not links) or len(links) < (previous or {}).get("chain_links", 0):
        raise ValueError("Incomplete chain data")
    data = {"schema": SCHEMA, "version": version, "metrics": METRICS, "rows": rows, "chains": chains,
            "boosts": boosts}
    if choice_version:
        data["choice_version"] = choice_version
    print(f"24h productions: {resolved} resolved, {unresolved} unresolved")
    print(f"Production boosts: {boost_count} building and era rows, {len(boosts)} buildings")
    blob = gzip.compress(json.dumps(data, separators=(",", ":"), allow_nan=False).encode(), mtime=0)
    decode(blob)
    if catalog is not None:
        verify_chains(catalog, data)
    else:
        report_chains(chains)
    manifest = {"schema": SCHEMA, "version": version, "count": len(rows),
                "chain_version": chain_version, "chain_links": len(links),
                "choice_version": choice_version, "choices": resolved,
                "boosts": boost_count, "choice_coverage": coverage, "unresolved_choices": unresolved,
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
