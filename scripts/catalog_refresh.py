"""Plan the private API budget and finish all downloads before any release upload."""
import gzip
import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError

from scripts import update_catalog, update_efficiency
from scripts.catalog_api import Client, QuotaError, report
from scripts.statistics_quality import read_previous

DOWNLOADS = (
    ("/data/download/building_entity_lookup.json", "lookup.json", "--lookup"),
    ("/building-names", "names.json", "--names"),
    ("/data/forgehx", "forgehx.json", "--forgehx"),
)


def refresh(*, geometry, stats, force, previous, source=""):
    client = Client()
    pages = 0
    if stats:
        meta = client.catalogue("manifest")
        pages = update_efficiency.pages_needed(meta, previous, force)
    needed = pages + (len(DOWNLOADS) if geometry else 0)
    if stats:
        client.require(needed)
        report(f"Planned {pages} statistics pages and {needed - pages} game data downloads.")
    catalog = Path("prev/catalog.json.gz")
    if geometry:
        args = ["--previous", "foeopt/data/catalog.json", "--out", "dist"]
        if catalog.exists():
            args.extend(["--previous", str(catalog)])
        if source:
            args.extend(["--source-version", source])
        for i, (path, filename, flag) in enumerate(DOWNLOADS):
            client.require(needed - i)
            try:
                client.get(path, Path(filename))
            except (URLError, TimeoutError) as exc:
                if flag == "--lookup" or (isinstance(exc, HTTPError) and exc.code in (401, 403)):
                    raise
                report(f"Optional {filename} unavailable. Using the previous catalogue as fallback.")
                continue
            args.extend([flag, filename])
        if update_catalog.main(args):
            raise SystemExit("Building list validation failed")
        catalog = Path("dist/catalog.json.gz")

    if pages:
        with gzip.open(catalog, "rt", encoding="utf-8") as stream:
            definitions = json.load(stream)
        update_efficiency.build(Path("dist"), previous, force, catalog=definitions,
                                meta=meta, client=client)


if __name__ == "__main__":
    path = Path("prev/efficiency-manifest.json")
    try:
        refresh(geometry=os.environ["SKIP"] != "true",
                stats=os.environ["GITHUB_REF"] == "refs/heads/main",
                force=os.environ.get("FORCE") == "true",
                previous=read_previous(path) if path.exists() else None,
                source=os.environ.get("SRC", ""))
    except QuotaError as exc:
        sys.exit(str(exc))
