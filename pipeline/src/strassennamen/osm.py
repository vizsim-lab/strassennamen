"""Reading OSM data: prefilter with osmium-tool (when installed), then ways and boundaries with
pyosmium."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import osmium

QID = re.compile(r"^Q[1-9]\d*$")


@dataclass
class Way:
    id: int
    name: str
    cls: str
    nodes: list[int]
    coords: list[tuple[float, float]]
    etymology: list[str] = field(default_factory=list)
    wikidata: str | None = None


@dataclass
class Boundary:
    id: int
    name: str
    admin_level: int
    polygons: list[list[list[tuple[float, float]]]]  # per polygon: outer ring, then holes


def parse_qids(value: str | None) -> list[str]:
    """`name:etymology:wikidata` may hold several ids: "Q1;Q2"."""
    if not value:
        return []
    return [t for t in (s.strip() for s in value.split(";")) if QID.match(t)]


def prefilter(pbf: Path, target: Path) -> Path:
    """Keep only ways, squares and administrative boundaries (with their nodes). Without
    osmium-tool, or for OPL test files, the input itself is returned."""
    if not shutil.which("osmium") or pbf.suffix == ".opl":
        return pbf
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["osmium", "tags-filter", str(pbf), "w/highway", "w/place=square",
         "r/boundary=administrative", "-o", str(target), "--overwrite"],
        check=True,
    )
    return target


def data_timestamp(path: Path) -> str | None:
    """Timestamp of the data from the file header (Geofabrik: osmosis_replication_timestamp)."""
    try:
        return osmium.FileProcessor(str(path)).header.get("osmosis_replication_timestamp") or None
    except RuntimeError:
        return None


def way_class(tags: osmium.osm.TagList, classes: dict[tuple[str, str], str]) -> str | None:
    if tags.get("area") == "yes" and tags.get("highway") == "pedestrian":
        return "square"
    for key in ("highway", "place"):
        value = tags.get(key)
        if value and (key, value) in classes:
            return classes[(key, value)]
    return None


def read_ways(path: Path, classes: dict[tuple[str, str], str]) -> list[Way]:
    ways: list[Way] = []
    fp = (
        osmium.FileProcessor(str(path))
        .with_locations()
        .with_filter(osmium.filter.EntityFilter(osmium.osm.WAY))
        .with_filter(osmium.filter.KeyFilter("name"))
    )
    for w in fp:
        cls = way_class(w.tags, classes)
        name = (w.tags.get("name") or "").strip()
        if not cls or not name:
            continue
        coords = [(n.lon, n.lat) for n in w.nodes if n.location.valid()]
        if len(coords) < 2:
            continue
        wd = w.tags.get("wikidata")
        ways.append(Way(
            id=w.id,
            name=name,
            cls=cls,
            nodes=[n.ref for n in w.nodes],
            coords=coords,
            etymology=parse_qids(w.tags.get("name:etymology:wikidata")),
            wikidata=wd if wd and QID.match(wd) else None,
        ))
    return ways


def read_boundaries(path: Path, admin_levels: set[int]) -> list[Boundary]:
    boundaries: list[Boundary] = []
    fp = (
        osmium.FileProcessor(str(path))
        .with_areas(osmium.filter.TagFilter(("boundary", "administrative")))
        .with_filter(osmium.filter.EntityFilter(osmium.osm.AREA))
    )
    for a in fp:
        if a.tags.get("boundary") != "administrative":
            continue
        try:
            level = int(a.tags.get("admin_level", ""))
        except ValueError:
            continue
        if level not in admin_levels:
            continue
        polygons = []
        for outer in a.outer_rings():
            rings = [[(n.lon, n.lat) for n in outer]]
            rings += [[(n.lon, n.lat) for n in inner] for inner in a.inner_rings(outer)]
            polygons.append(rings)
        if polygons:
            boundaries.append(Boundary(a.orig_id(), a.tags.get("name", ""), level, polygons))
    return boundaries
