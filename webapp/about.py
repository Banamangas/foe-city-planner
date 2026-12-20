"""What a player can copy into a bug report: app version, system, building
list, settings and the end of app.log.

Nothing here leaves the computer by itself: the page shows it and the player
copies it. The home folder is written as ~ so the player's user name stays
out of the text."""
from __future__ import annotations

import os
import platform
import sys
from collections import deque
from importlib import metadata

from foeopt import catalog_store, machine

LOG_LINES = 40
_LOG_TAIL_BYTES = 256 * 1024


def _home_as_tilde(text: str) -> str:
    home = os.path.expanduser("~")
    if not home or home in ("/", "~"):
        return text
    # The home folder as written by the system, and with the other slash (Windows).
    for form in {home, home.replace("\\", "/"), home.replace("/", "\\")}:
        text = text.replace(form, "~")
    return text


def _package_version(name: str, module: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:   # not installed, or no metadata in the build
        pass
    if module not in sys.modules:
        return None      # never import a library (pywebview starts a GUI toolkit) just to ask
    return getattr(sys.modules[module], "__version__", None)


def _os_name() -> str:
    system = platform.system()
    if system == "Darwin":
        mac = platform.mac_ver()[0]
        return f"macOS {mac}" if mac else "macOS"
    if system == "Windows":
        release, version = platform.release(), platform.version()
        # Windows 11 still says release "10"; its build numbers start at 22000.
        try:
            if release == "10" and int(version.split(".")[2]) >= 22000:
                release = "11"
        except (IndexError, ValueError):
            pass
        return f"Windows {release} ({version})"
    if system == "Linux":
        try:
            pretty = platform.freedesktop_os_release().get("PRETTY_NAME")
        except OSError:
            pretty = None
        return f"{pretty or 'Linux'} (kernel {platform.release()})"
    return f"{system} {platform.release()}".strip() or "unknown"


def _app_version() -> tuple[str, str, str]:
    from desktop import BUILT_AT, COMMIT, VERSION
    return VERSION, COMMIT, BUILT_AT


def log_tail(path: str, lines: int = LOG_LINES) -> list[str]:
    """The last `lines` lines of app.log (home folder as ~), [] when there is none."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - _LOG_TAIL_BYTES))
            raw = f.read()
    except OSError:
        return []
    text = raw.decode("utf-8", errors="replace")
    if size > _LOG_TAIL_BYTES:
        text = text.split("\n", 1)[-1]       # drop the partial first line
    tail = deque((ln for ln in text.splitlines() if ln.strip()), maxlen=lines)
    return [_home_as_tilde(ln) for ln in tail]


def about(data_dir: str | None, settings: dict) -> dict:
    version, commit, built_at = _app_version()
    mem = machine.total_memory_gb()
    search = machine.machine_info()
    catalog_path, catalog_built = catalog_store._active()
    downloaded = catalog_path.parent != catalog_store._DATA
    return {
        "app": {
            "version": version,
            "commit": commit,
            "built_at": built_at,
            "packaged": bool(getattr(sys, "frozen", False)),
            "desktop": data_dir is not None,
        },
        "system": {
            "os": _os_name(),
            "arch": platform.machine() or "unknown",
            "cpus": os.cpu_count(),
            "memory_gb": round(mem, 1) if mem is not None else None,
            "python": platform.python_version(),
        },
        "search": {
            "workers": search["workers"],
            "threads": search["threads"],
            "low_spec_warning": search["warn"],
        },
        "libraries": {
            "ortools": _package_version("ortools", "ortools"),
            "pywebview": _package_version("pywebview", "webview"),
        },
        "building_list": {
            "built_at": catalog_built,
            "source": "downloaded" if downloaded else "bundled",
            "updates_off": os.environ.get("FOEOPT_NO_UPDATE") == "1",
        },
        "settings": settings,
        "data_folder": _home_as_tilde(data_dir) if data_dir else None,
        "log": log_tail(os.path.join(data_dir, "app.log")) if data_dir else [],
    }
