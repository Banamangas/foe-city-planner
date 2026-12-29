"""Small offline statistics snapshot and exact joins for the analysis view.

The geometry solver deliberately discards individual eras. Join against the
original upload by instance ID, keeping the complete building ID (including
its upgrade suffix). Never infer an upgrade or an era from a field named level.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import logging
import math
import zlib
from functools import lru_cache
from pathlib import Path

from foeopt import catalog_store as store
from foeopt.catalog import Catalog
from foeopt.chain_scores import attach_chains
from foeopt.editing import UNPLACEABLE_TYPES
from foeopt.great_buildings import is_great_building
from foeopt.playstyles import METRICS, PRESETS

ERAS = (
    "BronzeAge", "IronAge", "EarlyMiddleAge", "HighMiddleAge", "LateMiddleAge",
    "ColonialAge", "IndustrialAge", "ProgressiveEra", "ModernEra", "PostModernEra",
    "ContemporaryEra", "TomorrowEra", "FutureEra", "ArcticFuture", "OceanicFuture",
    "VirtualFuture", "SpaceAgeMars", "SpaceAgeAsteroidBelt", "SpaceAgeVenus",
    "SpaceAgeJupiterMoon", "SpaceAgeTitan", "SpaceAgeSpaceHub", "StellarAgeDiscovery",
)
ORDER = {era: i for i, era in enumerate(ERAS)}
SCHEMA = 1
# Production boosts, in percent. They travel beside the rows, not in them: apps
# already installed refuse a snapshot whose list of metrics is not theirs.
BOOSTS = ("FP boost", "Goods Boost", "Guild Goods Production %", "Special Goods Production %")
ASSET = "efficiency.json.gz"
MANIFEST = "efficiency-manifest.json"
BUNDLED = Path(__file__).with_name("data")
log = logging.getLogger(__name__)


def _valid_values(values):
    return (isinstance(values, list) and len(values) % 2 == 0
            and all(type(i) is int and 0 <= i < len(METRICS) for i in values[::2])
            and len(set(values[::2])) == len(values) // 2
            and all(type(n) in (float, int) and math.isfinite(n) and abs(n) <= 1e15
                    for n in values[1::2]))


def _check_boosts(by_id):
    if not isinstance(by_id, dict) or any(
            not isinstance(eras, dict) or any(
                not isinstance(v, list) or len(v) != len(BOOSTS)
                or any(type(n) not in (float, int) or not math.isfinite(n) or abs(n) > 1e6 for n in v)
                for v in eras.values())
            for eras in by_id.values()):
        raise ValueError("Invalid production boosts")


def _inflate(blob: bytes) -> bytes:
    with gzip.GzipFile(fileobj=io.BytesIO(blob)) as gz:
        raw = gz.read(32 * 1024 * 1024 + 1)
    if len(raw) > 32 * 1024 * 1024:
        raise ValueError("Oversized statistics")
    return raw


def decode(blob: bytes) -> dict:
    """Validate the entire replacement before making it visible to the app."""
    return _validate(_inflate(blob))


def choice_version(data: dict) -> int:
    """Missing/zero is the legacy format. Never guess a future projection."""
    if not isinstance(data, dict):
        raise ValueError("Invalid statistics format")
    version = data.get("choice_version", 0)
    if type(version) is not int or version not in (0, 1):
        raise ValueError("Unsupported production choice version")
    return version


def _validate(raw: bytes) -> dict:
    data = json.loads(raw)
    choice_version(data)
    if (data["schema"] != SCHEMA or data["metrics"] != list(METRICS)
            or not isinstance(data["version"], str) or not data["version"]
            or not isinstance(data["rows"], list) or not data["rows"]):
        raise ValueError("Unsupported statistics")
    seen = set()
    for cid, era, w, h, road, limited, values in data["rows"]:
        # An era added after this version shipped is valid here and skipped by
        # project(): rejecting it would stop every later update for old apps.
        if (not isinstance(cid, str) or not cid or not isinstance(era, str) or not era
                or (cid, era) in seen
                or any(type(n) is not int or not 1 <= n <= 100 for n in (w, h))
                or type(road) is not bool or type(limited) is not bool
                or not _valid_values(values)):
            raise ValueError("Invalid building statistics")
        seen.add((cid, era))
    if not any(era in ORDER for _, era in seen):
        raise ValueError("No supported era in the statistics")
    chains = data.get("chains", {})
    if not isinstance(chains, dict):
        raise ValueError("Invalid chains")
    for cid, info in chains.items():
        if (not isinstance(info, dict) or not isinstance(info.get("id"), str)
                or not info["id"] or info.get("role") not in ("head", "link")):
            raise ValueError("Invalid chain member")
        if info["role"] == "link":
            bonuses = info.get("bonuses")
            if not isinstance(bonuses, dict) or not bonuses or any(
                    (cid, era) not in seen or not _valid_values(values) or not values
                    for era, values in bonuses.items()):
                raise ValueError("Invalid chain bonus")
    _check_boosts(data.get("boosts", {}))
    # An empty publication cannot establish that the city has zero boosts.
    # Treat it like older statistics, including when choosing the best cache.
    if not any(data.get("boosts", {}).values()):
        data.pop("boosts", None)
    _check_boosts({cid: v.get("boosts", {}) for cid, v in chains.items()})
    if chains:
        heads = {v["id"] for v in chains.values() if v["role"] == "head"}
        links = {cid: v for cid, v in chains.items() if v["role"] == "link"}
        if (not links or any(v["id"] not in heads for v in links.values())
                or any(cid in links and era not in links[cid]["bonuses"] for cid, era in seen)):
            raise ValueError("Incomplete chain data")
    return data


@lru_cache(maxsize=2)
def _load(path: Path, mtime: int, size: int, require_current: bool) -> dict | None:
    raw = _inflate(path.read_bytes())
    # The publisher writes literal ASCII field names. Skip parsing a legacy
    # cache on upgrade. A matching key still requires full validation.
    if require_current and (b'"chains"' not in raw or b'"choice_version"' not in raw
                            or b'"boosts"' not in raw):
        return None
    data = _validate(raw)
    current = data.get("chains") and choice_version(data) == 1 and "boosts" in data
    return data if current or not require_current else None


def active() -> dict | None:
    cached = store.cache_dir() / ASSET
    bundled = BUNDLED / ASSET
    # A cache from an older app can lack chains, or credit every production of
    # a building that grants one. The bundle comes first then.
    # The same goes for a cache without production boosts.
    # A legacy cache is still usable if the bundle is missing or damaged.
    candidates = [(cached, False)]
    if bundled.is_file():
        candidates = [(cached, True), (bundled, False), (cached, False)]
    for path, require_current in candidates:
        try:
            st = path.stat()
            data = _load(path, st.st_mtime_ns, st.st_size, require_current)
            if data is not None:
                return data
        except FileNotFoundError:
            continue
        except (OSError, EOFError, ValueError, TypeError, KeyError, OverflowError, zlib.error):
            log.warning("Ignoring invalid statistics at %s", path)
    return None


def fetch_manifest() -> dict:
    """Fetch only public release assets. No private API calls or credentials."""
    manifest = json.loads(store._get(store.RELEASE_BASE + MANIFEST, 10))
    choice_version(manifest)
    if manifest["schema"] != SCHEMA:
        raise ValueError("Unsupported statistics version")
    return manifest


def download_verified(manifest: dict) -> tuple[bytes, dict]:
    blob = store._get(store.RELEASE_BASE + ASSET, 20)
    if hashlib.sha256(blob).hexdigest() != manifest["sha256"]:
        raise ValueError("Statistics checksum mismatch")
    new = decode(blob)
    if new["version"] != manifest["version"] or len(new["rows"]) != manifest["count"]:
        raise ValueError("Statistics manifest mismatch")
    if manifest.get("chain_version") == 1:
        links = sum(member["role"] == "link" for member in new.get("chains", {}).values())
        if not links or links != manifest.get("chain_links"):
            raise ValueError("Chain statistics manifest mismatch")
    if choice_version(new) != choice_version(manifest):
        raise ValueError("Production statistics manifest mismatch")
    if manifest.get("boosts", 0) != sum(map(len, new.get("boosts", {}).values())):
        raise ValueError("Production boosts manifest mismatch")
    return blob, new


def refresh(destination: Path | None = None) -> str:
    d = destination or store.cache_dir()
    manifest = fetch_manifest()
    for path in ([d / ASSET] if destination else [d / ASSET, BUNDLED / ASSET]):
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == manifest["sha256"]:
            if path.parent != d and (d / ASSET).exists():
                store._write_atomic(d / ASSET, path.read_bytes())
            return "current"
    blob, _ = download_verified(manifest)
    d.mkdir(parents=True, exist_ok=True)
    store._write_atomic(d / ASSET, blob)
    _load.cache_clear()
    return "updated"


def background_refresh() -> None:
    try:
        refresh()
    except Exception as exc:
        log.warning("Statistics unavailable, keeping the last local copy: %s", exc)


def project(city: dict, data: dict, definitions: dict, app_catalog: dict | None = None,
            *, reference_ids: bool = False) -> dict:
    """City rows retain their own era, except buildings that upgrade
    automatically: those count at the player's. Each eligible type gets one
    catalog vote. An uploaded city's own definitions may lack the upgrade flag,
    so `app_catalog` (the app's building list) decides where it has the id.
    Keep the ID and age until production scoring has joined catalogue boosts."""
    src = city["payload"]
    current = src.get("currentEra")
    entities = src.get("cityData") or src.get("CityMapData") or src.get("entities") or {}
    if isinstance(entities, dict):
        entities = entities.values()
    ages = {str(b.get("id")): b.get("era") for b in entities if isinstance(b, dict)}
    if not isinstance(current, str) or current not in ORDER:
        current = None
    cutoff = ORDER.get(current, -1)
    needed = {b["cityentity_id"] for b in city["buildings"]}
    geometry = Catalog(definitions)
    chains = data.get("chains", {})
    upgrades = Catalog({**definitions, **(app_catalog or {})})
    exact, catalog = {}, {}
    for row in data["rows"]:
        cid, era = row[:2]
        if era not in ORDER:
            continue
        if cid in needed:
            exact[cid, era] = row
        if ORDER[era] > cutoff:
            continue
        if cid not in catalog or ORDER[era] > ORDER[catalog[cid][1]]:
            catalog[cid] = row

    def eligible(cid, row):
        # A detached link has no independent place in the comparison.
        if cid in chains:
            if chains[cid]["role"] == "link":
                return False
        elif geometry.chain_id(cid) and not geometry.is_chain_head(cid):
            return False
        kind = geometry.entity_type(cid)
        return (kind not in UNPLACEABLE_TYPES and kind != "main_building"
                and not cid.startswith("H_") and not is_great_building(cid, kind)
                and geometry.size(cid) == (row[2], row[3]))

    rows = {}
    for b in city["buildings"]:
        entity = str(b["entity_id"])
        era = ages.get(entity)
        if not isinstance(era, str) or era not in ORDER:
            era = None
        # The game keeps these at the player's era, but exports can mark them
        # with an older one or with the newest era of the game.
        if current and upgrades.upgrades_automatically(b["cityentity_id"], current):
            era = current
        row = exact.get((b["cityentity_id"], era))
        if b["is_townhall"] or is_great_building(b["cityentity_id"], b.get("type", "")):
            rows[entity] = {"reason": "protected", "era": era}
        elif era is None:
            rows[entity] = {"reason": "missingEra", "era": None}
        elif not row or row[2:4] != [b["width"], b["length"]]:
            rows[entity] = {"reason": "missingStats", "era": era}
        else:
            rows[entity] = {"era": era, "stats": row[2:]}
    attach_chains(city, rows, chains)
    return {"version": data["version"], "era": current, "metrics": METRICS,
            "presets": PRESETS, "buildings": rows,
            "reference": [r if reference_ids else r[2:] for cid, r in catalog.items() if eligible(cid, r)]}
