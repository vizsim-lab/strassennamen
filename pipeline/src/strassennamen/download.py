"""Raw data: download only when the file has changed (If-Modified-Since).

Connection errors and server errors (5xx) are retried with growing waits: a runner's network can
fail for a moment (2026-12-19: "Network is unreachable" three seconds into a run).
"""

from __future__ import annotations

import email.utils
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

USER_AGENT = "strassennamen-pipeline/0.1 (https://github.com/vizsim-lab/strassennamen)"
ATTEMPTS = 4
WAIT_S = 15  # before the 2nd attempt; doubles each time


def fetch(url: str, target: Path, *, attempts: int = ATTEMPTS, wait_s: float = WAIT_S,
          ) -> tuple[bool, str]:
    """-> (downloaded?, message). Geofabrik redirects "-latest" to the dated file."""
    for attempt in range(attempts):
        try:
            return _fetch_once(url, target)
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            client_error = isinstance(e, urllib.error.HTTPError) and e.code < 500
            if client_error or attempt == attempts - 1:
                raise
            wait = wait_s * 2**attempt
            print(f"download of {url} failed ({e}) – next attempt in {wait:.0f} s",
                  file=sys.stderr, flush=True)
            time.sleep(wait)
    raise RuntimeError("unreachable")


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
