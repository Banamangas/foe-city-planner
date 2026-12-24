"""Publication checks. The public manifest contains aggregates and coverage for public building IDs."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
from statistics import median

from foeopt.catalog import Catalog
from foeopt.efficiency import ASSET, METRICS, ORDER, decode


def profile(rows):
    eras = Counter()
    samples = [[] for _ in METRICS]
    for _, era, w, h, road, limited, values in rows:
        eras[era] += 1
        for index, value in zip(values[::2], values[1::2]):
            if value:
                samples[index].append(value)
    return {"eras": dict(eras), "metrics": {
        name: {"count": len(v), "min": min(v), "median": median(v), "max": max(v)}
        if v else {"count": 0}
        for name, v in zip(METRICS, samples)
    }}


def read_previous(path):
    previous = json.loads(path.read_bytes())
    # Bootstrap the first quality comparison from the last published asset.
    if "quality" not in previous:
        blob = (path.parent / ASSET).read_bytes()
        if hashlib.sha256(blob).hexdigest() != previous["sha256"]:
            raise ValueError("Invalid previous statistics checksum")
        previous["quality"] = profile(decode(blob)["rows"])
        previous["bootstrap"] = True
    return previous


def check(rows, previous, source_keys):
    current = profile(rows)
    old = (previous or {}).get("quality", {})
    problems = []
    report = ["### Offline statistics", "",
              f"{len(rows)} rows across {len(current['eras'])} supported eras.", "",
              "| Era | Rows | Previous |", "|---|---:|---:|"]
    for era in ORDER:
        n = current["eras"].get(era, 0)
        before = old.get("eras", {}).get(era, 0)
        if before and n < before * .9:
            problems.append(f"Lost era coverage for {era} ({before} to {n})")
        report.append(f"| {era} | {n} | {before} |")
    report.extend(["", "| Statistic | Nonzero | Previous | Min | Median | Max | Changes |",
                   "|---|---:|---:|---:|---:|---:|---|"])
    for key, stats in current["metrics"].items():
        prior = old.get("metrics", {}).get(key, {})
        n, before = stats["count"], prior.get("count", 0)
        changes = []
        if key not in source_keys:
            changes.append("absent")
        if not n and (before or key in ("forge_points", "Red Attack")):
            problems.append(f"Missing statistic {key}")
        elif before and n < before * .5:
            problems.append(f"Lost over half of {key} ({before} to {n})")
        if n and not before:
            changes.append("new" if old else "baseline")
        if before and n:
            for field in ("count", "min", "median", "max"):
                if abs(stats[field] - prior[field]) > abs(prior[field]) * .25:
                    changes.append(field)
        report.append(f"| {key} | {n} | {before} | {stats.get('min', '-')} | "
                      f"{stats.get('median', '-')} | {stats.get('max', '-')} | {', '.join(changes)} |")
    # Keep arbitrary API field names out of public release assets and workflow commands.
    extra = sorted(source_keys - set(METRICS) - {"population"})
    if extra:
        print("Unmapped numeric keys:", json.dumps(extra))
    report.extend(["", *problems])
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(path).open("a", encoding="utf-8") as f:
            print(*report, sep="\n", file=f)
    if problems:
        raise ValueError("Unsafe statistics update. " + ", ".join(problems))
    return current


def report_chains(chains):
    links = [v for v in chains.values() if v["role"] == "link"]
    families = {v["id"] for v in links}
    eras = {era for v in links for era in v["bonuses"] if era in ORDER}
    line = f"Chain families · {len(families)} | Pieces · {len(links)} | Supported eras · {len(eras)}"
    print(line)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(path).open("a", encoding="utf-8") as f:
            print("\n" + line, file=f)


def verify_chains(catalog, data):
    """Check the W_ families served by the API against the independent game catalogue."""
    geometry = Catalog(catalog)
    expected = {cid: family for cid in catalog if cid.startswith("W_")
                and (family := geometry.chain_id(cid))}
    chains = data.get("chains", {})
    if not expected or any(chains.get(cid, {}).get("id") != family
                           for cid, family in expected.items()):
        raise ValueError("Missing or mismatched chain members in the offline statistics")
    # A missing row and its corresponding bonus can disappear together.
    # Check every supported era even when the remaining rows are self-consistent.
    ages = {cid: set() for cid in expected}
    for cid, era, *_ in data["rows"]:
        if cid in ages:
            ages[cid].add(era)
    for cid, eras in ages.items():
        if not eras.issuperset(ORDER):
            raise ValueError(f"Incomplete chain era coverage for {cid}")
    report_chains(chains)
