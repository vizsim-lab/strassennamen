import gzip
import http.client
import io
import json
import time
import urllib.error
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


def fake_fetch(asked, fail_for=None, error=None):
    def fetch(query):
        asked.append(query)
        if fail_for and f"wd:{fail_for} " in query + " ":
            raise error or urllib.error.HTTPError(wikidata.ENDPOINT, 500, "timeout", None, None)
        if "VALUES ?p" in query:
            return STATEMENTS
        if "wikibase:label" in query:
            return LABELS
        if "schema:isPartOf" in query:
            return SITELINKS
        if "wdt:P279*" in query:
            return CLASSES
        raise AssertionError(query)

    return fetch


def values(query):
    return query.split("VALUES ?item {")[1].split("}")[0].split()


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
                  wikidata.sitelinks_query(["Q1"])):
        assert "P279" not in query and "OPTIONAL" not in query
        assert query.count("VALUES ?item") == 1
    query = wikidata.classes_query(["Q5", "Q515"], ["Q5", "Q486972"])
    assert "VALUES ?class { wd:Q5 wd:Q515 }" in query
    assert "FILTER(?top IN (wd:Q5, wd:Q486972))" in query


def test_update_fetches_only_missing_and_stale(tmp_path):
    path = tmp_path / "wikidata.jsonl"
    wikidata.save_cache(path, {
        "Q64": {"qid": "Q64", "label": "Berlin", "fetched": "2026-12-01"},
        "Q7231": {"qid": "Q7231", "label": "alt", "fetched": "2020-01-01"},
    })
    asked: list[str] = []
    cache, report = wikidata.update(["Q64", "Q7231", "Q123"], path, today=date(2026, 12, 19),
                                    fetch=fake_fetch(asked), log=lambda _: None)
    assert values(asked[0]) == ["wd:Q123", "wd:Q7231"]
    assert len(asked) == 4  # statements, labels, sitelinks, classes
    assert cache["Q7231"]["label"] == "Rosa Luxemburg" and cache["Q7231"]["kind"] == "person"
    assert cache["Q7231"]["wiki"] == "https://de.wikipedia.org/wiki/Rosa_Luxemburg"
    assert cache["Q123"] == {"qid": "Q123", "missing": True, "fetched": "2026-12-19"}
    assert [json.loads(line)["qid"] for line in path.read_text().splitlines()] == [
        "Q64", "Q123", "Q7231"]
    assert "2 fetched, 1 without result" in report[-1]


def test_merged_items_are_followed(tmp_path):
    path = tmp_path / "wikidata.jsonl"
    cache, report = wikidata.update(["Q111"], path, today=date(2026, 12, 19),
                                    fetch=fake_fetch([]), log=lambda _: None)
    assert cache["Q111"] == {"qid": "Q111", "redirect": "Q7231", "fetched": "2026-12-19"}
    assert wikidata.resolve(cache, "Q111") == "Q7231"
    assert cache["Q7231"]["label"] == "Rosa Luxemburg"
    assert "1 merged into another item" in report[-1]


def test_a_failing_item_is_split_off_and_skipped(tmp_path):
    path = tmp_path / "wikidata.jsonl"
    asked: list[str] = []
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
    asked: list[str] = []
    wikidata.update(["Q60", "Q119"], path, today=date(2026, 12, 19), fetch=fake_fetch(asked),
                    log=lambda _: None)
    # Q60: 60 % 60 = 0 -> kept for 180 days; Q119: 119 % 60 = 59 -> after 121 days
    assert values(asked[0]) == ["wd:Q119"]


def test_merge_keeps_the_newest_entry_per_item(tmp_path):
    older = tmp_path / "a.jsonl"
    wikidata.save_cache(older, {"Q1": {"qid": "Q1", "label": "old", "fetched": "2026-01-01"},
                                "Q2": {"qid": "Q2", "label": "only here", "fetched": "2026-01-01"}})
    newer = tmp_path / "b.jsonl.gz"
    with gzip.open(newer, "wt", encoding="utf-8") as f:
        f.write(json.dumps({"qid": "Q1", "label": "new", "fetched": "2026-12-01"}) + "\n")
    merged = wikidata.merge_caches([newer, older, tmp_path / "missing.jsonl"])
    assert merged["Q1"]["label"] == "new" and merged["Q2"]["label"] == "only here"
