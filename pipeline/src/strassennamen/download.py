"""Raw data: download only when the file has changed (If-Modified-Since).

Connection errors and server errors (5xx) are retried with growing waits for about eight minutes:
the connection from GitHub's runners to download.geofabrik.de fails now and then ("Network is
unreachable", 2026-12-19 and -20, once for more than two minutes). IPv4 addresses are tried first –
the runners have no IPv6 – and a failed attempt logs which address families DNS returned.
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
