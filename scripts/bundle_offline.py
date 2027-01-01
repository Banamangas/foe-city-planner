"""Stage both verified release datasets before PyInstaller reads its inputs."""
import json
import os
from pathlib import Path
import tempfile

from foeopt import catalog_store, efficiency
from foeopt.catalog_build import (auto_upgrade_count, combat_count, cycle_count, population_matches,
                                 reward_count, roll_count, room_count)
from scripts.statistics_quality import verify_chains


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
            if not population_matches(catalog, meta, for_release=True):
                raise ValueError("Run Building list on main before packaging population data")
            count = meta.get("cycles_v1")
            if type(count) is not int or not count or count != cycle_count(catalog):
                raise ValueError("Run Building list on main before packaging production cycles")
            rooms = meta.get("ally_rooms_v1")
            if type(rooms) is not int or rooms <= 0 or rooms != room_count(catalog):
                raise ValueError("Run Building list on main before packaging Ally rooms")
            combat = meta.get("combat_v1")
            if type(combat) is not int or combat <= 0 or combat != combat_count(catalog):
                raise ValueError("Run Building list on main before packaging combat bonuses")
            rewards = meta.get("rewards_v1")
            if type(rewards) is not int or rewards <= 0 or rewards != reward_count(catalog):
                raise ValueError("Run Building list on main before packaging production rewards")
            rolls = meta.get("rolls_v1")
            if type(rolls) is not int or rolls <= 0 or rolls != roll_count(catalog):
                raise ValueError("Run Building list on main before packaging random rewards")
            stats_meta = efficiency.fetch_manifest()
            if stats_meta.get("chain_version") != 1:
                raise ValueError("Run Building list on main before packaging chain statistics")
            if stats_meta.get("choice_version") != 1:
                raise ValueError("Run Building list on main after the API reports 24h productions")
            if not stats_meta.get("boosts"):
                raise ValueError("Run Building list on main before packaging production boosts")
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
