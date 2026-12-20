"""Build the desktop app for this system: the frontend, then PyInstaller.

Run with a Python that has the app's dependencies plus PyInstaller:
    python desktop/build.py [--skip-frontend]
Output: dist-desktop/FoE-City-Planner-Linux, dist-desktop/FoE-City-Planner-Windows.exe
or "dist-desktop/FoE City Planner.app"."""
from __future__ import annotations

import argparse
import datetime
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = os.path.join(ROOT, "desktop", "foe-city-planner.spec")
DIST = os.path.join(ROOT, "dist-desktop")
WORK = os.path.join(ROOT, "build", "pyinstaller")
BUILD_INFO = os.path.join(ROOT, "desktop", "_build.py")


def artifact_path(platform: str = sys.platform) -> str:
    if platform == "win32":
        name = "FoE-City-Planner-Windows.exe"
    elif platform == "darwin":
        name = "FoE City Planner.app"
    else:
        name = "FoE-City-Planner-Linux"
    return os.path.join(DIST, name)


def _size(path: str) -> int:
    if os.path.isfile(path):
        return os.path.getsize(path)
    return sum(os.path.getsize(os.path.join(d, f))
               for d, _, files in os.walk(path) for f in files
               if not os.path.islink(os.path.join(d, f)))


def build_frontend() -> None:
    npm = shutil.which("npm")
    if npm is None:
        raise SystemExit("npm not found: install Node.js to build the frontend")
    frontend = os.path.join(ROOT, "frontend")
    if not os.path.isdir(os.path.join(frontend, "node_modules")):
        # fresh checkout: node_modules is gitignored
        subprocess.run([npm, "ci"], cwd=frontend, check=True)
    subprocess.run([npm, "run", "build"], cwd=frontend, check=True)
    if not os.path.exists(os.path.join(ROOT, "webapp", "dist", "index.html")):
        raise SystemExit("the frontend build produced no webapp/dist/index.html")


def build_version(env=os.environ) -> str:
    """The release tag without its "v" (GitHub Actions on a tag push), else "dev"."""
    ref = env.get("GITHUB_REF_NAME", "")
    if env.get("GITHUB_REF_TYPE") == "tag" and ref.startswith("v") and len(ref) > 1:
        return ref[1:]
    return "dev"


def build_commit(env=os.environ) -> str:
    sha = env.get("GITHUB_SHA", "")
    if not sha:
        try:
            sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                                 capture_output=True, text=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            sha = ""
    return sha[:7]


def write_build_info(env=os.environ) -> dict:
    """desktop/_build.py, read by desktop/__init__.py (and the spec) in the build."""
    info = {"VERSION": build_version(env), "COMMIT": build_commit(env),
            "BUILT_AT": datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d")}
    with open(BUILD_INFO, "w", encoding="utf-8") as f:
        f.write("# Written by desktop/build.py for one build; not in git.\n")
        f.writelines(f"{k} = {v!r}\n" for k, v in info.items())
    return info


def build_app() -> str:
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--distpath", DIST, "--workpath", WORK, SPEC], cwd=ROOT, check=True)
    path = artifact_path()
    if not os.path.exists(path):
        raise SystemExit(f"PyInstaller finished but {path} is missing")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skip-frontend", action="store_true",
                        help="reuse the existing webapp/dist")
    args = parser.parse_args(argv)
    if not args.skip_frontend:
        build_frontend()
    info = write_build_info()
    try:
        path = build_app()
    finally:
        # A run from the source tree must not keep reporting this build's version.
        os.remove(BUILD_INFO)
    print(f"version {info['VERSION']} ({info['COMMIT'] or 'no commit'}, {info['BUILT_AT']})")
    print(f"built {path} ({_size(path) / 1_000_000:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
