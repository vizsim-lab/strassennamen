"""Step `build`: OSM extract -> streets with areas, generic and namesakes
(pipeline/data/interim/<region>/streets.json)."""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path

from strassennamen import names, osm, wikidata
from strassennamen.areas import Areas, Assignment
from strassennamen.config import Paths, Region, way_classes
from strassennamen.geo import Projection
from strassennamen.streets import Street, build_streets, join_pieces, merge


def _point_on_line(street: Street, proj: Projection) -> tuple[float, float]:
    """The point of the line closest to its centroid (for zooming and lists)."""
    pts = [p for line in street.xy for p in line]
    mx = sum(p[0] for p in pts) / len(pts)
    my = sum(p[1] for p in pts) / len(pts)
    x, y = min(pts, key=lambda p: (p[0] - mx) ** 2 + (p[1] - my) ** 2)
    return proj.lonlat(x, y)


def _bbox(street: Street) -> list[float]:
    lons = [p[0] for line in street.lines for p in line]
    lats = [p[1] for line in street.lines for p in line]
    return [round(min(lons), 5), round(min(lats), 5), round(max(lons), 5), round(max(lats), 5)]


def _join_pieces(kept: list[tuple[Street, Assignment]], field: str, merge_m: float
                 ) -> tuple[list[tuple[Street, Assignment]], int, int]:
    """Pieces of one street in the same area of the finest level -> one street; its areas are
    those of the longest piece, its share inside the region the length-weighted mean."""
    groups = join_pieces([s for s, _ in kept], [a.areas.get(field) for _, a in kept], merge_m)
    out: list[tuple[Street, Assignment]] = []
    joined = streets = 0
    for idx in groups:
        parts = [kept[i] for i in idx]
        if len(parts) == 1:
            out.append(parts[0])
            continue
        street = merge([s for s, _ in parts])
        longest = max(parts, key=lambda p: p[0].length)
        share = sum(s.length * a.share for s, a in parts) / max(street.length, 1e-9)
        out.append((street, Assignment(share=share, areas=dict(longest[1].areas))))
        joined += len(parts)
        streets += 1
    out.sort(key=lambda p: (p[0].name, p[0].id))
    return out, joined, streets


def build(region: Region, paths: Paths, pbf: Path, *, offline: bool = False,
          wikidata_minutes: float | None = None, wikidata_refresh: bool = False) -> list[str]:
    """`wikidata_minutes`: time for the Wikidata queries; raises wikidata.Incomplete when it is
    used up (the cache keeps what was fetched). `wikidata_refresh`: fetch every item again."""
    deadline = time.monotonic() + wikidata_minutes * 60 if wikidata_minutes else None
    report: list[str] = []
    filtered = osm.prefilter(pbf, paths.interim / "filtered.osm.pbf")
    timestamp = osm.data_timestamp(pbf)
    ways = osm.read_ways(filtered, way_classes())
    levels = {region.boundary_admin_level} | {lv.admin_level for lv in region.levels}
    boundaries = osm.read_boundaries(filtered, levels)
    report.append(f"OSM: {len(ways)} named ways, {len(boundaries)} boundaries, "
                  f"data as of {timestamp or 'unknown'}")
    if not ways:
        raise SystemExit("ERROR no named ways in the data")

    proj = Projection(sum(w.coords[0][1] for w in ways) / len(ways))
    streets = build_streets(ways, region.gap_m, proj)
    areas = Areas(region, boundaries, proj)
    if areas.without_outer_boundary:
        report.append(f"WARNING boundary {region.boundary_name} missing – "
                      "region = union of its areas")

    kept = []
    outside = 0
    for s in streets:
        a = areas.assign(s.xy)
        if a.share >= region.min_share:
            kept.append((s, a))
        else:
            outside += 1
    report.append(f"Streets: {len(kept)} (outside the boundary: {outside})")
    if region.levels and region.merge_m > 0:
        kept, pieces, joined = _join_pieces(kept, region.levels[-1].field, region.merge_m)
        report.append(f"Joined pieces of one street (same name and {region.levels[-1].field}, "
                      f"up to {region.merge_m:.0f} m apart): {pieces} pieces into {joined} "
                      f"streets, {len(kept)} streets in all")

    # Namesakes: OSM tag name:etymology:wikidata, else "named after" (P138) of the street's item
    self_refs: list[str] = []
    for s, _ in kept:
        if set(s.etymology) & set(s.wikidata):
            self_refs.append(s.name)
            s.etymology = [q for q in s.etymology if q not in s.wikidata]
    qids = {q for s, _ in kept for q in s.etymology + s.wikidata}
    cache_path = paths.cache / "wikidata.jsonl"
    cache, lines = wikidata.update(qids, cache_path, offline=offline, deadline=deadline,
                                   refresh=wikidata_refresh)
    report += lines
    source: dict[str, str] = {}
    for s, _ in kept:
        if s.etymology:
            source[s.id] = "osm"
            continue
        named_after = [q for item in s.wikidata
                       for q in cache.get(wikidata.resolve(cache, item), {}).get("named_after", [])]
        if named_after:
            s.etymology = list(dict.fromkeys(named_after))
            source[s.id] = "p138"
    new = {q for s, _ in kept for q in s.etymology} - set(cache)
    if new:
        cache, lines = wikidata.update(new, cache_path, offline=offline, deadline=deadline)
        report += lines[1:]
    for s, _ in kept:  # merged Wikidata items -> their target
        s.etymology = list(dict.fromkeys(wikidata.resolve(cache, q) for q in s.etymology))
    if self_refs:
        report.append(f"CHECK namesake is the street itself: {len(self_refs)} "
                      f"({', '.join(sorted(self_refs)[:10])})")

    rows = []
    for s, a in kept:
        generic, specific = names.split_name(s.name)
        lon, lat = _point_on_line(s, proj)
        rows.append({
            "id": s.id, "name": s.name, "class": s.cls, "length": round(s.length),
            "share": round(a.share, 3), **a.areas, "generic": generic, "specific": specific,
            "namesakes": s.etymology, "wikidata": s.wikidata, "source": source.get(s.id),
            "lon": round(lon, 5), "lat": round(lat, 5), "bbox": _bbox(s), "ways": s.way_ids,
            "lines": [[[round(x, 6), round(y, 6)] for x, y in line] for line in s.lines],
        })
    classes = Counter(r["class"] for r in rows)
    report.append("Classes: " + ", ".join(f"{c} {n}" for c, n in classes.most_common()))

    paths.interim.mkdir(parents=True, exist_ok=True)
    target = paths.interim / "streets.json"
    target.write_text(json.dumps({
        "region": region.code, "osm_timestamp": timestamp, "ways": len(ways), "outside": outside,
        "levels": {lv.field: areas.names(lv.field) for lv in region.levels},
        "checks": {"namesake_is_street": sorted(set(self_refs))},
        "streets": rows,
    }, ensure_ascii=False), encoding="utf-8")
    report.append(f"Interim: {target} ({target.stat().st_size / 1e6:.1f} MB)")
    return report
