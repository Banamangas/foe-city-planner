import gzip
import json

import pytest

from foeopt import catalog_build, catalog_store, efficiency
from scripts.bundle_offline import bundle
from scripts.statistics_quality import read_previous
from scripts.update_efficiency import build
from tests.test_efficiency import sample, pages


def source():
    rows = sample()
    for row in rows:
        row["analysis"]["metrics"]["goods"] = 20
    return rows


@pytest.mark.parametrize("failure", ["goods", "partial", "era"])
def test_quality_gate_preserves_previous_release(tmp_path, failure):
    build(tmp_path, fetch=pages(source(), []))
    meta = tmp_path / efficiency.MANIFEST
    blob = tmp_path / efficiency.ASSET
    before = blob.read_bytes()
    old = json.loads(meta.read_bytes())
    # First update after a pre-quality release, even if source version is unchanged.
    del old["quality"]
    meta.write_text(json.dumps(old))
    prior = read_previous(meta)
    assert prior["quality"]["metrics"]["goods"]["count"] == 3
    bad = source()
    if failure == "era":
        # Retain row count and avoid tripping the old global count guard.
        bad[1]["era"] = bad[1]["analysis"]["era"] = "FutureEra"
    else:
        for row in bad[:2] if failure == "partial" else bad:
            del row["analysis"]["metrics"]["goods"]
    with pytest.raises(ValueError, match="Unsafe statistics"):
        build(tmp_path, previous=prior, fetch=pages(bad, []))
    assert blob.read_bytes() == before and json.loads(meta.read_bytes()) == old


def test_bundle_offline_stages_both_or_neither(tmp_path, monkeypatch):
    src, dest = tmp_path / "source", tmp_path / "output"
    dest.mkdir()
    build(src, fetch=pages(source(), []))
    cat = {"W_Test": {"width": 1, "length": 1, "components": {"AllAge": {"flags": {"flags": 4}}}}}
    (src / "catalog.json.gz").write_bytes(gzip.compress(catalog_build.canonical_bytes(cat)))
    (src / "catalog-manifest.json").write_text(json.dumps(catalog_build.manifest(cat, "v2")))
    monkeypatch.setattr(catalog_store, "_DATA", dest)
    (dest / "catalog.json").write_text("{}")
    monkeypatch.setattr(catalog_store, "_get", lambda url, timeout: (src / url.split("/")[-1]).read_bytes())
    good = (src / efficiency.ASSET).read_bytes()
    (src / efficiency.ASSET).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        bundle(dest)
    assert (dest / "catalog.json").read_text() == "{}"
    (src / efficiency.ASSET).write_bytes(good)
    bundle(dest)
    assert json.loads((dest / "catalog.json").read_bytes()) == cat
    assert (dest / efficiency.ASSET).read_bytes() == good
