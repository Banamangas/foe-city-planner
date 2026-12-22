"""Stage both verified release datasets before PyInstaller reads its inputs."""
import json
import os
from pathlib import Path
import tempfile

from foeopt import catalog_store, efficiency
from foeopt.catalog import Catalog
from foeopt.catalog_build import auto_upgrade_count
from scripts.statistics_quality import report_chains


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
        if not eras.issuperset(efficiency.ERAS):
            raise ValueError(f"Incomplete chain era coverage for {cid}")
    report_chains(chains)


def bundle(destination):
    with tempfile.TemporaryDirectory() as folder:
        old = os.environ.get("FOEOPT_CACHE_DIR")
        os.environ["FOEOPT_CACHE_DIR"] = folder
        try:
            if catalog_store.check_for_update() == "failed":
                raise ValueError("Cannot verify the published building catalog")
            path = catalog_store.active_catalog_path()
            manifest = path.with_name("catalog-manifest.json")
            meta = json.loads(manifest.read_bytes())
            catalog = json.loads(path.read_bytes())
            if (len(catalog) != meta["count"] or not meta.get("auto_upgrade")
                    or auto_upgrade_count(catalog) != meta["auto_upgrade"]):
                raise ValueError("Incomplete building catalog or missing automatic upgrades")
            stats_meta = efficiency.fetch_manifest()
            if stats_meta.get("chain_version") != 1:
                raise ValueError("Run Building list on main before packaging chain statistics")
            stats, data = efficiency.download_verified(stats_meta)
            verify_chains(catalog, data)
            # Release builds must have usable offline data even on the first launch.
            for src in (path, manifest):
                catalog_store._write_atomic(destination / src.name, src.read_bytes())
            catalog_store._write_atomic(destination / efficiency.ASSET, stats)
            print(f"Bundled {len(catalog)} definitions from {meta['built_at']} "
                  f"and {len(stats)} bytes of verified statistics")
        finally:
            if old is None:
                os.environ.pop("FOEOPT_CACHE_DIR", None)
            else:
                os.environ["FOEOPT_CACHE_DIR"] = old


if __name__ == "__main__":
    bundle(efficiency.BUNDLED)
