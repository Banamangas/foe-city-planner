"""The player's app settings, one small JSON file next to the building list cache."""
from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path

from foeopt.catalog_store import cache_dir

DEFAULTS = {"pictures": True}


class Settings:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or cache_dir() / "settings.json"
        self._lock = threading.Lock()

    def read(self) -> dict:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        out = dict(DEFAULTS)
        if isinstance(raw, dict):
            for k, default in DEFAULTS.items():
                if isinstance(raw.get(k), type(default)):
                    out[k] = raw[k]
        return out

    def update(self, patch: dict) -> dict:
        """Apply the known keys of `patch` (right type only); raise ValueError otherwise."""
        if not isinstance(patch, dict):
            raise ValueError("expected a JSON object")  # noqa: TRY004 -- a 400, like the rest
        unknown = set(patch) - set(DEFAULTS)
        if unknown:
            raise ValueError(f"unknown setting(s): {', '.join(sorted(unknown))}")
        for k, v in patch.items():
            if not isinstance(v, type(DEFAULTS[k])):
                raise ValueError(f"{k} must be {type(DEFAULTS[k]).__name__}")  # noqa: TRY004
        with self._lock:
            cur = self.read()
            cur.update(patch)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(cur, fh)
            os.replace(tmp, self.path)
            return cur
