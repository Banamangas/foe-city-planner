import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("FOEOPT_NO_UPDATE", "1")  # tests never reach the network

REPO_ROOT = Path(__file__).resolve().parent.parent


def require_data(name: str) -> Path:
    """Return the repo-root path to a data file, skipping the test if it is
    absent. The large personal game dumps (darkzig.json, the FR cities, the
    foe-helper file) are gitignored and not shipped in the repo, so tests that
    need them skip cleanly on a fresh clone."""
    p = REPO_ROOT / name
    if not p.exists():
        pytest.skip(f"{name} not present (large data file, gitignored)")
    return p


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def fr16_geometry():
    """Region and Town Hall for generator tests that need no player metadata."""
    from foeopt.loader import load_layout
    from scripts.unknown_probes.rebuild_city import load

    path = REPO_ROOT / "CityMap-Born-FR16-2026-07-07.json"
    return load_layout(str(path)) if path.exists() else load("fr16")[0]


def _load(name: str):
    return json.loads(require_data(name).read_text())


@pytest.fixture(scope="session")
def city_data():
    return _load("city-user-data.json")


@pytest.fixture(scope="session")
def helper_data():
    return _load("city-user-data-foe-helper.json")


@pytest.fixture(scope="session")
def grid_data():
    return _load("metadata-grid.json")
