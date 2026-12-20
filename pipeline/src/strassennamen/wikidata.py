"""Namesakes from Wikidata: item properties fetched in batches via SPARQL and cached.

The cache `pipeline/cache/wikidata.jsonl` (one line per item, sorted by number) is kept between
runs as release asset `wikidata.jsonl.gz` (workflow "Build data"). Before a run, the caches of all
releases (regions, previews) are merged, per item the most recently fetched entry
(`merge_caches`), so a region or a branch never fetches what another run already has. A run only
queries new items and items older than `max_age_days`.

Query shape matters on the public endpoint (60 s per query): every query starts from
`VALUES ?item` and only uses patterns that are evaluated from that bound variable. The first
version looked up the class hierarchy inside the item query (`OPTIONAL { ?item wdt:P31/wdt:P279*
?top . VALUES ?top {...} }`) and timed out, most likely because the group was evaluated on its own,
over all instances of the top classes. The kind of an item is therefore found in two steps: its
direct classes (P31) come with the other statements, the superclasses (P279*) of those classes up
to the configured top classes in a separate, small query.

A batch that still fails with a server error (500: query timeout, or a dropped connection) is
split in halves, down to single items; an item that fails on its own is skipped and fetched again
in the next run. Merged items (redirects, `owl:sameAs`) are followed to their target.

The public endpoint allows a client about 60 s of query time per minute and answers 429 with a
two-minute wait when a client keeps it busy. After each query the client therefore pauses for half
the query's duration. The first run for Berlin fetches about 10,000 items (half an hour or more);
later runs only new items and items older than `max_age_days`, spread over two months by item
number so that they do not all expire in the same run. With a `deadline`, fetching stops in time,
the cache keeps what was fetched, and `Incomplete` tells the caller to run again.
"""

from __future__ import annotations

import gzip
import http.client
import json
import re
import sys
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
BATCH = 100  # items per query
CLASS_BATCH = 50  # classes per query (walking up the class hierarchy is the costly part)
SPREAD_DAYS = 60  # items expire between max_age_days - SPREAD_DAYS and max_age_days
MAX_FAILED = 20  # items that may fail on their own before the run stops
LANGUAGES = "de,mul,en"  # label fallback; "mul": labels that are the same in all languages
# statements fetched for every item -> field in the cache
PROPERTIES = {
    "P21": "gender", "P31": "classes", "P106": "occupations", "P102": "parties",
    "P138": "named_after", "P569": "born", "P570": "died",
}
_PROP = "http://www.wikidata.org/prop/direct/"
_SAME_AS = "http://www.w3.org/2002/07/owl#sameAs"
_QID = re.compile(r"Q[1-9]\d*$")
_YEAR = re.compile(r"^([+-]?\d+)-")

Fetch = Callable[[str], dict]
Log = Callable[[str], None]


class Incomplete(RuntimeError):
    """The deadline came before all items were fetched; the cache keeps the fetched ones."""


def _stderr(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _number(qid: str) -> int:
    return int(qid[1:])


def load_cache(path: Path) -> dict[str, dict]:
    """JSONL, or gzip-compressed JSONL when the name ends in .gz."""
    if not path.exists():
        return {}
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as f:
            lines = f.read().splitlines()
    else:
        lines = path.read_text(encoding="utf-8").splitlines()
    items = (json.loads(line) for line in lines if line.strip())
    return {item["qid"]: item for item in items}


def merge_caches(paths: Iterable[Path]) -> dict[str, dict]:
    """Union of several caches; per item the most recently fetched entry."""
    merged: dict[str, dict] = {}
    for path in paths:
        for qid, item in load_cache(path).items():
            old = merged.get(qid)
            if old is None or item.get("fetched", "") > old.get("fetched", ""):
                merged[qid] = item
    return merged


def save_cache(path: Path, cache: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(cache[q], ensure_ascii=False, sort_keys=True)
             for q in sorted(cache, key=_number)]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def resolve(cache: dict[str, dict], qid: str) -> str:
    """The target of a merged item, else the item itself."""
    return (cache.get(qid) or {}).get("redirect", qid)


# --- queries ---------------------------------------------------------------------------------

def _values(qids: Iterable[str]) -> str:
    return " ".join(f"wd:{q}" for q in qids)


def statements_query(qids: Iterable[str]) -> str:
    """One row per statement: no cross product of the properties."""
    props = " ".join(f"wdt:{p}" for p in PROPERTIES)
    return f"""SELECT ?item ?p ?v WHERE {{
  VALUES ?item {{ {_values(qids)} }}
  VALUES ?p {{ {props} owl:sameAs }}
  ?item ?p ?v .
}}"""


def labels_query(qids: Iterable[str]) -> str:
    return f"""SELECT ?item ?label ?description WHERE {{
  VALUES ?item {{ {_values(qids)} }}
  SERVICE wikibase:label {{
    bd:serviceParam wikibase:language "{LANGUAGES}" .
    ?item rdfs:label ?label ; schema:description ?description .
  }}
}}"""


def sitelinks_query(qids: Iterable[str]) -> str:
    """The German Wikipedia article: a plain join from the items, no OPTIONAL."""
    return f"""SELECT ?item ?article WHERE {{
  VALUES ?item {{ {_values(qids)} }}
  ?article schema:about ?item ; schema:isPartOf <https://de.wikipedia.org/> .
}}"""


def classes_query(classes: Iterable[str], tops: Iterable[str]) -> str:
    """Which of the top classes each class reaches via subclass of (P279*), itself included.
    The optimizer is switched off so the path is walked upwards from the given classes."""
    allowed = ", ".join(f"wd:{q}" for q in tops)
    return f"""SELECT DISTINCT ?class ?top WHERE {{
  hint:Query hint:optimizer "None" .
  VALUES ?class {{ {_values(classes)} }}
  ?class wdt:P279* ?top .
  FILTER(?top IN ({allowed}))
}}"""


# --- responses -------------------------------------------------------------------------------

def _rows(response: dict) -> list[dict]:
    return response["results"]["bindings"]


def _value(row: dict, key: str) -> str | None:
    return row.get(key, {}).get("value") or None


def _ids(values: Iterable[str | None]) -> list[str]:
    found = {m.group(0) for v in values if v for t in v.split() if (m := _QID.search(t))}
    return sorted(found, key=_number)


def _years(values: Iterable[str]) -> list[int]:
    return sorted(int(m.group(1)) for v in values if (m := _YEAR.match(v)))


def parse_statements(response: dict) -> dict[str, dict[str, list[str]]]:
    """-> {qid: {field: [raw values]}}; owl:sameAs as field "redirect"."""
    out: dict[str, dict[str, list[str]]] = {}
    for row in _rows(response):
        item, p, v = _ids([_value(row, "item")]), _value(row, "p") or "", _value(row, "v")
        field = "redirect" if p == _SAME_AS else PROPERTIES.get(p.removeprefix(_PROP))
        if item and field and v:
            out.setdefault(item[0], {}).setdefault(field, []).append(v)
    return out


def parse_labels(response: dict) -> dict[str, dict[str, str]]:
    """-> {qid: {"label", "description", "article"}} from the label or the sitelink query; the
    label service returns the id itself when an item has no label."""
    out: dict[str, dict[str, str]] = {}
    for row in _rows(response):
        item = _ids([_value(row, "item")])
        if not item:
            continue
        entry = out.setdefault(item[0], {})
        for key in ("label", "description", "article"):
            value = _value(row, key)
            if value and key not in entry and value != item[0]:
                entry[key] = value
    return out


def parse_classes(response: dict) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for row in _rows(response):
        cls, top = _ids([_value(row, "class")]), _ids([_value(row, "top")])
        if cls and top:
            out.setdefault(cls[0], set()).add(top[0])
    return out


def make_item(qid: str, statements: dict[str, list[str]], labels: dict[str, str],
              today: str, genders: dict[str, str]) -> dict:
    if redirect := _ids(statements.get("redirect", [])):
        return {"qid": qid, "redirect": redirect[0], "fetched": today}
    if not statements and not labels:
        return {"qid": qid, "missing": True, "fetched": today}
    gender = _ids(statements.get("gender", []))
    born, died = _years(statements.get("born", [])), _years(statements.get("died", []))
    return {
        "qid": qid,
        "label": labels.get("label"),
        "description": labels.get("description"),
        "classes": _ids(statements.get("classes", [])),
        "kind": None,  # set by update() from the classes
        "gender": genders.get(gender[0], "x") if gender else None,
        "born": born[0] if born else None,
        "died": died[0] if died else None,
        "occupations": _ids(statements.get("occupations", [])),
        "parties": _ids(statements.get("parties", [])),
        "named_after": _ids(statements.get("named_after", [])),
        "wiki": labels.get("article"),
        "fetched": today,
    }


def kind_of(classes: Iterable[str], tops: dict[str, set[str]], kinds: dict[str, list[str]]
            ) -> str | None:
    """The first kind in the config whose top classes the item's classes reach."""
    reached = {t for c in classes for t in tops.get(c, ())}
    return next((kind for kind, ids in kinds.items() if reached & set(ids)), None)


# --- fetching --------------------------------------------------------------------------------

RETRY_HTTP = (429, 500, 502, 503, 504)
# the connection dropped or broke off: http.client raises these outside urllib's URLError
DROPPED = (ConnectionError, http.client.HTTPException, json.JSONDecodeError)


def fetch_sparql(query: str, attempts: int = 4) -> dict:
    """POST the query. Retries rate limits, gateway errors, dropped connections and network errors
    with backoff; a server error (500, usually the 60 s timeout) only once – the caller splits the
    batch. Waits and slow queries are logged."""
    body = urllib.parse.urlencode({"query": query}).encode()
    request = urllib.request.Request(ENDPOINT, data=body, headers={
        "Accept": "application/sparql-results+json",
        "User-Agent": USER_AGENT,
    })
    ids = query.count(" wd:Q")
    for attempt in range(attempts):
        started = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                result = json.load(response)
            if (took := time.monotonic() - started) > 20:
                _stderr(f"Wikidata: slow query ({took:.0f} s, {ids} ids)")
            time.sleep(max(1.0, took / 2))  # stay below the endpoint's time budget
            return result
        except urllib.error.HTTPError as e:
            last = attempt == attempts - 1 or (e.code == 500 and attempt >= 1)
            if e.code not in RETRY_HTTP or last:
                if e.code == 500:
                    _stderr(f"Wikidata 500 ({ids} ids): {_error_text(e)}")
                raise
            wait = _retry_after(e) or 5 * 2**attempt
            _stderr(f"Wikidata: HTTP {e.code} – next attempt in {wait} s")
        except (urllib.error.URLError, TimeoutError, *DROPPED) as e:
            if attempt == attempts - 1:
                raise
            wait = 5 * 2**attempt
            _stderr(f"Wikidata: {type(e).__name__} – next attempt in {wait} s")
        time.sleep(wait)
    raise RuntimeError("unreachable")


def _retry_after(e: urllib.error.HTTPError) -> int:
    try:
        return int(e.headers.get("Retry-After") or 0) if e.headers else 0
    except ValueError:
        return 0


def _error_text(e: urllib.error.HTTPError) -> str:
    try:
        text = e.read().decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 – only for the log line
        return "(no body)"
    lines = [line for line in text.splitlines() if "Exception" in line]
    return (lines[0] if lines else text)[:300]


def _split_on_timeout(qids: list[str], run: Callable[[list[str]], dict], failed: list[str],
                      log: Log) -> dict:
    """run(qids); on a server error or a dropped connection halve the batch, down to single
    items."""
    try:
        return run(qids)
    except (urllib.error.HTTPError, *DROPPED) as e:
        if isinstance(e, urllib.error.HTTPError) and e.code != 500:
            raise
        if len(qids) == 1:
            failed.append(qids[0])
            log(f"Wikidata: {qids[0]} fails on its own – skipped")
            if len(failed) > MAX_FAILED:
                raise RuntimeError(f"Wikidata: more than {MAX_FAILED} items fail") from e
            return {}
        log(f"Wikidata: {type(e).__name__} for {len(qids)} items – splitting the batch")
        half = len(qids) // 2
        return {**_split_on_timeout(qids[:half], run, failed, log),
                **_split_on_timeout(qids[half:], run, failed, log)}


def update(
    qids: Iterable[str],
    cache_path: Path,
    *,
    offline: bool = False,
    max_age_days: int = 180,
    today: date | None = None,
    fetch: Fetch = fetch_sparql,
    log: Log = _stderr,
    deadline: float | None = None,
) -> tuple[dict[str, dict], list[str]]:
    """Fetch missing and stale items, and the targets of merged items. -> (cache, report).
    `deadline`: time.monotonic() value after which no new batch starts (raises Incomplete)."""
    today = today or date.today()
    cache = load_cache(cache_path)

    def stale(qid: str) -> bool:
        if qid not in cache:
            return True
        max_age = max_age_days
        if max_age_days > SPREAD_DAYS:
            max_age -= _number(qid) % SPREAD_DAYS
        return cache[qid].get("fetched", "") < (today - timedelta(days=max_age)).isoformat()

    wanted = sorted(set(qids), key=_number)
    todo = [q for q in wanted if stale(q)]
    report = [f"Wikidata: {len(wanted)} items, {len(wanted) - len(todo)} cached, "
              f"{len(todo)} to fetch"]
    if offline or not todo:
        if offline and todo:
            report.append("Wikidata: offline – query skipped")
        return cache, report

    cfg = load_yaml("categories")
    tops = sorted({q for ids in cfg["kinds"].values() for q in ids}, key=_number)
    class_tops: dict[str, set[str]] = {}
    failed: list[str] = []
    fetched: list[str] = []

    def items(batch: list[str]) -> dict:
        statements = parse_statements(fetch(statements_query(batch)))
        labels = parse_labels(fetch(labels_query(batch)))
        for qid, entry in parse_labels(fetch(sitelinks_query(batch))).items():
            labels.setdefault(qid, {}).update(entry)
        return {q: make_item(q, statements.get(q, {}), labels.get(q, {}), today.isoformat(),
                             cfg["gender"]) for q in batch}

    def classes(batch: list[str]) -> dict:
        found = parse_classes(fetch(classes_query(batch, tops)))
        return {c: found.get(c, set()) for c in batch}

    for _round in range(3):  # later rounds: targets of merged items
        for i in range(0, len(todo), BATCH):
            if deadline is not None and time.monotonic() > deadline:
                left = sum(1 for q in wanted if stale(q))
                raise Incomplete(f"Wikidata: time is up, {left} of {len(wanted)} items not fetched "
                                 "yet – run again, the cache keeps the fetched ones")
            fresh = _split_on_timeout(todo[i : i + BATCH], items, failed, log)
            new_classes = sorted({c for it in fresh.values() for c in it.get("classes", [])}
                                 - set(class_tops), key=_number)
            for j in range(0, len(new_classes), CLASS_BATCH):
                class_tops.update(_split_on_timeout(new_classes[j : j + CLASS_BATCH], classes,
                                                    failed, log))
            for qid, item in fresh.items():
                if "classes" in item:
                    item["kind"] = kind_of(item["classes"], class_tops, cfg["kinds"])
                cache[qid] = item
                fetched.append(qid)
            save_cache(cache_path, cache)
            log(f"Wikidata: {min(i + BATCH, len(todo))}/{len(todo)} fetched")
        targets = {cache[q]["redirect"] for q in todo if "redirect" in cache.get(q, {})}
        todo = sorted((t for t in targets if stale(t)), key=_number)
        if not todo:
            break

    missing = sum(1 for q in fetched if cache[q].get("missing"))
    merged = sum(1 for q in fetched if "redirect" in cache[q])
    report.append(f"Wikidata: {len(fetched)} fetched, {missing} without result, "
                  f"{merged} merged into another item")
    if failed:
        report.append(f"WARNING Wikidata: {len(failed)} items failed and were skipped "
                      f"({', '.join(failed[:10])}) – fetched again in the next run")
    return cache, report
