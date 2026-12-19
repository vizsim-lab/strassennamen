"""OSM ways to streets: same name and a shared node, then bridge small gaps."""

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
