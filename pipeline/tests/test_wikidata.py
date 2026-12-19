import json
from datetime import date

from strassennamen import wikidata


def binding(qid, **values):
    row = {"item": {"type": "uri", "value": f"http://www.wikidata.org/entity/{qid}"}}
    for key, value in values.items():
        row[key] = {"value": value}
    return row


RESPONSE = {"results": {"bindings": [
    binding("Q7231", itemLabel="Rosa Luxemburg", itemDescription="Politikerin",
            gender="http://www.wikidata.org/entity/Q6581072", born="1871-03-05T00:00:00Z",
            died="1919-01-15T00:00:00Z", tops="http://www.wikidata.org/entity/Q5",
            parties="http://www.wikidata.org/entity/Q49768 http://www.wikidata.org/entity/Q153401",
            wiki="https://de.wikipedia.org/wiki/Rosa_Luxemburg"),
    binding("Q64", itemLabel="Berlin", tops="http://www.wikidata.org/entity/Q486972 "
            "http://www.wikidata.org/entity/Q56061"),
    binding("Q999", itemLabel="Q999"),
]}}


def test_parse_response():
    items = wikidata.parse_response(RESPONSE, "2026-12-19")
    rosa = items["Q7231"]
    assert rosa["kind"] == "person" and rosa["gender"] == "f"
    assert (rosa["born"], rosa["died"]) == (1871, 1919)
    assert rosa["parties"] == ["Q49768", "Q153401"]
    assert items["Q64"]["kind"] == "place"
    assert items["Q999"]["label"] is None  # the label service returns the id when it has none


def test_update_fetches_only_missing_and_stale(tmp_path):
    path = tmp_path / "wikidata.jsonl"
    wikidata.save_cache(path, {
        "Q64": {"qid": "Q64", "label": "Berlin", "fetched": "2026-12-01"},
        "Q7231": {"qid": "Q7231", "label": "alt", "fetched": "2020-01-01"},
    })
    asked: list[str] = []

    def fake_fetch(query):
        asked.append(query)
        return RESPONSE

    cache, report = wikidata.update(["Q64", "Q7231", "Q123"], path, today=date(2026, 12, 19),
                                    fetch=fake_fetch)
    assert len(asked) == 1
    values = asked[0].split("VALUES ?item {")[1].split("}")[0].split()
    assert values == ["wd:Q123", "wd:Q7231"]
    assert cache["Q7231"]["label"] == "Rosa Luxemburg"
    assert cache["Q123"] == {"qid": "Q123", "missing": True, "fetched": "2026-12-19"}
    assert [json.loads(line)["qid"] for line in path.read_text().splitlines()] == [
        "Q64", "Q123", "Q7231"]
    assert "1 without result" in report[-1]


def test_update_offline_uses_cache_only(tmp_path):
    path = tmp_path / "wikidata.jsonl"
    _, report = wikidata.update(["Q1"], path, offline=True,
                                fetch=lambda q: (_ for _ in ()).throw(AssertionError("no fetch")))
    assert "offline" in report[-1]
