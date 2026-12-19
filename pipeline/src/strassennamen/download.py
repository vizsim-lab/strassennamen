"""Raw data: download only when the file has changed (If-Modified-Since)."""

from __future__ import annotations

import email.utils
import os
import shutil
import urllib.error
import urllib.request
from pathlib import Path

USER_AGENT = "strassennamen-pipeline/0.1 (https://github.com/vizsim-lab/strassennamen)"


def fetch(url: str, target: Path) -> tuple[bool, str]:
    """-> (downloaded?, message). Geofabrik redirects "-latest" to the dated file."""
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
