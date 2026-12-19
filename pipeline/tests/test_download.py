import urllib.error

import pytest

from strassennamen import download


def test_retries_network_errors(monkeypatch, tmp_path):
    calls = []

    def flaky(url, target):
        calls.append(url)
        if len(calls) < 3:
            raise urllib.error.URLError(OSError(101, "Network is unreachable"))
        return True, "ok"

    monkeypatch.setattr(download, "_fetch_once", flaky)
    assert download.fetch("https://example.org/x.pbf", tmp_path / "x.pbf", wait_s=0) == (True, "ok")
    assert len(calls) == 3


def test_does_not_retry_client_errors(monkeypatch, tmp_path):
    calls = []

    def missing(url, target):
        calls.append(url)
        raise urllib.error.HTTPError(url, 404, "Not Found", None, None)

    monkeypatch.setattr(download, "_fetch_once", missing)
    with pytest.raises(urllib.error.HTTPError):
        download.fetch("https://example.org/x.pbf", tmp_path / "x.pbf", wait_s=0)
    assert len(calls) == 1


def test_gives_up_after_the_last_attempt(monkeypatch, tmp_path):
    def down(url, target):
        raise urllib.error.URLError(OSError(101, "Network is unreachable"))

    monkeypatch.setattr(download, "_fetch_once", down)
    with pytest.raises(urllib.error.URLError):
        download.fetch("https://example.org/x.pbf", tmp_path / "x.pbf", attempts=2, wait_s=0)
