"""The desktop app. Its version comes from the release tag: desktop/build.py
writes desktop/_build.py (version, commit, build date) before PyInstaller
runs, so a build made from tag v1.2.3 reports 1.2.3. Anything else (a run from
the source tree, a manual build) reports "dev"."""
try:
    from desktop._build import BUILT_AT, COMMIT, VERSION
except ImportError:
    VERSION, COMMIT, BUILT_AT = "dev", "", ""

__version__ = VERSION
