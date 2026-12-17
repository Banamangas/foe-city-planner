import json

import pytest

from webapp.app import create_app
from webapp.pictures import CDN_BASE, Pictures
from webapp.settings import Settings

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 20


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    monkeypatch.setenv("FOEOPT_CACHE_DIR", str(tmp_path / "cache"))
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps({
        "W_A": {"id": "W_A", "image": "/city/buildings/W_SS_A-h1.png"},
        "BAD": {"id": "BAD", "image": "https://evil.example/x.png"},
        "R_N": {"id": "R_N"},
    }))
    monkeypatch.setattr("webapp.pictures.active_catalog_path", lambda: path)
    return path


def test_downloads_once_then_serves_from_disk(tmp_path, catalog):
    calls = []
    pics = Pictures(tmp_path / "pics", fetch=lambda url: calls.append(url) or PNG)
    assert pics.get("W_A") == PNG
    assert pics.get("W_A") == PNG
    assert calls == [CDN_BASE + "/city/buildings/W_SS_A-h1.png"]
    assert pics.usage()["count"] == 1
    pics.clear()
    assert pics.usage()["count"] == 0


def test_only_catalog_paths_are_fetched(tmp_path, catalog):
    calls = []
    pics = Pictures(tmp_path / "pics", fetch=lambda url: calls.append(url) or PNG)
    assert pics.get("BAD") is None and pics.get("R_N") is None and pics.get("../x") is None
    assert calls == []


def test_failures_are_not_retried_and_pause_when_offline(tmp_path, catalog):
    calls = []

    def boom(url):
        calls.append(url)
        raise OSError("offline")
    pics = Pictures(tmp_path / "pics", fetch=boom)
    assert pics.get("W_A") is None and pics.get("W_A") is None
    assert len(calls) == 1
    pics._misses = 2
    pics._failed.clear()
    assert pics.get("W_A") is None           # third miss in a row: pause
    pics._failed.clear()
    assert pics.get("W_A") is None and len(calls) == 2


def test_not_a_png_is_refused(tmp_path, catalog):
    pics = Pictures(tmp_path / "pics", fetch=lambda url: b"<html>")
    assert pics.get("W_A") is None and pics.usage()["count"] == 0


def test_settings_defaults_and_validation(tmp_path):
    s = Settings(tmp_path / "settings.json")
    assert s.read() == {"pictures": True}
    assert s.update({"pictures": False}) == {"pictures": False}
    assert Settings(tmp_path / "settings.json").read() == {"pictures": False}
    for bad in ({"pictures": "no"}, {"other": 1}, ["x"]):
        with pytest.raises(ValueError):
            s.update(bad)


def test_picture_route_honours_the_setting(tmp_path, catalog):
    app = create_app(str(tmp_path / "c.db"))
    app.extensions["foeopt_pictures"]._fetch = lambda url: PNG
    c = app.test_client()
    assert c.get("/api/settings").get_json()["pictures"] is True
    r = c.get("/api/picture/W_A")
    assert r.status_code == 200 and r.data == PNG and r.mimetype == "image/png"
    assert c.get("/api/picture/R_N").status_code == 404
    assert c.put("/api/settings", json={"pictures": False}).get_json()["pictures"] is False
    assert c.get("/api/picture/W_A").status_code == 404
    assert c.put("/api/settings", json={"pictures": 1}).status_code == 400
    assert c.delete("/api/pictures").get_json()["pictures_cached"]["count"] == 0
