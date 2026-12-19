"""Namesakes from Wikidata: properties fetched in batches via SPARQL and cached in the repo.

The cache `pipeline/cache/wikidata.jsonl` (one line per item, sorted by number) is committed:
Wikidata is CC0, changes are readable in pull requests, and a run only queries new or stale items.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from pathlib import Path

from strassennamen.config import load_yaml

ENDPOINT = "https://query.wikidata.org/sparql"
USER_AGENT = "strassennamen-pipeline/0.1 (https://github.com/vizsim-lab/strassennamen)"
BATCH = 150
_QID = re.compile(r"Q[1-9]\d*$")
_YEAR = re.compile(r"^([+-]?\d+)-")


def _number(qid: str) -> int:
    return int(qid[1:])


def load_cache(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    lines = path.read_text(encoding="utf-8").splitlines()
    items = (json.loads(line) for line in lines if line.strip())
    return {item["qid"]: item for item in items}


def save_cache(path: Path, cache: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(cache[q], ensure_ascii=False, sort_keys=True)
             for q in sorted(cache, key=_number)]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def sparql_query(qids: Iterable[str]) -> str:
    kinds = load_yaml("categories")["kinds"]
    tops = " ".join(f"wd:{q}" for ids in kinds.values() for q in ids)
    values = " ".join(f"wd:{q}" for q in qids)
    return f"""SELECT ?item ?itemLabel ?itemDescription
  (SAMPLE(?g) AS ?gender) (SAMPLE(?b) AS ?born) (SAMPLE(?d) AS ?died)
  (GROUP_CONCAT(DISTINCT ?top; separator=" ") AS ?tops)
  (GROUP_CONCAT(DISTINCT ?occupation; separator=" ") AS ?occupations)
  (GROUP_CONCAT(DISTINCT ?party; separator=" ") AS ?parties)
  (GROUP_CONCAT(DISTINCT ?namedAfter; separator=" ") AS ?named_after)
  (SAMPLE(?article) AS ?wiki)
WHERE {{
  VALUES ?item {{ {values} }}
  OPTIONAL {{ ?item wdt:P21 ?g }}
  OPTIONAL {{ ?item wdt:P569 ?b }}
  OPTIONAL {{ ?item wdt:P570 ?d }}
  OPTIONAL {{ ?item wdt:P31/wdt:P279* ?top . VALUES ?top {{ {tops} }} }}
  OPTIONAL {{ ?item wdt:P106 ?occupation }}
  OPTIONAL {{ ?item wdt:P102 ?party }}
  OPTIONAL {{ ?item wdt:P138 ?namedAfter }}
  OPTIONAL {{ ?article schema:about ?item ; schema:isPartOf <https://de.wikipedia.org/> }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "de,en". }}
}}
GROUP BY ?item ?itemLabel ?itemDescription"""


def _value(row: dict, key: str) -> str | None:
    return row.get(key, {}).get("value") or None


def _ids(text: str | None) -> list[str]:
    if not text:
        return []
    return sorted({m.group(0) for t in text.split() if (m := _QID.search(t))}, key=_number)


def _year(text: str | None) -> int | None:
    m = _YEAR.match(text or "")
    return int(m.group(1)) if m else None


def parse_response(response: dict, today: str) -> dict[str, dict]:
    cfg = load_yaml("categories")
    out: dict[str, dict] = {}
    for row in response["results"]["bindings"]:
        qid = _ids(_value(row, "item"))[0]
        tops = set(_ids(_value(row, "tops")))
        kind = next((k for k, ids in cfg["kinds"].items() if tops & set(ids)), None)
        gender = _ids(_value(row, "gender"))
        label = _value(row, "itemLabel")
        out[qid] = {
            "qid": qid,
            "label": None if label == qid else label,
            "description": _value(row, "itemDescription"),
            "kind": kind,
            "gender": cfg["gender"].get(gender[0], "x") if gender else None,
            "born": _year(_value(row, "born")),
            "died": _year(_value(row, "died")),
            "occupations": _ids(_value(row, "occupations")),
            "parties": _ids(_value(row, "parties")),
            "named_after": _ids(_value(row, "named_after")),
            "wiki": _value(row, "wiki"),
            "fetched": today,
        }
    return out


def fetch_sparql(query: str, attempts: int = 4) -> dict:
    body = urllib.parse.urlencode({"query": query}).encode()
    request = urllib.request.Request(ENDPOINT, data=body, headers={
        "Accept": "application/sparql-results+json",
        "User-Agent": USER_AGENT,
    })
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return json.load(response)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == attempts - 1:
                raise
            wait = int(e.headers.get("Retry-After") or 0) or 5 * 2**attempt
        except (urllib.error.URLError, TimeoutError):
            if attempt == attempts - 1:
                raise
            wait = 5 * 2**attempt
        time.sleep(wait)
    raise RuntimeError("unreachable")


def update(
    qids: Iterable[str],
    cache_path: Path,
    *,
    offline: bool = False,
    max_age_days: int = 180,
    today: date | None = None,
    fetch: Callable[[str], dict] = fetch_sparql,
) -> tuple[dict[str, dict], list[str]]:
    """Fetch missing and stale items. -> (cache, report lines)."""
    today = today or date.today()
    oldest = (today - timedelta(days=max_age_days)).isoformat()
    cache = load_cache(cache_path)
    wanted = sorted(set(qids), key=_number)
    todo = [q for q in wanted if q not in cache or cache[q].get("fetched", "") < oldest]
    report = [f"Wikidata: {len(wanted)} items, {len(wanted) - len(todo)} cached, "
              f"{len(todo)} to fetch"]
    if offline or not todo:
        if offline and todo:
            report.append("Wikidata: offline – query skipped")
        return cache, report
    for i in range(0, len(todo), BATCH):
        batch = todo[i : i + BATCH]
        fresh = parse_response(fetch(sparql_query(batch)), today.isoformat())
        for q in batch:
            cache[q] = fresh.get(q, {"qid": q, "missing": True, "fetched": today.isoformat()})
        save_cache(cache_path, cache)
        if fetch is fetch_sparql:
            time.sleep(1)
    missing = sum(1 for q in todo if cache[q].get("missing"))
    report.append(f"Wikidata: {len(todo)} fetched, {missing} without result")
    return cache, report
