"""Guard against data loss (like "VERLUST" in the Zählkarte): a new build with clearly fewer streets
or names than the published one is not uploaded – usually the extract is broken or a boundary is
missing, Berlin has not shrunk."""

from __future__ import annotations

THRESHOLD = 0.02


def compare(new: dict, old: dict | None, threshold: float = THRESHOLD) -> tuple[bool, list[str]]:
    if not old:
        return True, ["Compare: no published state – first build"]
    ok = True
    messages = []
    for key in ("streets", "names"):
        a, n = old["counts"].get(key) or 0, new["counts"].get(key) or 0
        if a and n < a * (1 - threshold):
            ok = False
            messages.append(f"LOSS {key}: {a} -> {n} ({100 * (n - a) / a:+.1f} %)")
        else:
            messages.append(f"Compare {key}: {a} -> {n}")
    for field, areas in old.get("levels", {}).items():
        now = {a["name"] for a in new.get("levels", {}).get(field, [])}
        missing = [a["name"] for a in areas if a["name"] and a["name"] not in now]
        if missing:
            ok = False
            messages.append(f"LOSS {field}: missing {', '.join(missing)}")
    return ok, messages
