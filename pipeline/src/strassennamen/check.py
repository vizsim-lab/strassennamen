"""Guard against data loss (like "VERLUST" in the Zählkarte): a new build with clearly fewer streets
or names than the published one is not uploaded – usually the extract is broken or a boundary is
missing, Berlin has not shrunk.

The number of streets is only compared when both builds count streets the same way
(`streets_version` in stats.json, STREETS_VERSION in site.py); after a deliberate change of that
rule the names and areas are still compared."""

from __future__ import annotations

THRESHOLD = 0.02


def compare(new: dict, old: dict | None, threshold: float = THRESHOLD) -> tuple[bool, list[str]]:
    if not old:
        return True, ["Compare: no published state – first build"]
    ok = True
    messages = []
    rule_old, rule_new = old.get("streets_version", 1), new.get("streets_version", 1)
    for key in ("streets", "names"):
        a, n = old["counts"].get(key) or 0, new["counts"].get(key) or 0
        if key == "streets" and rule_old != rule_new:
            messages.append(f"Compare streets: {a} -> {n}, not checked – what counts as a street "
                            f"changed (version {rule_old} -> {rule_new})")
        elif a and n < a * (1 - threshold):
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
