import json

from strassennamen import build, site
from strassennamen.check import compare
from strassennamen.config import load_region

from .conftest import MINI


def run(project, tiles=True):
    region = load_region("berlin")
    build.build(region, project, MINI, offline=True)
    return site.write(region, project, tiles=tiles)


def rows_by_name(project):
    data = json.loads((project.out / "berlin" / "names.json").read_text(encoding="utf-8"))
    fields = data["fields"]
    rows = [dict(zip(fields, row, strict=True)) for row in data["rows"]]
    by_name: dict[str, list[dict]] = {}
    for r in rows:
        by_name.setdefault(r["name"], []).append(r)
    return data, by_name


def test_build_and_site_write_the_contract(project):
    figures, report = run(project)
    data, by_name = rows_by_name(project)

    assert data["version"] == site.VERSION
    assert len(by_name["Berliner Straße"]) == 2          # two shared-node ways + one far away
    assert {r["district"] for r in by_name["Berliner Straße"]} == {"West", "Ost"}
    assert all(r["count"] == 2 for r in by_name["Berliner Straße"])
    assert len(by_name["Hauptstraße"]) == 2               # dual carriageway joined, one elsewhere
    assert "Außenstraße" not in by_name                   # mostly outside the boundary
    assert by_name["Hauptweg"][0]["class"] == "path"
    assert by_name["Rosa-Luxemburg-Platz"][0]["gender"] == "f"
    assert by_name["Rosa-Luxemburg-Platz"][0]["kind"] == "person"
    assert by_name["Goethestraße"][0]["namesakes"] == ["Q5879"]   # via P138 of the street item
    assert by_name["Selbststraße"][0]["namesakes"] is None        # self reference dropped
    assert data["namesakes"]["Q7231"]["label"] == "Rosa Luxemburg"

    assert figures["counts"]["streets"] == 8
    assert figures["counts"]["names"] == 6
    assert figures["counts"]["paths"] == 1
    assert figures["counts"]["outside"] == 1
    assert figures["top_duplicates"][:2] == [["Berliner Straße", 2], ["Hauptstraße", 2]]
    assert figures["checks"]["namesake_is_street"] == ["Selbststraße"]
    assert figures["namesakes"]["f"] == 1 and figures["namesakes"]["m"] == 1
    assert {a["name"] for a in figures["levels"]["district"]} == {"West", "Ost"}

    manifest = json.loads((project.out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["regions"]["berlin"]["files"]["tiles"] == "berlin/streets.pmtiles"
    assert (project.out / "berlin" / "streets.pmtiles").stat().st_size > 1000
    assert any(line.startswith("Tiles:") for line in report)


def test_published_state_guards_against_loss(project):
    figures, _ = run(project, tiles=False)
    ok, _ = compare(figures, figures)
    assert ok
    bigger = json.loads(json.dumps(figures))
    bigger["counts"]["streets"] = 100
    ok, messages = compare(figures, bigger)
    assert not ok and messages[0].startswith("LOSS streets")
    gone = json.loads(json.dumps(figures))
    gone["levels"]["district"].append({"name": "Süd", "streets": 3})
    ok, messages = compare(figures, gone)
    assert not ok and "missing Süd" in messages[-1]


def test_a_new_street_rule_skips_only_the_street_count(project):
    figures, _ = run(project, tiles=False)
    older = json.loads(json.dumps(figures))
    older["streets_version"] = figures["streets_version"] - 1
    older["counts"]["streets"] = 100
    ok, messages = compare(figures, older)
    assert ok and "not checked" in messages[0]
    older["counts"]["names"] = 100
    ok, messages = compare(figures, older)
    assert not ok and messages[1].startswith("LOSS names")
    del older["streets_version"]  # published before the version existed: rule 1
    older["counts"]["names"] = figures["counts"]["names"]
    ok, _ = compare(figures, older)
    assert ok


def test_previous_stats_from_archive(project, tmp_path):
    import tarfile

    figures, _ = run(project, tiles=False)
    archive = tmp_path / "data-berlin.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(project.out / "berlin", arcname="berlin")
    assert site.previous_stats(tmp_path, "berlin")["counts"] == figures["counts"]
    assert site.previous_stats(tmp_path / "nothing", "berlin") is None
