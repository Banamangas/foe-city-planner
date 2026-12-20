"""Settings' "For bug reports" info (/api/about) and the version a build reports."""
import importlib.util
import os
from pathlib import Path

import pytest

from webapp import about as about_mod
from webapp.app import create_app

_BUILD = Path(__file__).resolve().parent.parent / "desktop" / "build.py"
LOCAL = {"Host": "127.0.0.1"}


def test_about_lists_version_system_and_log(tmp_path, monkeypatch):
    home = str(tmp_path / "home")
    monkeypatch.setenv("HOME", home)
    monkeypatch.setenv("USERPROFILE", home)
    (tmp_path / "app.log").write_text(
        "".join(f"line {i}\n" for i in range(100)) + f"ERROR could not write {home}/city.json\n",
        encoding="utf-8")
    client = create_app(data_dir=str(tmp_path)).test_client()
    d = client.get("/api/about", headers=LOCAL).get_json()
    assert d["app"]["version"]                      # "dev" from the source tree
    assert d["app"]["desktop"] is True
    assert d["system"]["os"] and d["system"]["cpus"]
    assert d["search"]["threads"] >= 1
    assert d["building_list"]["source"] in ("bundled", "downloaded")
    assert d["settings"] == {"pictures": True}
    assert len(d["log"]) == about_mod.LOG_LINES
    assert d["log"][-1] == "ERROR could not write ~/city.json"   # no user name


def test_about_without_log_or_data_folder(tmp_path):
    client = create_app(str(tmp_path / "c.db")).test_client()
    d = client.get("/api/about").get_json()
    assert d["app"]["desktop"] is False
    assert d["log"] == [] and d["data_folder"] is None


def test_log_tail_reads_only_the_end_of_a_big_log(tmp_path, monkeypatch):
    monkeypatch.setattr(about_mod, "_LOG_TAIL_BYTES", 1000)
    log = tmp_path / "app.log"
    log.write_text("".join(f"line {i:05d}\n" for i in range(5000)), encoding="utf-8")
    tail = about_mod.log_tail(str(log), lines=3)
    assert tail == ["line 04997", "line 04998", "line 04999"]
    assert about_mod.log_tail(str(tmp_path / "missing.log")) == []


@pytest.fixture
def build():
    spec = importlib.util.spec_from_file_location("desktop_build_v", _BUILD)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_build_version_comes_from_the_tag(build):
    assert build.build_version({"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v1.0.3.1"}) == "1.0.3.1"
    assert build.build_version({"GITHUB_REF_TYPE": "branch", "GITHUB_REF_NAME": "main"}) == "dev"
    assert build.build_version({}) == "dev"


def test_build_info_file_round_trips(build, tmp_path, monkeypatch):
    target = tmp_path / "_build.py"
    monkeypatch.setattr(build, "BUILD_INFO", str(target))
    info = build.write_build_info({"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v2.0.0",
                                   "GITHUB_SHA": "0123456789abcdef"})
    spec = importlib.util.spec_from_file_location("built_info", target)
    built = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(built)
    ns = vars(built)
    assert (ns["VERSION"], ns["COMMIT"]) == ("2.0.0", "0123456")
    assert ns["BUILT_AT"] == info["BUILT_AT"]


def test_source_tree_reports_dev():
    import desktop
    if not os.path.exists(Path(desktop.__file__).with_name("_build.py")):
        assert desktop.__version__ == "dev"


def test_settings_carry_the_version(tmp_path):
    import desktop
    client = create_app(str(tmp_path / "c.db")).test_client()
    assert client.get("/api/settings").get_json()["version"] == desktop.__version__
