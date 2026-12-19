"""Building pictures: downloaded from the game's public CDN the first time one
is shown, then kept on disk, so later views work offline.

Only the picture's own path is requested (the building list says which one);
nothing about the city or the player is sent, and the only header is a generic
User-Agent. The player can turn pictures off (webapp.settings); then nothing is
downloaded at all. Paths come from the building list, never from the request,
so this cannot be pointed at another host or file.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import logging
import os
import re
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from foeopt.catalog_store import active_catalog_path, cache_dir, https_context

CDN_BASE = "https://foezz.innogamescdn.com/assets"
_PATH_RE = re.compile(r"^/city/buildings/[A-Za-z0-9_\-]+\.png$")
_MAX_BYTES = 2 * 1024 * 1024
_PNG = b"\x89PNG\r\n\x1a\n"
_UA = "foe-city-planner"
log = logging.getLogger(__name__)


def pictures_dir() -> Path:
    return cache_dir() / "pictures"


class Pictures:
    def __init__(self, root: Path | None = None, fetch=None) -> None:
        self.root = root or pictures_dir()
        self._fetch = fetch or self._http_get
        self._lock = threading.Lock()
        self._failed: set[str] = set()     # paths that failed this session
        # Offline: after 3 failed downloads in a row, try again only 5 minutes later,
        # so a computer without internet doesn't wait on every picture.
        self._misses = 0
        self._pause_until = 0.0
        self._paths: dict[str, str] = {}
        self._catalog_src: tuple | None = None

    @staticmethod
    def _http_get(url: str) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": _UA})
        with urllib.request.urlopen(req, timeout=10, context=https_context()) as resp:
            data = resp.read(_MAX_BYTES + 1)
        if len(data) > _MAX_BYTES:
            raise ValueError("picture too large")
        return data

    def _image_paths(self) -> dict[str, str]:
        """{game id: picture path} from the active building list, reread when it changes."""
        path = active_catalog_path()
        try:
            st = path.stat()
        except OSError:
            return {}
        src = (str(path), st.st_mtime_ns, st.st_size)
        if src != self._catalog_src:
            try:
                defs = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                defs = {}
            self._paths = {cid: d["image"] for cid, d in defs.items()
                           if isinstance(d, dict) and isinstance(d.get("image"), str)
                           and _PATH_RE.match(d["image"])}
            self._catalog_src = src
        return self._paths

    def has(self, cid: str) -> bool:
        with self._lock:
            return cid in self._image_paths()

    def _file(self, image_path: str) -> Path:
        return self.root / (hashlib.sha256(image_path.encode()).hexdigest()[:32] + ".png")

    def get(self, cid: str) -> bytes | None:
        """The picture's bytes (from disk, else downloaded and kept), or None."""
        with self._lock:
            image_path = self._image_paths().get(cid)
        if image_path is None:
            return None
        f = self._file(image_path)
        try:
            return f.read_bytes()
        except OSError:
            pass
        if image_path in self._failed or time.monotonic() < self._pause_until:
            return None
        try:
            data = self._fetch(CDN_BASE + image_path)
            if not data.startswith(_PNG):
                raise ValueError("not a PNG")
        except (OSError, ValueError, http.client.HTTPException) as exc:
            if not self._failed:  # the first failure says why; the rest would repeat it
                log.warning("building picture download failed: %s", exc)
            self._failed.add(image_path)
            self._misses += 1
            if self._misses >= 3:
                self._pause_until = time.monotonic() + 300
                self._misses = 0
            return None
        self._misses = 0
        self.root.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.root, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            os.replace(tmp, f)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return data

    def usage(self) -> dict:
        files = list(self.root.glob("*.png")) if self.root.is_dir() else []
        return {"count": len(files), "bytes": sum(p.stat().st_size for p in files)}

    def clear(self) -> None:
        if self.root.is_dir():
            for p in self.root.iterdir():
                if p.suffix in (".png", ".tmp"):
                    try:
                        p.unlink()
                    except OSError:
                        pass
        self._failed.clear()
        self._pause_until = 0.0
