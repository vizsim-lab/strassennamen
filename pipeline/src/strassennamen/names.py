"""Street names: search form, generic ("Straße") and specific ("Berliner") part.

`search_form` must match `src/data/search.ts`; both are checked against the same cases in
`tests/cases/search_form.json`.
"""

from __future__ import annotations

import re
import unicodedata
from functools import cache

from strassennamen.config import load_yaml

_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def search_form(name: str) -> str:
    """Lower case, umlauts spelled out, letters and digits only, "str" expanded to "strasse"."""
    s = name.lower().translate(_UMLAUTS)
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    words = _NON_ALNUM.sub(" ", s).split()
    return " ".join(w[:-3] + "strasse" if w.endswith("str") else w for w in words)


@cache
def _rules() -> tuple[list[tuple[str, str]], tuple[str, ...]]:
    cfg = load_yaml("generics")
    pairs: list[tuple[str, str]] = []
    for entry in cfg["generics"]:
        if isinstance(entry, dict):
            pairs.extend((str(v).lower(), str(g).lower()) for v, g in entry.items())
        else:
            pairs.append((str(entry).lower(), str(entry).lower()))
    pairs.sort(key=lambda p: len(p[0]), reverse=True)
    return pairs, tuple(cfg["prepositions"])


def _starts_with_preposition(name: str, prepositions: tuple[str, ...]) -> bool:
    return any(name.startswith(p if p.endswith("-") else p + " ") for p in prepositions)


def split_name(name: str) -> tuple[str, str]:
    """-> (generic, specific): "Berliner Straße" -> ("straße", "Berliner")."""
    pairs, prepositions = _rules()
    lower = name.lower()
    for ending, generic in pairs:
        if lower == ending:
            return generic, ""
        if lower.endswith(ending):
            return generic, name[: len(name) - len(ending)].rstrip(" -")
    return ("präposition" if _starts_with_preposition(name, prepositions) else "sonstige"), name
