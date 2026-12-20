"""OSM ways to streets: same name and a shared node, then bridge small gaps (`gap_m`). After the
streets are assigned to areas, pieces of one street that are further apart (interrupted by a
square, a junction, a gap in the OSM data) are joined when they have the same name and lie in the
same area of the finest level, at most `merge_m` apart (`join_pieces`, `merge`)."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from strassennamen.geo import Projection, densify, length
from strassennamen.osm import Way

CLASS_RANK = {"street": 0, "square": 1, "path": 2}


@dataclass
class Street:
    id: str
    name: str
    way_ids: list[int]
    lines: list[list[tuple[float, float]]]
    cls: str
    etymology: list[str]
    wikidata: list[str]
    length: float
    xy: list[list[tuple[float, float]]] = field(repr=False, default_factory=list)


class _DisjointSet:
    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, a: int) -> int:
        while self.parent[a] != a:
            self.parent[a] = self.parent[self.parent[a]]
            a = self.parent[a]
        return a

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def build_streets(ways: list[Way], gap_m: float, proj: Projection) -> list[Street]:
    sets = _DisjointSet(len(ways))
    xy = [proj.line(w.coords) for w in ways]
    by_name: dict[str, list[int]] = defaultdict(list)
    for i, w in enumerate(ways):
        by_name[w.name].append(i)

    for idx in by_name.values():
        if len(idx) < 2:
            continue
        first_way: dict[int, int] = {}
        for i in idx:
            for node in ways[i].nodes:
                j = first_way.setdefault(node, i)
                if j != i:
                    sets.union(i, j)
        if gap_m > 0:
            _bridge_gaps(idx, xy, gap_m, sets)

    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(len(ways)):
        groups[sets.find(i)].append(i)

    streets = []
    for idx in groups.values():
        parts = [ways[i] for i in idx]
        etymology = Counter(q for w in parts for q in w.etymology)
        streets.append(Street(
            id=f"w{min(w.id for w in parts)}",
            name=parts[0].name,
            way_ids=sorted(w.id for w in parts),
            lines=[w.coords for w in parts],
            cls=min((w.cls for w in parts), key=lambda c: CLASS_RANK.get(c, 9)),
            etymology=[q for q, _ in etymology.most_common()],
            wikidata=sorted({w.wikidata for w in parts if w.wikidata}),
            length=sum(length(xy[i]) for i in idx),
            xy=[xy[i] for i in idx],
        ))
    streets.sort(key=lambda s: (s.name, s.id))
    return streets


def _bridge_gaps(idx: list[int], xy: list, gap: float, sets: _DisjointSet) -> None:
    """Join parts with the same name that come within `gap` metres (grid with cell size = gap)."""
    grid: dict[tuple[int, int], list[tuple[float, float, int]]] = defaultdict(list)
    for i in idx:
        for x, y in densify(xy[i], gap / 2):
            grid[(int(x // gap), int(y // gap))].append((x, y, i))
    for (cx, cy), points in grid.items():
        near = [p for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                for p in grid.get((cx + dx, cy + dy), ())]
        for x, y, i in points:
            for x2, y2, j in near:
                if j != i and sets.find(i) != sets.find(j) and math.hypot(x - x2, y - y2) <= gap:
                    sets.union(i, j)


def _is_path(street: Street) -> bool:
    return street.cls == "path"


def join_pieces(streets: list[Street], area_of: list[str | None], merge_m: float
                ) -> list[list[int]]:
    """Groups of indices into `streets` that form one street: same name, both paths or both not,
    same area (`area_of`, the finest level), at most `merge_m` apart. Every index appears in
    exactly one group; streets without an area stay alone."""
    sets = _DisjointSet(len(streets))
    groups: dict[tuple[str, bool, str], list[int]] = defaultdict(list)
    if merge_m > 0:
        for i, (s, area) in enumerate(zip(streets, area_of, strict=True)):
            if area is not None:
                groups[(s.name, _is_path(s), area)].append(i)
    for idx in groups.values():
        if len(idx) > 1:
            _join_near(idx, streets, merge_m, sets)
    out: dict[int, list[int]] = defaultdict(list)
    for i in range(len(streets)):
        out[sets.find(i)].append(i)
    return sorted(out.values())


def _join_near(idx: list[int], streets: list[Street], dist: float, sets: _DisjointSet) -> None:
    """Union the streets in `idx` whose lines come within `dist` metres (points every 50 m at
    most, on each line separately, in a grid with cell size = dist)."""
    step = min(dist / 2, 50.0)
    grid: dict[tuple[int, int], list[tuple[float, float, int]]] = defaultdict(list)
    for i in idx:
        for line in streets[i].xy:
            for x, y in densify(line, step):
                grid[(int(x // dist), int(y // dist))].append((x, y, i))
    for (cx, cy), points in grid.items():
        near = [p for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                for p in grid.get((cx + dx, cy + dy), ())]
        for x, y, i in points:
            for x2, y2, j in near:
                if j != i and sets.find(i) != sets.find(j) and math.hypot(x - x2, y - y2) <= dist:
                    sets.union(i, j)


def merge(parts: list[Street]) -> Street:
    """One street from several pieces; the namesakes of the longest piece come first."""
    if len(parts) == 1:
        return parts[0]
    parts = sorted(parts, key=lambda s: -s.length)
    return Street(
        id=f"w{min(w for s in parts for w in s.way_ids)}",
        name=parts[0].name,
        way_ids=sorted(w for s in parts for w in s.way_ids),
        lines=[line for s in parts for line in s.lines],
        cls=min((s.cls for s in parts), key=lambda c: CLASS_RANK.get(c, 9)),
        etymology=list(dict.fromkeys(q for s in parts for q in s.etymology)),
        wikidata=sorted({q for s in parts for q in s.wikidata}),
        length=sum(s.length for s in parts),
        xy=[line for s in parts for line in s.xy],
    )
