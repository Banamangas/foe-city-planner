"""Offline publication scenarios. No credentials or external calls."""
import io
import json
from urllib.error import HTTPError

import pytest

from scripts import catalog_api as api, catalog_refresh as refresh
from scripts.update_efficiency import pages_needed


META = {"data_updated_at": "v2", "record_counts": {"building_eras": 32154},
        "chain_bonus_version": 1}
PRIOR = {"schema": 1, "version": "v2", "total": 32154, "chain_version": 1, "boosts": 300}


class Reply(io.BytesIO):
    def __init__(self, value, left):
        super().__init__(json.dumps(value).encode())
        self.headers = {} if left is None else {"X-RateLimit-Remaining": str(left)}


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FOE_API_KEY", "never-print-me")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", "summary")
    calls, responses = [], []

    def open_request(request, timeout):
        calls.append(request.full_url)
        result = responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(api, "urlopen", open_request)
    return calls, responses


def test_preflight_prevents_partial_publish(fake, tmp_path, capsys):
    calls, responses = fake
    responses.append(Reply(META, 25))
    with pytest.raises(api.QuotaError, match="36.*25"):
        refresh.refresh(geometry=True, stats=True, force=True, previous=PRIOR)
    assert len(calls) == 1 and calls[0].endswith("/manifest")
    assert not (tmp_path / "dist").exists()
    assert not (tmp_path / "lookup.json").exists()
    assert "never-print-me" not in (tmp_path / "summary").read_text() + capsys.readouterr().err


def test_no_change_uses_no_pages_even_at_zero(fake):
    calls, responses = fake
    responses.append(Reply(META, 0))
    refresh.refresh(geometry=False, stats=True, force=False, previous=PRIOR)
    assert len(calls) == 1
    assert pages_needed(META, PRIOR, True) == 33
    assert pages_needed(META, {**PRIOR, "boosts": 0}, False) == 33
    assert pages_needed(META, {**PRIOR, "chain_version": 0}, False) == 33


def limited(delay):
    return HTTPError("https://example.invalid", 429, "Too Many Requests",
                     {"Retry-After": delay} if delay else {}, io.BytesIO())


@pytest.mark.parametrize("delay", ["86400", None, "invalid"])
def test_unusable_or_long_wait_stops_without_retry(fake, monkeypatch, delay, tmp_path):
    calls, responses = fake
    responses.append(limited(delay))
    monkeypatch.setattr(api.time, "sleep", lambda _: pytest.fail("unexpected wait"))
    with pytest.raises(api.QuotaError, match="429"):
        api.Client().get("/status")
    assert len(calls) == 1
    if delay == "86400":
        assert "86400" in (tmp_path / "summary").read_text()


def test_retry_once_and_recheck_remaining(fake, monkeypatch):
    calls, responses = fake
    waits = []
    monkeypatch.setattr(api.time, "sleep", waits.append)
    responses.extend([limited("3"), Reply(META, 33), Reply({}, 29)])
    client = api.Client()
    client.get("/status")
    client.require(33)
    client.get("/building-names")
    with pytest.raises(api.QuotaError, match="32.*29"):
        client.require(32)
    assert waits == [3] and len(calls) == 3


def test_second_429_is_terminal(fake, monkeypatch):
    calls, responses = fake
    responses.extend([limited("1"), limited("2")])
    monkeypatch.setattr(api.time, "sleep", lambda _: None)
    with pytest.raises(api.QuotaError, match="429"):
        api.Client().get("/status")
    assert len(calls) == 2


def test_exact_budget_and_shared_key_depletion(fake, tmp_path):
    import gzip
    from tests.test_efficiency import item

    calls, responses = fake
    catalog = tmp_path / "prev" / "catalog.json.gz"
    catalog.parent.mkdir()
    catalog.write_bytes(gzip.compress(b"{}"))
    # A second client consumes one slot during the first page.
    responses.extend([Reply(META, 33), Reply({
        "buildings": [item(f"W_Test{i}", "IronAge") for i in range(1000)],
        "data_updated_at": "v2", "offset": 0, "total": 32154, "count": 1000,
    }, 31)])
    with pytest.raises(api.QuotaError, match="32.*31"):
        refresh.refresh(geometry=False, stats=True, force=True, previous=PRIOR)
    assert len(calls) == 2 and "offset=0" in calls[1]
    assert not (tmp_path / "dist").exists()


def test_legacy_and_unlimited_are_compatible(fake, tmp_path):
    calls, responses = fake
    unlimited = Reply(META, None)
    unlimited.headers["X-RateLimit-Limit"] = "0"
    responses.extend([unlimited, Reply(META, None)])
    client = api.Client()
    client.get("/status")
    client.require(38)
    assert not (tmp_path / "summary").exists()
    client.get("/status")
    client.require(38)
    assert "unavailable" in (tmp_path / "summary").read_text()


def test_optional_picture_throttle_must_stop_publication(fake):
    calls, responses = fake
    responses.extend([Reply(META, 36), Reply([], 35), Reply({}, 34), limited("500")])
    with pytest.raises(api.QuotaError, match="429"):
        refresh.refresh(geometry=True, stats=True, force=True, previous=PRIOR)
    assert len(calls) == 4 and calls[-1].endswith("/forgehx")


def test_exact_quota_reuses_manifest_and_writes_complete_snapshot(fake, tmp_path):
    import gzip
    from tests.test_offline import chain_source
    from foeopt.efficiency import ASSET, MANIFEST

    calls, responses = fake
    src = chain_source()
    meta = src("manifest")
    n = meta["record_counts"]["building_eras"]
    page = src("buildings?offset=0")
    page.update(count=n, buildings=[src(f"buildings?offset={i}")["buildings"][0] for i in range(n)])
    responses.extend([Reply(meta, 1), Reply(page, 0)])
    catalog = tmp_path / "prev" / "catalog.json.gz"
    catalog.parent.mkdir()
    cat = {cid: {"components": {"AllAge": {"chain": {"chainId": "test"}}}}
           for cid in ("W_Main", "W_Patch")}
    catalog.write_bytes(gzip.compress(json.dumps(cat).encode()))
    refresh.refresh(geometry=False, stats=True, force=False, previous=None)
    assert len(calls) == 2 and calls[0].endswith("/manifest")
    assert (tmp_path / "dist" / ASSET).exists()
    assert json.loads((tmp_path / "dist" / MANIFEST).read_text())["count"] == n


def test_geometry_download_once_and_optional_fallback(fake, monkeypatch, tmp_path):
    calls, responses = fake
    responses.extend([Reply([], 2), HTTPError("https://example.invalid", 404, "absent", {}, io.BytesIO()),
                      Reply({"pictures": []}, 0)])
    args = []
    monkeypatch.setattr(refresh.update_catalog, "main", lambda argv: args.extend(argv))
    refresh.refresh(geometry=True, stats=False, force=True, previous=None)
    assert len(calls) == len(set(calls)) == 3
    assert "--names" not in args and "--forgehx" in args
    assert json.loads((tmp_path / "lookup.json").read_bytes()) == []


def test_http_date_and_invalid_header(fake):
    _, responses = fake
    assert api.retry_seconds("Wed, 21 Oct 2015 07:28:00 GMT") == 0
    responses.append(Reply(META, "broken"))
    with pytest.raises(api.QuotaError, match="Invalid"):
        api.Client().get("/status")
