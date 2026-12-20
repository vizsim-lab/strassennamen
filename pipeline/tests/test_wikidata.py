import gzip
import http.client
import io
import json
import time
import urllib.error
from dataclasses import replace
from datetime import date

import pytest

from strassennamen import wikidata

E = "http://www.wikidata.org/entity/"
SAME_AS = "http://www.w3.org/2002/07/owl#sameAs"


def row(**values):
    return {key: {"value": value} for key, value in values.items()}


def statement(qid, prop, value):
    p = SAME_AS if prop == "sameAs" else f"http://www.wikidata.org/prop/direct/{prop}"
    return row(item=E + qid, p=p, v=E + value if value.startswith("Q") else value)


def response(*rows):
    return {"results": {"bindings": list(rows)}}


STATEMENTS = response(
    statement("Q7231", "P21", "Q6581072"),
    statement("Q7231", "P31", "Q5"),
    statement("Q7231", "P569", "1871-03-05T00:00:00Z"),
    statement("Q7231", "P570", "1919-01-15T00:00:00Z"),
    statement("Q7231", "P102", "Q153401"),
    statement("Q7231", "P102", "Q49768"),
    statement("Q7231", "P570", "http://www.wikidata.org/.well-known/genid/0a1b"),  # unknown value
    statement("Q64", "P31", "Q1549591"),  # big city
    statement("Q111", "sameAs", "Q7231"),  # merged item
)
LABELS = response(
    row(item=E + "Q7231", label="Rosa Luxemburg", description="Politikerin"),
    row(item=E + "Q64", label="Berlin", description="Hauptstadt Deutschlands"),
    row(item=E + "Q111", label="Q111"),
    row(item=E + "Q123", label="Q123"),  # the label service returns the id when there is no label
)
SITELINKS = response(
    row(item=E + "Q7231", article="https://de.wikipedia.org/wiki/Rosa_Luxemburg"),
)
CLASSES = response(
    row(**{"class": E + "Q5", "top": E + "Q5"}),
    row(**{"class": E + "Q1549591", "top": E + "Q486972"}),
)


def qlever_answer(query):
    """The same data as QLever gives it: one query per property, a label column per language."""
    if "?item ?v" in query:
        predicate = query.split("?item ")[-1].split(" ?v")[0]
        iri = (SAME_AS if predicate == "owl:sameAs"
               else "http://www.wikidata.org/prop/direct/" + predicate.removeprefix("wdt:"))
        rows = STATEMENTS["results"]["bindings"]
        return response(*({"item": r["item"], "v": r["v"]} for r in rows
                          if r["p"]["value"] == iri))
    if "rdfs:label" in query:
        return response(*({"item": r["item"], "de": r["label"], **({"description": r["description"]}
                                                                    if "description" in r else {})}
                          for r in LABELS["results"]["bindings"]
                          if r["label"]["value"] != r["item"]["value"].removeprefix(E)))
    return None


def fake_fetch(asked, fail_for=None, error=None, qlever_down=False, qlever_lacks=(), down=()):
    """asked: (endpoint name, query). fail_for: WDQS fails for queries with this item (500 or
    `error`); the QLever endpoints fail for it too. qlever_down: both QLever endpoints fail; down:
    names of endpoints that fail. qlever_lacks: items the QLever endpoints do not know (yet)."""
    def answer(query):
        if "VALUES ?p" in query:
            return STATEMENTS
        if "wikibase:label" in query:
            return LABELS
        if "schema:isPartOf" in query:
            return SITELINKS
        if "wdt:P279*" in query:
            return CLASSES
        raise AssertionError(query)

    def fetch(query, endpoint):
        asked.append((endpoint.name, query))
        if endpoint.name in down:
            raise urllib.error.URLError(f"{endpoint.name} unreachable")
        if endpoint.engine == "qlever":
            if qlever_down or (fail_for and f"wd:{fail_for} " in query + " "):
                raise urllib.error.URLError("QLever unreachable")
            rows = (qlever_answer(query) or answer(query))["results"]["bindings"]
            return response(*(r for r in rows if "item" not in r
                              or r["item"]["value"].removeprefix(E) not in qlever_lacks))
        if fail_for and f"wd:{fail_for} " in query + " ":
            raise error or urllib.error.HTTPError(endpoint.url, 500, "timeout", None, None)
        return answer(query)

    return fetch


def values(query):
    return query.split("VALUES ?item {")[1].split("}")[0].split()


def on(asked, name):
    return [q for endpoint, q in asked if endpoint == name]


def test_qlever_label_columns_fall_back_from_de_to_mul_to_en():
    rows = response(row(item=E + "Q1", mul="Rosa Luxemburg", en="Rosa Luxemburg (en)"),
                    row(item=E + "Q2", en="Only English"),
                    row(item=E + "Q3", de="Deutsch", mul="mul", description="Beschreibung"))
    labels = wikidata.parse_labels(rows)
    assert [labels[q].get("label") for q in ("Q1", "Q2", "Q3")] == [
        "Rosa Luxemburg", "Only English", "Deutsch"]
    assert labels["Q3"]["description"] == "Beschreibung"


def test_items_from_statements_labels_and_classes():
    statements, labels = wikidata.parse_statements(STATEMENTS), wikidata.parse_labels(LABELS)
    labels["Q7231"].update(wikidata.parse_labels(SITELINKS)["Q7231"])
    rosa = wikidata.make_item("Q7231", statements["Q7231"], labels["Q7231"], "2026-12-19",
                              {"Q6581072": "f"})
    assert rosa["gender"] == "f" and rosa["classes"] == ["Q5"]
    assert (rosa["born"], rosa["died"]) == (1871, 1919)
    assert rosa["parties"] == ["Q49768", "Q153401"]
    assert rosa["wiki"] == "https://de.wikipedia.org/wiki/Rosa_Luxemburg"
    assert wikidata.make_item("Q123", {}, labels.get("Q123", {}), "2026-12-19", {}) == {
        "qid": "Q123", "missing": True, "fetched": "2026-12-19"}
    merged = wikidata.make_item("Q111", statements["Q111"], {}, "2026-12-19", {})
    assert merged["redirect"] == "Q7231"

    tops = wikidata.parse_classes(CLASSES)
    kinds = {"person": ["Q5"], "place": ["Q486972"]}
    assert wikidata.kind_of(["Q5"], tops, kinds) == "person"
    assert wikidata.kind_of(["Q1549591"], tops, kinds) == "place"
    assert wikidata.kind_of(["Q42"], tops, kinds) is None


def test_queries_start_from_the_items():
    # no VALUES inside an OPTIONAL: the class hierarchy has its own query
    for query in (wikidata.statements_query(["Q1"]), wikidata.labels_query(["Q1"]),
                  wikidata.sitelinks_query(["Q1"]), wikidata.property_query(["Q1"], "wdt:P31"),
                  wikidata.sitelinks_query(["Q1"], wikidata.QLEVER)):
        assert "P279" not in query and "OPTIONAL" not in query
        assert query.count("VALUES ?item") == 1
    qlever = wikidata.labels_query(["Q1"], wikidata.QLEVER)
    assert "wikibase:label" not in qlever and qlever.count("VALUES") == 1
    assert 'FILTER(LANG(?mul) = "mul")' in qlever
    # QLever knows no prefixes and no query hints
    for query in (qlever, wikidata.property_query(["Q1"], "owl:sameAs"),
                  wikidata.classes_query(["Q5"], ["Q5"], wikidata.QLEVER)):
        assert query.startswith("PREFIX wd:") and "hint:" not in query
    query = wikidata.classes_query(["Q5", "Q515"], ["Q5", "Q486972"])
    assert "VALUES ?class { wd:Q5 wd:Q515 }" in query
    assert "FILTER(?top IN (wd:Q5, wd:Q486972))" in query


def test_update_fetches_only_missing_and_stale(tmp_path):
    path = tmp_path / "wikidata.jsonl"
    wikidata.save_cache(path, {
        "Q64": {"qid": "Q64", "label": "Berlin", "fetched": "2026-12-01"},
        "Q7231": {"qid": "Q7231", "label": "alt", "fetched": "2020-01-01"},
    })
    asked: list[tuple[str, str]] = []
    cache, report = wikidata.update(["Q64", "Q7231", "Q123"], path, today=date(2026, 12, 19),
                                    fetch=fake_fetch(asked), log=lambda _: None)
    fast = on(asked, "WDQS v2")
    assert values(fast[0]) == ["wd:Q123", "wd:Q7231"] and not on(asked, "QLever")
    assert len(fast) == 8 + 2 + 1  # a query per property and sameAs, labels, sitelinks, classes
    # Q123 is unknown there (missing): the old WDQS is asked for it alone
    assert {tuple(values(q)) for q in on(asked, "WDQS")} == {("wd:Q123",)}
    assert cache["Q7231"]["label"] == "Rosa Luxemburg" and cache["Q7231"]["kind"] == "person"
    assert cache["Q7231"]["wiki"] == "https://de.wikipedia.org/wiki/Rosa_Luxemburg"
    assert cache["Q123"] == {"qid": "Q123", "missing": True, "fetched": "2026-12-19"}
    assert [json.loads(line)["qid"] for line in path.read_text().splitlines()] == [
        "Q64", "Q123", "Q7231"]
    assert "2 fetched, 1 without result" in report[-2]
    assert "WDQS v2 1, QLever 0, WDQS 0; 1 with a German Wikipedia article" in report[-1]


def test_wdqs_answers_when_qlever_is_down_or_lacks_an_item(tmp_path):
    asked: list[tuple[str, str]] = []
    today = date(2026, 12, 19)
    cache, report = wikidata.update(["Q64", "Q7231"], tmp_path / "a.jsonl", today=today,
                                    fetch=fake_fetch(asked, qlever_down=True), log=lambda _: None)
    assert cache["Q7231"]["kind"] == "person" and cache["Q64"]["kind"] == "place"
    assert "WDQS v2 0, QLever 0, WDQS 2" in report[-1]
    assert any("wikibase:label" in q for q in on(asked, "WDQS"))
    asked.clear()
    cache, report = wikidata.update(["Q64", "Q7231"], tmp_path / "b.jsonl", today=today,
                                    fetch=fake_fetch(asked, qlever_lacks=("Q7231",)),
                                    log=lambda _: None)
    assert cache["Q7231"]["label"] == "Rosa Luxemburg"  # newer than QLever's dump: from WDQS
    assert "WDQS v2 1, QLever 0, WDQS 1" in report[-1]


def test_merged_items_are_followed(tmp_path):
    path = tmp_path / "wikidata.jsonl"
    cache, report = wikidata.update(["Q111"], path, today=date(2026, 12, 19),
                                    fetch=fake_fetch([]), log=lambda _: None)
    assert cache["Q111"] == {"qid": "Q111", "redirect": "Q7231", "fetched": "2026-12-19"}
    assert wikidata.resolve(cache, "Q111") == "Q7231"
    assert cache["Q7231"]["label"] == "Rosa Luxemburg"
    assert "1 merged into another item" in report[-2]


def test_a_failing_item_is_split_off_and_skipped(tmp_path):
    path = tmp_path / "wikidata.jsonl"
    asked: list[tuple[str, str]] = []
    cache, report = wikidata.update(["Q64", "Q666", "Q7231"], path, today=date(2026, 12, 19),
                                    fetch=fake_fetch(asked, fail_for="Q666"), log=lambda _: None)
    assert "Q666" not in cache  # fetched again in the next run
    assert cache["Q64"]["kind"] == "place" and cache["Q7231"]["kind"] == "person"
    assert report[-1].startswith("WARNING") and "Q666" in report[-1]


def test_update_offline_uses_cache_only(tmp_path):
    path = tmp_path / "wikidata.jsonl"
    _, report = wikidata.update(["Q1"], path, offline=True,
                                fetch=lambda q: (_ for _ in ()).throw(AssertionError("no fetch")))
    assert "offline" in report[-1]


def test_a_dropped_connection_splits_the_batch_too(tmp_path):
    dropped = http.client.RemoteDisconnected("Remote end closed connection without response")
    cache, report = wikidata.update(["Q64", "Q666", "Q7231"], tmp_path / "wikidata.jsonl",
                                    today=date(2026, 12, 19), log=lambda _: None,
                                    fetch=fake_fetch([], fail_for="Q666", error=dropped))
    assert "Q666" not in cache and cache["Q7231"]["kind"] == "person"
    assert "Q666" in report[-1]


def test_fetch_retries_a_dropped_connection(monkeypatch):
    empty = io.BytesIO(b'{"results": {"bindings": []}}')
    answers = [http.client.RemoteDisconnected("closed"), empty]

    def urlopen(request, timeout):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(wikidata.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(wikidata.time, "sleep", lambda _: None)
    assert wikidata.fetch_sparql("SELECT ?x WHERE {}") == {"results": {"bindings": []}}
    assert answers == []


def test_deadline_stops_before_the_next_batch(tmp_path):
    path = tmp_path / "wikidata.jsonl"
    with pytest.raises(wikidata.Incomplete, match="2 of 2 items not fetched"):
        wikidata.update(["Q64", "Q7231"], path, today=date(2026, 12, 19), log=lambda _: None,
                        fetch=fake_fetch([]), deadline=time.monotonic() - 1)


def test_refreshes_are_spread_by_item_number(tmp_path):
    path = tmp_path / "wikidata.jsonl"
    fetched = "2026-06-22"  # 180 days before today
    wikidata.save_cache(path, {q: {"qid": q, "label": q, "fetched": fetched}
                               for q in ("Q60", "Q119")})
    asked: list[tuple[str, str]] = []
    wikidata.update(["Q60", "Q119"], path, today=date(2026, 12, 19), fetch=fake_fetch(asked),
                    log=lambda _: None)
    # Q60: 60 % 60 = 0 -> kept for 180 days; Q119: 119 % 60 = 59 -> after 121 days
    assert values(asked[0][1]) == ["wd:Q119"]


def test_merge_keeps_the_newest_entry_per_item(tmp_path):
    older = tmp_path / "a.jsonl"
    wikidata.save_cache(older, {"Q1": {"qid": "Q1", "label": "old", "fetched": "2026-01-01"},
                                "Q2": {"qid": "Q2", "label": "only here", "fetched": "2026-01-01"}})
    newer = tmp_path / "b.jsonl.gz"
    with gzip.open(newer, "wt", encoding="utf-8") as f:
        f.write(json.dumps({"qid": "Q1", "label": "new", "fetched": "2026-12-01"}) + "\n")
    merged = wikidata.merge_caches([newer, older, tmp_path / "missing.jsonl"])
    assert merged["Q1"]["label"] == "new" and merged["Q2"]["label"] == "only here"


def test_refresh_fetches_every_item_once(tmp_path):
    path = tmp_path / "wikidata.jsonl"
    wikidata.save_cache(path, {"Q64": {"qid": "Q64", "label": "alt", "fetched": "2026-12-19"}})
    asked: list[tuple[str, str]] = []
    cache, _ = wikidata.update(["Q64", "Q111"], path, today=date(2026, 12, 19), refresh=True,
                               fetch=fake_fetch(asked), log=lambda _: None)
    assert cache["Q64"]["label"] == "Berlin"  # fetched again although fresh
    first = [values(q) for endpoint, q in asked if "wdt:P21" in q]
    assert first == [["wd:Q64", "wd:Q111"], ["wd:Q7231"]]  # the merge target once, in round 2


def test_a_failing_fast_endpoint_is_skipped_for_the_rest_of_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(wikidata, "FAST", tuple(replace(e, batch=1) for e in wikidata.FAST))
    asked: list[tuple[str, str]] = []
    cache, report = wikidata.update(["Q64", "Q7231"], tmp_path / "wikidata.jsonl",
                                    today=date(2026, 12, 19), log=lambda _: None,
                                    fetch=fake_fetch(asked, down=("WDQS v2",)))
    assert cache["Q64"]["kind"] == "place" and cache["Q7231"]["kind"] == "person"
    assert len(on(asked, "WDQS v2")) == 1  # its first query failed, then it was left out
    assert "WDQS v2 0, QLever 2, WDQS 0" in report[-1]


def test_fetch_follows_a_moved_endpoint_once(monkeypatch):
    urls = []

    def urlopen(request, timeout):
        urls.append(request.full_url)
        if len(urls) == 1:
            raise urllib.error.HTTPError(request.full_url, 308, "Permanent Redirect",
                                         {"Location": "https://new.example/api/wikidata"}, None)
        return io.BytesIO(b'{"results": {"bindings": []}}')

    monkeypatch.setattr(wikidata.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(wikidata.time, "sleep", lambda _: None)
    assert wikidata.fetch_sparql("SELECT ?x WHERE {}", wikidata.QLEVER) == {
        "results": {"bindings": []}}
    assert urls == [wikidata.QLEVER.url, "https://new.example/api/wikidata"]
