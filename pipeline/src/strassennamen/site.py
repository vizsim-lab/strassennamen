"""Step `site`: interim -> map data in public/data/.

Contract with the frontend (src/data/types.ts, tests/web/): whoever changes fields or file names
bumps VERSION here and DATA_VERSION in src/data/types.ts in the same commit.

- <region>/streets.pmtiles: vector tiles, layer `streets`, zoom MINZOOM to MAXZOOM. Per street:
  `id`, `name`, `class` (street, square, path), `generic`, `count` (streets with the same name in
  the region; streets and squares together, paths on their own), `gender` of the namesake
  (f, m, x, + for several persons) and `kind` of the namesake. Missing values are left out.
- <region>/names.json: all streets as a table (`fields`, `rows`) plus the namesakes.
- <region>/stats.json: figures for the legend and the analysis panel.
- manifest.json: version, regions, files, licences.
"""

from __future__ import annotations

import json
import tarfile
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from strassennamen import wikidata
from strassennamen.config import Paths, Region

VERSION = 1
# What counts as one street. Bump it with any deliberate change of that rule (gap_m, merge_m,
# grouping): the next comparison with the published state then does not compare the number of
# streets (check.py) – names and areas still are. 1: gap_m only; 2: + pieces joined (merge_m).
STREETS_VERSION = 2
MINZOOM, MAXZOOM = 9, 14
LICENSES = [
    {"data": "streets, boundaries, namesake links", "source": "OpenStreetMap contributors",
     "license": "ODbL 1.0", "url": "https://www.openstreetmap.org/copyright"},
    {"data": "namesake details", "source": "Wikidata", "license": "CC0 1.0",
     "url": "https://www.wikidata.org/wiki/Wikidata:Licensing"},
]


def fields(region: Region) -> list[str]:
    return ["id", "name", *(lv.field for lv in region.levels), "length", "lon", "lat", "bbox",
            "generic", "class", "namesakes", "gender", "kind", "count"]


def namesake_traits(qids: list[str], cache: dict[str, dict]) -> tuple[str | None, str | None]:
    """-> (gender, kind) of a street from its namesakes."""
    items = [cache[q] for q in qids if q in cache and not cache[q].get("missing")]
    persons = [i for i in items if i.get("kind") == "person"]
    if len(persons) > 1:
        return "+", "person"
    if persons:
        return persons[0].get("gender"), "person"
    if items:
        return None, items[0].get("kind") or "other"
    return None, None


def _compact(d: dict) -> dict:
    return {k: v for k, v in d.items() if v not in (None, [], "")}


def stats(rows: list[dict], levels: dict[str, list[str]], meta: dict) -> dict:
    streets = [r for r in rows if r["class"] != "path"]
    by_name = Counter(r["name"] for r in streets)
    duplicates = {n: c for n, c in by_name.items() if c > 1}
    persons = [r for r in streets if r.get("kind") == "person"]
    gender = Counter(r.get("gender") for r in persons)
    per_level: dict[str, list[dict]] = {}
    for field, area_names in levels.items():
        counters: dict[str, Counter] = defaultdict(Counter)
        for r in streets:
            c = counters[r.get(field) or ""]
            c["streets"] += 1
            c["known"] += bool(r.get("namesakes"))
            if r.get("kind") == "person":
                c["persons"] += 1
                c[r.get("gender") or "?"] += 1
        per_level[field] = [
            {"name": n, "streets": counters[n]["streets"], "known": counters[n]["known"],
             "persons": counters[n]["persons"], "f": counters[n]["f"], "m": counters[n]["m"]}
            for n in area_names if counters[n]["streets"]
        ]
    return {
        "version": VERSION,
        "streets_version": STREETS_VERSION,
        "region": meta["region"],
        "generated": date.today().isoformat(),
        "osm_timestamp": meta.get("osm_timestamp"),
        "counts": {
            "ways": meta.get("ways"), "streets": len(streets), "names": len(by_name),
            "duplicate_names": len(duplicates), "duplicate_streets": sum(duplicates.values()),
            "paths": len(rows) - len(streets), "outside": meta.get("outside"),
        },
        "classes": dict(Counter(r["class"] for r in rows).most_common()),
        "generics": [[g, n] for g, n in Counter(r["generic"] for r in streets).most_common()],
        "top_duplicates": [[name, n] for name, n in
                           sorted(duplicates.items(), key=lambda kv: (-kv[1], kv[0]))[:30]],
        "namesakes": {
            "known": sum(1 for r in streets if r.get("namesakes")),
            "persons": len(persons), "f": gender["f"], "m": gender["m"], "x": gender["x"],
            "multiple": gender["+"],
            "kinds": dict(Counter(r.get("kind") or "unknown" for r in streets
                                  if r.get("namesakes")).most_common()),
            "sources": dict(Counter(r.get("source") or "none" for r in streets).most_common()),
        },
        "levels": per_level,
        "checks": meta.get("checks", {}),
    }


def write(region: Region, paths: Paths, *, tiles: bool = True) -> tuple[dict, list[str]]:
    meta = json.loads((paths.interim / "streets.json").read_text(encoding="utf-8"))
    cache = wikidata.load_cache(paths.cache / "wikidata.jsonl")
    rows: list[dict] = meta["streets"]
    for r in rows:
        r["gender"], r["kind"] = namesake_traits(r["namesakes"], cache)
    groups = Counter((r["name"], r["class"] == "path") for r in rows)
    for r in rows:
        r["count"] = groups[(r["name"], r["class"] == "path")]

    out = paths.out / region.code
    out.mkdir(parents=True, exist_ok=True)
    report: list[str] = []

    qids = sorted({q for r in rows for q in r["namesakes"]}, key=lambda q: int(q[1:]))
    namesakes = {}
    for q in qids:
        item = cache.get(q)
        if item and not item.get("missing"):
            namesakes[q] = _compact({
                "label": item.get("label"), "description": item.get("description"),
                "kind": item.get("kind"), "gender": item.get("gender"), "born": item.get("born"),
                "died": item.get("died"), "wiki": item.get("wiki"),
            })
    cols = fields(region)
    table = [[(r["namesakes"] or None) if c == "namesakes" else r.get(c) for c in cols]
             for r in rows]
    _write_json(out / "names.json", {
        "version": VERSION, "region": region.code, "osm_timestamp": meta.get("osm_timestamp"),
        "fields": cols, "rows": table, "namesakes": namesakes,
    })

    figures = stats(rows, meta["levels"], meta)
    _write_json(out / "stats.json", figures)

    if tiles:
        _tiles(rows, paths.interim / "streets.geojsonl", out / "streets.pmtiles")
        report.append(f"Tiles: {(out / 'streets.pmtiles').stat().st_size / 1e6:.1f} MB")

    _manifest(paths.out / "manifest.json", region, meta, tiles)
    c, n = figures["counts"], figures["namesakes"]
    report += [
        f"names.json: {(out / 'names.json').stat().st_size / 1e6:.1f} MB, {len(table)} streets",
        f"Streets and squares: {c['streets']} streets, {c['names']} names, "
        f"{c['duplicate_names']} used more than once; plus {c['paths']} paths",
        f"Namesake known: {n['known']} ({100 * n['known'] / max(1, c['streets']):.0f} %), "
        f"persons {n['persons']}: {n['f']} women, {n['m']} men",
    ]
    return figures, report


def _write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def _tiles(rows: list[dict], geojsonl: Path, target: Path) -> None:
    import manby

    with geojsonl.open("w", encoding="utf-8") as f:
        for r in rows:
            props = _compact({"id": r["id"], "name": r["name"], "class": r["class"],
                              "generic": r["generic"], "count": r["count"], "gender": r["gender"],
                              "kind": r["kind"]})
            geom = {"type": "MultiLineString", "coordinates": r["lines"]}
            f.write(json.dumps({"type": "Feature", "properties": props, "geometry": geom},
                               ensure_ascii=False, separators=(",", ":")) + "\n")
    manby.tile({"streets": str(geojsonl)}, str(target), minimum_zoom=MINZOOM, maximum_zoom=MAXZOOM,
               no_feature_limit=True, no_tile_size_limit=True, quiet=True,
               name="Straßennamen", attribution="© OpenStreetMap contributors, Wikidata")


def _manifest(path: Path, region: Region, meta: dict, tiles: bool) -> None:
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    regions = old.get("regions", {}) if old.get("version") == VERSION else {}
    regions[region.code] = {
        "name": region.name,
        "osm_timestamp": meta.get("osm_timestamp"),
        "generated": date.today().isoformat(),
        "levels": [{"field": lv.field, "title": lv.title} for lv in region.levels],
        "files": {
            "names": f"{region.code}/names.json",
            "stats": f"{region.code}/stats.json",
            **({"tiles": f"{region.code}/streets.pmtiles"} if tiles else {}),
        },
    }
    _write_json(path, {"version": VERSION, "default": old.get("default", region.code),
                       "regions": regions, "licenses": LICENSES})


def previous_stats(previous: Path | None, region: str) -> dict | None:
    """Stats of the published state: from a folder or from data-<region>.tar.gz."""
    if not previous or not previous.exists():
        return None
    archives = [previous] if previous.is_file() else sorted(previous.glob("*.tar.gz"))
    for archive in archives:
        with tarfile.open(archive) as tar:
            try:
                member = tar.extractfile(f"{region}/stats.json")
            except KeyError:
                continue
            if member:
                return json.load(member)
    path = previous / region / "stats.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
