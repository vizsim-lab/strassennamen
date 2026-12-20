"""Namesakes from Wikidata: item properties fetched in batches via SPARQL and cached.

Endpoints, in this order: the new Wikidata Query Service v2 (`WDQS_NEXT`, run by Wikimedia on the
QLever engine; during the migration at query-next.wikidata.org, later at query.wikidata.org), then
the QLever team's public endpoint (`QLEVER`, qlever.dev). Both answer queries over all of Wikidata
in seconds, with large batches (2,000 items per query: about 50 queries for Berlin). An endpoint
that fails is skipped for the rest of the run. Only what neither can answer – items they do not
know yet, batches both fail on – goes to the old Blazegraph service (`WDQS`, until June 2027):
current, but slow and strict (60 s per query, about 60 s of query time per minute, then 429 with a
two-minute wait). When Wikimedia switches query.wikidata.org to v2, `WDQS_NEXT.url` moves there and
`WDQS` goes.

The cache `pipeline/cache/wikidata.jsonl` (one line per item, sorted by number) is kept between
runs as release asset `wikidata.jsonl.gz` (workflow "Build data"). Before a run, the caches of all
releases (regions, previews) are merged, per item the most recently fetched entry
(`merge_caches`). A run only queries new items and items older than `max_age_days`, spread over
two months by item number so that they do not all expire in the same run.

Query shape: every query starts from `VALUES ?item` and only uses patterns evaluated from that bound
variable. On WDQS, a class hierarchy inside the item query (`OPTIONAL { ?item wdt:P31/wdt:P279*
?top . VALUES ?top {...} }`) timed out, most likely because the group was evaluated on its own over
all instances of the top classes. The kind of an item is therefore found in two steps: its direct
classes (P31) with the other statements, then the superclasses (P279*) of those classes up to the
configured top classes. The QLever endpoints get the same queries without the Blazegraph extras
(label service, query hints, predefined prefixes) and one pattern per property instead of a
predicate variable.

On WDQS a batch that fails with a server error (500, or a dropped connection) is split in halves,
down to single items; an item that fails on its own is skipped and fetched again in the next run.
After each WDQS query the client pauses for half the query's duration. Merged items (redirects,
`owl:sameAs`) are followed to their target. With a `deadline`, fetching stops in time, the cache
keeps what was fetched, and `Incomplete` tells the caller to run again.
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
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from strassennamen.config import load_yaml

USER_AGENT = "strassennamen-pipeline/0.1 (https://github.com/vizsim-lab/strassennamen)"


@dataclass(frozen=True)
class Endpoint:
    name: str
    url: str
    engine: str  # "qlever" or "blazegraph": decides the shape of the queries
    batch: int  # items per query
    class_batch: int  # classes per query
    pause: float  # pause after a query: max(1 s, its duration × pause)
    timeout: int  # seconds per request
    attempts: int  # requests per query (retries on 429, 5xx, network errors)


WDQS_NEXT = Endpoint("WDQS v2", "https://query-next.wikidata.org/sparql", "qlever",
                     batch=2000, class_batch=2000, pause=0.0, timeout=300, attempts=2)
QLEVER = Endpoint("QLever", "https://qlever.dev/api/wikidata", "qlever",
                  batch=2000, class_batch=2000, pause=0.0, timeout=300, attempts=2)
WDQS = Endpoint("WDQS", "https://query.wikidata.org/sparql", "blazegraph",
                batch=100, class_batch=50, pause=0.5, timeout=120, attempts=4)
FAST = (WDQS_NEXT, QLEVER)  # tried in this order, WDQS for the rest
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

Fetch = Callable[[str, Endpoint], dict]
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


# The QLever endpoints know no prefixes by themselves; Blazegraph accepts them declared again
_PREFIXES = """PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX schema: <http://schema.org/>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
"""


def statements_query(qids: Iterable[str]) -> str:
    """WDQS: one row per statement, all properties at once (no cross product)."""
    props = " ".join(f"wdt:{p}" for p in PROPERTIES)
    return f"""SELECT ?item ?p ?v WHERE {{
  VALUES ?item {{ {_values(qids)} }}
  VALUES ?p {{ {props} owl:sameAs }}
  ?item ?p ?v .
}}"""


# QLever engine: one query per property – a fixed predicate is scanned only for the given items, a
# predicate variable or a UNION of properties may be evaluated over all of Wikidata first
STATEMENT_PREDICATES = {**{f"wdt:{p}": field for p, field in PROPERTIES.items()},
                        "owl:sameAs": "redirect"}


def property_query(qids: Iterable[str], predicate: str) -> str:
    return f"""{_PREFIXES}SELECT ?item ?v WHERE {{
  VALUES ?item {{ {_values(qids)} }}
  ?item {predicate} ?v .
}}"""


def labels_query(qids: Iterable[str], endpoint: Endpoint = WDQS) -> str:
    values = _values(qids)
    if endpoint.engine == "qlever":  # no label service: one optional label per language
        languages = LANGUAGES.split(",")
        optional = "\n  ".join(
            f'OPTIONAL {{ ?item rdfs:label ?{lang} . FILTER(LANG(?{lang}) = "{lang}") }}'
            for lang in languages)
        columns = " ".join(f"?{lang}" for lang in languages)
        return f"""{_PREFIXES}SELECT ?item {columns} ?description WHERE {{
  VALUES ?item {{ {values} }}
  {optional}
  OPTIONAL {{ ?item schema:description ?description . FILTER(LANG(?description) = "de") }}
}}"""
    return f"""SELECT ?item ?label ?description WHERE {{
  VALUES ?item {{ {values} }}
  SERVICE wikibase:label {{
    bd:serviceParam wikibase:language "{LANGUAGES}" .
    ?item rdfs:label ?label ; schema:description ?description .
  }}
}}"""


def sitelinks_query(qids: Iterable[str], endpoint: Endpoint = WDQS) -> str:
    """The German Wikipedia article: a plain join from the items, no OPTIONAL."""
    prefixes = _PREFIXES if endpoint.engine == "qlever" else ""
    return f"""{prefixes}SELECT ?item ?article WHERE {{
  VALUES ?item {{ {_values(qids)} }}
  ?article schema:about ?item ; schema:isPartOf <https://de.wikipedia.org/> .
}}"""


def classes_query(classes: Iterable[str], tops: Iterable[str], endpoint: Endpoint = WDQS) -> str:
    """Which of the top classes each class reaches via subclass of (P279*), itself included.
    On WDQS the optimizer is switched off so the path is walked upwards from the given classes."""
    allowed = ", ".join(f"wd:{q}" for q in tops)
    prefixes, hint = (_PREFIXES, "") if endpoint.engine == "qlever" else (
        "", 'hint:Query hint:optimizer "None" .\n  ')
    return f"""{prefixes}SELECT DISTINCT ?class ?top WHERE {{
  {hint}VALUES ?class {{ {_values(classes)} }}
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


def parse_property(response: dict, field: str, into: dict[str, dict[str, list[str]]]) -> None:
    """Rows of `property_query` into the structure of `parse_statements`."""
    for row in _rows(response):
        item, v = _ids([_value(row, "item")]), _value(row, "v")
        if item and v:
            into.setdefault(item[0], {}).setdefault(field, []).append(v)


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
            if key == "label" and not value:  # QLever: one column per language
                value = next((v for lang in LANGUAGES.split(",") if (v := _value(row, lang))),
                             None)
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
# anything that makes a batch go from a fast endpoint to the next (HTTPError is a URLError)
QLEVER_ERRORS = (urllib.error.URLError, TimeoutError, *DROPPED)


def fetch_sparql(query: str, endpoint: Endpoint = WDQS) -> dict:
    """POST the query. Retries rate limits, gateway errors, dropped connections and network errors
    with backoff; a server error (500, usually the 60 s timeout on WDQS) only once – the caller
    splits the batch or moves it to WDQS. Waits and slow queries are logged."""
    attempts = endpoint.attempts
    body = urllib.parse.urlencode({"query": query}).encode()
    url = endpoint.url

    def make_request() -> urllib.request.Request:
        return urllib.request.Request(url, data=body, headers={
            "Accept": "application/sparql-results+json",
            "User-Agent": USER_AGENT,
        })

    request = make_request()
    ids = query.count(" wd:Q")
    for attempt in range(attempts):
        started = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=endpoint.timeout) as response:
                result = json.load(response)
            if (took := time.monotonic() - started) > 20:
                _stderr(f"Wikidata: slow query on {endpoint.name} ({took:.0f} s, {ids} ids)")
            time.sleep(max(1.0, took * endpoint.pause))  # stay below the endpoint's budget
            return result
        except urllib.error.HTTPError as e:
            moved = e.headers.get("Location") if e.headers and e.code in (307, 308) else None
            if moved and url == endpoint.url:  # urllib does not repeat a POST: follow once
                url = urllib.parse.urljoin(endpoint.url, moved)
                _stderr(f"WARNING Wikidata {endpoint.name} moved to {url} – update its URL")
                request = make_request()
                continue
            last = attempt == attempts - 1 or (e.code == 500 and attempt >= 1)
            if e.code not in RETRY_HTTP or last:
                if e.code in (400, 500):
                    _stderr(f"Wikidata {endpoint.name} {e.code} ({ids} ids): {_error_text(e)}")
                raise
            wait = _retry_after(e) or 5 * 2**attempt
            _stderr(f"Wikidata {endpoint.name}: HTTP {e.code} – next attempt in {wait} s")
        except (urllib.error.URLError, TimeoutError, *DROPPED) as e:
            if attempt == attempts - 1:
                raise
            wait = 5 * 2**attempt
            _stderr(f"Wikidata {endpoint.name}: {type(e).__name__} – next attempt in {wait} s")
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
    refresh: bool = False,
) -> tuple[dict[str, dict], list[str]]:
    """Fetch missing and stale items, and the targets of merged items. -> (cache, report).
    `deadline`: time.monotonic() value after which no new batch starts (raises Incomplete).
    `refresh`: fetch every item again, e.g. after a change of the categories."""
    today = today or date.today()
    cache = load_cache(cache_path)
    done: set[str] = set()  # fetched in this run

    def stale(qid: str) -> bool:
        if qid in done:
            return False
        if refresh or qid not in cache:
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
    failed: list[str] = []  # items that failed on WDQS on their own
    failed_classes: list[str] = []
    fetched: list[str] = []
    answered: Counter[str] = Counter()  # endpoint name -> items it knew

    def items(batch: list[str], endpoint: Endpoint) -> dict:
        if endpoint.engine == "qlever":
            statements: dict[str, dict[str, list[str]]] = {}
            for predicate, field in STATEMENT_PREDICATES.items():
                parse_property(fetch(property_query(batch, predicate), endpoint), field, statements)
        else:
            statements = parse_statements(fetch(statements_query(batch), endpoint))
        labels = parse_labels(fetch(labels_query(batch, endpoint), endpoint))
        for qid, entry in parse_labels(fetch(sitelinks_query(batch, endpoint), endpoint)).items():
            labels.setdefault(qid, {}).update(entry)
        return {q: make_item(q, statements.get(q, {}), labels.get(q, {}), today.isoformat(),
                             cfg["gender"]) for q in batch}

    def classes(batch: list[str], endpoint: Endpoint) -> dict:
        found = parse_classes(fetch(classes_query(batch, tops, endpoint), endpoint))
        return {c: found.get(c, set()) for c in batch}

    def store(fresh: dict) -> None:
        """Superclasses of the new classes, kinds, into the cache. An item with a class that
        failed is left out: it is fetched again in the next run."""
        new = sorted({c for it in fresh.values() for c in it.get("classes", [])} - set(class_tops),
                     key=_number)
        for j in range(0, len(new), FAST[0].class_batch):
            part = new[j : j + FAST[0].class_batch]
            found = fast(part, classes, "classes")
            if found is not None:
                class_tops.update(found)
            else:
                for k in range(0, len(part), WDQS.class_batch):
                    class_tops.update(_split_on_timeout(part[k : k + WDQS.class_batch],
                                                        lambda b: classes(b, WDQS),
                                                        failed_classes, log))
        for qid, item in fresh.items():
            if any(c not in class_tops for c in item.get("classes", [])):
                continue
            if "classes" in item:
                item["kind"] = kind_of(item["classes"], class_tops, cfg["kinds"])
            cache[qid] = item
            fetched.append(qid)
            done.add(qid)
        save_cache(cache_path, cache)

    broken: set[str] = set()  # fast endpoints that failed in this run

    def fast(batch: list[str], run: Callable[[list[str], Endpoint], dict], what: str
             ) -> dict | None:
        """The first fast endpoint that answers; None if all fail."""
        for endpoint in FAST:
            if endpoint.name in broken:
                continue
            try:
                got = run(batch, endpoint)
            except QLEVER_ERRORS as e:
                broken.add(endpoint.name)
                log(f"Wikidata: {endpoint.name} failed for {len(batch)} {what} ({e}) – "
                    "skipped from now on")
                continue
            if what == "items":
                answered[endpoint.name] += sum(1 for it in got.values() if not it.get("missing"))
            return got
        return None

    def incomplete() -> Incomplete:
        left = sum(1 for q in wanted if stale(q))
        return Incomplete(f"Wikidata: time is up, {left} of {len(wanted)} items not fetched yet – "
                          "run again, the cache keeps the fetched ones")

    def time_is_up() -> bool:
        return deadline is not None and time.monotonic() > deadline

    for _round in range(3):  # later rounds: targets of merged items
        for i in range(0, len(todo), FAST[0].batch):
            if time_is_up():
                raise incomplete()
            batch = todo[i : i + FAST[0].batch]
            fresh = fast(batch, items, "items") or {}
            # WDQS: what the fast endpoints do not know (yet) or failed on
            rest = [q for q in batch if q not in fresh or fresh[q].get("missing")]
            for j in range(0, len(rest), WDQS.batch):
                if time_is_up():
                    store({q: it for q, it in fresh.items() if not it.get("missing")})
                    raise incomplete()
                got = _split_on_timeout(rest[j : j + WDQS.batch], lambda b: items(b, WDQS),
                                        failed, log)
                answered[WDQS.name] += sum(1 for it in got.values() if not it.get("missing"))
                fresh.update(got)
            for q in failed:
                fresh.pop(q, None)
            store(fresh)
            log(f"Wikidata: {min(i + FAST[0].batch, len(todo))}/{len(todo)} fetched")
        targets = {cache[q]["redirect"] for q in todo if "redirect" in cache.get(q, {})}
        todo = sorted((t for t in targets if stale(t)), key=_number)
        if not todo:
            break

    missing = sum(1 for q in fetched if cache[q].get("missing"))
    merged = sum(1 for q in fetched if "redirect" in cache[q])
    wiki = sum(1 for q in fetched if cache[q].get("wiki"))
    report.append(f"Wikidata: {len(fetched)} fetched, {missing} without result, "
                  f"{merged} merged into another item")
    by = ", ".join(f"{e.name} {answered[e.name]}" for e in (*FAST, WDQS))
    report.append(f"Wikidata: answered by {by}; {wiki} with a German Wikipedia article")
    if failed:
        report.append(f"WARNING Wikidata: {len(failed)} items failed and were skipped "
                      f"({', '.join(failed[:10])}) – fetched again in the next run")
    if failed_classes:
        report.append(f"WARNING Wikidata: {len(failed_classes)} classes failed – their items are "
                      "fetched again in the next run")
    return cache, report
