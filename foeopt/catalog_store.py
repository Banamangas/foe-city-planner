"""Keeps the building list up to date: a plain GET of two public release files.

No city or user data is sent; the only request header is a generic User-Agent.
Any failure leaves the current list untouched.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import logging
import os
import ssl
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

from foeopt.catalog_build import POPULATION_VERSION, population_matches, sanity

RELEASE_BASE = "https://github.com/Banamangas/foe-city-planner/releases/download/catalog/"
_DATA = Path(__file__).with_name("data")
_MAX_BYTES = 20 * 1024 * 1024
_MAX_UNZIPPED = 50 * 1024 * 1024
_APP = "foe-city-planner"
log = logging.getLogger(__name__)

# Where Linux distributions keep their certificate bundle. Python builds made
# elsewhere (uv's, PyInstaller's) look in a fixed place that some systems,
# NixOS for one, don't have; then every HTTPS request fails.
_CA_BUNDLES = (
    "/etc/ssl/certs/ca-certificates.crt",   # Debian, Ubuntu, Arch, NixOS
    "/etc/pki/tls/certs/ca-bundle.crt",     # Fedora, RHEL
    "/etc/ssl/ca-bundle.pem",               # openSUSE
    "/etc/ssl/cert.pem",                    # Alpine, macOS, BSD
)
_ssl_ctx: ssl.SSLContext | None = None


def _default_paths_exist() -> bool:
    """True when Python's own certificate settings can be relied on.

    Only a bundle file counts, or a folder the user chose with SSL_CERT_DIR:
    OpenSSL needs hashed links in a folder, and NixOS's /etc/ssl/certs exists
    without them, so a folder that merely exists proves nothing.
    """
    if os.environ.get("SSL_CERT_DIR"):
        return True
    cafile = ssl.get_default_verify_paths().cafile
    return bool(cafile and os.path.isfile(cafile))


def https_context() -> ssl.SSLContext:
    """A verifying TLS context that finds the system certificates.

    Uses Python's defaults when they point somewhere real (SSL_CERT_FILE and
    SSL_CERT_DIR included); otherwise certifi if installed, then the usual
    distribution bundles. Verification is never turned off.
    """
    global _ssl_ctx
    if _ssl_ctx is not None:
        return _ssl_ctx
    ctx = ssl.create_default_context()
    if not _default_paths_exist() and not ctx.cert_store_stats().get("x509_ca"):
        candidates: list[str] = []
        try:
            import certifi
            candidates.append(certifi.where())
        except ImportError:
            pass
        candidates += _CA_BUNDLES
        for path in candidates:
            if os.path.isfile(path):
                try:
                    ctx.load_verify_locations(cafile=path)
                    break
                except (OSError, ssl.SSLError):
                    continue
        else:
            log.warning("no certificate bundle found; HTTPS downloads will fail "
                        "(set SSL_CERT_FILE to your system's bundle)")
    _ssl_ctx = ctx
    return ctx


def cache_dir() -> Path:
    override = os.environ.get("FOEOPT_CACHE_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / _APP
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / _APP
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / _APP


def _read_manifest(path: Path) -> dict | None:
    try:
        m = json.loads(path.read_text(encoding="utf-8"))
        ok = (isinstance(m, dict) and m.get("schema") == 1
              and m.get("built_at") and m.get("sha256"))
        return m if ok else None
    except (OSError, ValueError):
        return None


def _cached_valid() -> tuple[Path, dict] | None:
    """The cached catalog and its manifest, if present and intact."""
    d = cache_dir()
    manifest = _read_manifest(d / "catalog-manifest.json")
    path = d / "catalog.json"
    if manifest is None:
        return None
    try:
        if hashlib.sha256(path.read_bytes()).hexdigest() != manifest["sha256"]:
            return None
    except OSError:
        return None
    return path, manifest


def _bundled_built_at() -> str:
    m = _read_manifest(_DATA / "catalog-manifest.json")
    return m["built_at"] if m else ""


def _active() -> tuple[Path, str]:
    cached = _cached_valid()
    if cached and cached[1]["built_at"] > _bundled_built_at():
        return cached[0], cached[1]["built_at"]
    return _DATA / "catalog.json", _bundled_built_at()


def active_catalog_path() -> Path:
    return _active()[0]


def _drop_population(catalog: dict) -> None:
    for entry in catalog.values():
        entry.pop("population_v1", None)


def read_catalog(path: Path) -> dict:
    """Ignore incompatible effects in memory only. Keep the published bytes intact."""
    catalog = json.loads(path.read_bytes())
    meta = _read_manifest(path.with_name("catalog-manifest.json")) or {}
    version = meta.get("population_version")
    if type(version) is not int or version != POPULATION_VERSION:
        _drop_population(catalog)
    return catalog


def _get(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": _APP})
    with urllib.request.urlopen(req, timeout=timeout, context=https_context()) as resp:
        data = resp.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        raise ValueError("response too large")
    return data


def _write_atomic(path: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def check_for_update(base_url: str = RELEASE_BASE, timeout: float = 10.0) -> str:
    """Returns "updated", "current" or "failed". Never raises."""
    try:
        active_path, active_built = _active()
        remote = json.loads(_get(base_url + "catalog-manifest.json", timeout))
        if (not isinstance(remote, dict) or remote.get("schema") != 1
                or not remote.get("built_at") or not remote.get("sha256")):
            return "failed"
        if remote["built_at"] <= active_built:
            return "current"
        with gzip.GzipFile(fileobj=io.BytesIO(_get(base_url + "catalog.json.gz", timeout))) as gz:
            raw = gz.read(_MAX_UNZIPPED + 1)
        if len(raw) > _MAX_UNZIPPED:
            return "failed"
        if hashlib.sha256(raw).hexdigest() != remote["sha256"]:
            return "failed"
        new = json.loads(raw)
        if not isinstance(new, dict) or not population_matches(new, remote):
            return "failed"
        previous = read_catalog(active_path)
        if remote.get("population_version", 0) > POPULATION_VERSION:
            # Compare geometry only across incompatible formats. The raw
            # download is still checked and stored with its original checksum.
            _drop_population(new)
            _drop_population(previous)
        if sanity(new, previous):
            return "failed"
        d = cache_dir()
        d.mkdir(parents=True, exist_ok=True)
        # catalog first: the manifest is what makes the cache count as valid
        _write_atomic(d / "catalog.json", raw)
        _write_atomic(d / "catalog-manifest.json", json.dumps(remote).encode("utf-8"))
        from foeopt.loader import _bundled_catalog
        _bundled_catalog.cache_clear()
        return "updated"
    except Exception as exc:  # noqa: BLE001 - never raises, but says why
        log.warning("building list update failed: %s", exc)
        return "failed"


def start_background_check() -> threading.Thread | None:
    if os.environ.get("FOEOPT_NO_UPDATE") == "1":
        return None

    def update():
        from foeopt.efficiency import background_refresh
        check_for_update()
        background_refresh()

    t = threading.Thread(target=update, name="catalog-update", daemon=True)
    t.start()
    return t
