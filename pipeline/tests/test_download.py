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


def test_ipv4_addresses_come_first(monkeypatch):
    import socket

    v6 = (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2a01:4f8::1", 443, 0, 0))
    v4 = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.1", 443))
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [v6, v4])
    with download._ipv4_first():
        assert [i[0] for i in socket.getaddrinfo("example.org", 443)] == [socket.AF_INET,
                                                                          socket.AF_INET6]
    assert socket.getaddrinfo("example.org", 443) == [v6, v4]  # restored
    assert download._families("https://example.org/x") == "DNS: 1 IPv4, 1 IPv6 addresses"


# ensure_extract: test files hold their data timestamp as text
def stamp(path):
    return path.read_text().strip() or None


NOW = download.datetime(2026, 12, 20, 12, tzinfo=download.UTC)


def test_a_young_stored_extract_is_used_without_a_download(monkeypatch, tmp_path):
    stored, target = tmp_path / "stored.pbf", tmp_path / "raw" / "berlin.pbf"
    stored.write_text("2026-12-10T21:00:00Z")
    monkeypatch.setattr(download, "fetch", lambda *a: pytest.fail("no download"))
    e = download.ensure_extract("https://example.org/b.pbf", target, timestamp=stamp,
                                stored=stored, max_age_days=28, now=NOW)
    assert not e.fresh and target.read_text() == stored.read_text()
    assert "stored extract as of 2026-12-10 (9 days old)" in e.message
    # If-Modified-Since will ask for anything newer than the data
    assert abs(target.stat().st_mtime - e.as_of.timestamp()) < 1


def test_an_old_extract_is_downloaded_again(monkeypatch, tmp_path):
    stored, target = tmp_path / "stored.pbf", tmp_path / "berlin.pbf"
    stored.write_text("2026-11-15T21:00:00Z")

    def fetch(url, target):
        target.write_text("2026-12-19T21:00:00Z")
        return True, "downloaded"

    monkeypatch.setattr(download, "fetch", fetch)
    e = download.ensure_extract("https://example.org/b.pbf", target, timestamp=stamp,
                                stored=stored, max_age_days=28, now=NOW)
    assert e.fresh and e.as_of == download.datetime(2026, 12, 19, 21, tzinfo=download.UTC)


def test_the_stored_extract_stands_in_when_geofabrik_is_unreachable(monkeypatch, tmp_path):
    stored, target = tmp_path / "stored.pbf", tmp_path / "berlin.pbf"
    stored.write_text("2026-11-01T21:00:00Z")

    def down(url, target):
        raise urllib.error.URLError(OSError(101, "Network is unreachable"))

    monkeypatch.setattr(download, "fetch", down)
    e = download.ensure_extract("https://example.org/b.pbf", target, timestamp=stamp,
                                stored=stored, max_age_days=28, now=NOW)
    assert not e.fresh and e.message.startswith("WARNING OSM: download failed")
    with pytest.raises(urllib.error.URLError):  # nothing stored: the run fails
        download.ensure_extract("https://example.org/b.pbf", tmp_path / "none.pbf",
                                timestamp=stamp, max_age_days=28, now=NOW)


def test_a_newer_local_extract_is_kept(monkeypatch, tmp_path):
    stored, target = tmp_path / "stored.pbf", tmp_path / "berlin.pbf"
    stored.write_text("2026-12-01T21:00:00Z")
    target.write_text("2026-12-15T21:00:00Z")
    monkeypatch.setattr(download, "fetch", lambda *a: pytest.fail("no download"))
    e = download.ensure_extract("https://example.org/b.pbf", target, timestamp=stamp,
                                stored=stored, max_age_days=28, now=NOW)
    assert target.read_text().startswith("2026-12-15") and not e.fresh
