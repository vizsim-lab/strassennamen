"""Raw data: download only when the file has changed (If-Modified-Since).

Connection errors and server errors (5xx) are retried with growing waits for about eight minutes:
the connection from GitHub's runners to download.geofabrik.de fails now and then ("Network is
unreachable", 2026-12-19 and -20, once for more than two minutes). IPv4 addresses are tried first –
the runners have no IPv6 – and a failed attempt logs which address families DNS returned.

`ensure_extract` adds a stored copy (workflow "Build data": release asset osm-<region>.osm.pbf):
the extract is downloaded again only when its data are at least `max_age_days` old, and when
Geofabrik cannot be reached the stored copy is used, with a warning.
"""

from __future__ import annotations

import contextlib
import email.utils
import os
import shutil
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

USER_AGENT = "strassennamen-pipeline/0.1 (https://github.com/vizsim-lab/strassennamen)"
ATTEMPTS = 6
WAIT_S = 15  # before the 2nd attempt; doubles each time (15 + 30 + 60 + 120 + 240 s)


def fetch(url: str, target: Path, *, attempts: int = ATTEMPTS, wait_s: float = WAIT_S,
          ) -> tuple[bool, str]:
    """-> (downloaded?, message). Geofabrik redirects "-latest" to the dated file."""
    for attempt in range(attempts):
        try:
            with _ipv4_first():
                return _fetch_once(url, target)
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            client_error = isinstance(e, urllib.error.HTTPError) and e.code < 500
            if client_error or attempt == attempts - 1:
                raise
            wait = wait_s * 2**attempt
            print(f"download of {url} failed ({e}; {_families(url)}) – next attempt in "
                  f"{wait:.0f} s", file=sys.stderr, flush=True)
            time.sleep(wait)
    raise RuntimeError("unreachable")


@contextlib.contextmanager
def _ipv4_first():
    """socket.getaddrinfo with IPv4 addresses first, while the block runs."""
    original = socket.getaddrinfo

    def ordered(*args, **kwargs):
        return sorted(original(*args, **kwargs), key=lambda info: info[0] != socket.AF_INET)

    socket.getaddrinfo = ordered
    try:
        yield
    finally:
        socket.getaddrinfo = original


def _families(url: str) -> str:
    """Which addresses DNS gives for the host, for the log."""
    host = urllib.parse.urlsplit(url).hostname or ""
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as e:
        return f"DNS: {e}"
    v4 = len({i[4][0] for i in infos if i[0] == socket.AF_INET})
    v6 = len({i[4][0] for i in infos if i[0] == socket.AF_INET6})
    return f"DNS: {v4} IPv4, {v6} IPv6 addresses"


def _fetch_once(url: str, target: Path) -> tuple[bool, str]:
    target.parent.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": USER_AGENT}
    if target.exists():
        headers["If-Modified-Since"] = email.utils.formatdate(target.stat().st_mtime, usegmt=True)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=300) as r:
            part = target.with_suffix(target.suffix + ".part")
            with part.open("wb") as f:
                shutil.copyfileobj(r, f, length=1 << 20)
            part.replace(target)
            if modified := r.headers.get("Last-Modified"):
                t = email.utils.parsedate_to_datetime(modified).timestamp()
                os.utime(target, (t, t))
            return True, f"{r.geturl()} -> {target} ({target.stat().st_size / 1e6:.1f} MB)"
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return False, f"{url}: unchanged"
        raise


@dataclass
class Extract:
    path: Path
    fresh: bool  # downloaded in this run
    as_of: datetime | None  # time of the data
    message: str


def _as_of(path: Path, timestamp: Callable[[Path], str | None]) -> datetime | None:
    """Time of the data from the file header, else the file's modification time."""
    if not path.exists():
        return None
    stamp = timestamp(path)
    if stamp:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return datetime.fromtimestamp(path.stat().st_mtime, UTC)


def ensure_extract(url: str, target: Path, *, timestamp: Callable[[Path], str | None],
                   stored: Path | None = None, max_age_days: int = 0,
                   now: datetime | None = None) -> Extract:
    """The extract at `target`: the stored copy if it is newer than what is there, downloaded
    again only when its data are `max_age_days` old or more (0: always ask Geofabrik, which
    answers "not modified" when nothing changed); when the download fails, the copy at hand."""
    now = now or datetime.now(UTC)
    if stored and stored.exists():
        stored_as_of, target_as_of = _as_of(stored, timestamp), _as_of(target, timestamp)
        if target_as_of is None or (stored_as_of and stored_as_of > target_as_of):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(stored, target)
            if stored_as_of:  # If-Modified-Since then asks for anything newer than the data
                os.utime(target, (stored_as_of.timestamp(), stored_as_of.timestamp()))
    as_of = _as_of(target, timestamp)
    if as_of and max_age_days and (now - as_of).days < max_age_days:
        return Extract(target, False, as_of, f"OSM: stored extract as of {as_of:%Y-%m-%d} "
                       f"({(now - as_of).days} days old), downloaded again from "
                       f"{max_age_days} days")
    try:
        downloaded, message = fetch(url, target)
    except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
        if as_of is None:
            raise
        return Extract(target, False, as_of, f"WARNING OSM: download failed ({e}) – using the "
                       f"stored extract as of {as_of:%Y-%m-%d} ({(now - as_of).days} days old)")
    return Extract(target, downloaded, _as_of(target, timestamp), message)
