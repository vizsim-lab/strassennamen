"""Assign streets to the region and to its areas (district, locality …) by length."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from strassennamen.config import Region
from strassennamen.geo import Projection, Raster, bbox, pieces
from strassennamen.osm import Boundary

MAX_CELLS = 25_000_000


@dataclass
class Assignment:
    share: float                      # share of the length inside the region
    areas: dict[str, str | None]      # field -> name, e.g. {"district": "Mitte"}


class Areas:
    def __init__(self, region: Region, boundaries: list[Boundary], proj: Projection):
        self.proj = proj
        outer = [b for b in boundaries
                 if b.admin_level == region.boundary_admin_level and b.name == region.boundary_name]
        level_ids = {lv.admin_level for lv in region.levels}
        parts = [b for b in boundaries if b.admin_level in level_ids]
        source = outer or parts
        if not source:
            raise ValueError(f"no boundary for {region.name} in the data (admin_level "
                             f"{region.boundary_admin_level} or {sorted(level_ids)})")
        self.without_outer_boundary = not outer
        rings = [proj.line(r) for b in source for poly in b.polygons for r in poly]
        box = bbox(rings)

        self.inside = Raster(box, region.raster_cell_m, MAX_CELLS)
        for b in source:
            for poly in b.polygons:
                self.inside.fill([proj.line(r) for r in poly], 1)

        self.levels: dict[str, tuple[Raster, list[str]]] = {}
        for lv in region.levels:
            raster = Raster(box, region.raster_cell_m, MAX_CELLS)
            names = [""]
            for b in sorted((b for b in boundaries if b.admin_level == lv.admin_level),
                            key=lambda b: b.name):
                names.append(b.name)
                for poly in b.polygons:
                    raster.fill([proj.line(r) for r in poly], len(names) - 1)
            self.levels[lv.field] = (raster, names)

    def names(self, field: str) -> list[str]:
        return self.levels[field][1][1:]

    def assign(self, lines_xy) -> Assignment:
        total = inside = 0.0
        per_field: dict[str, dict[int, float]] = {f: defaultdict(float) for f in self.levels}
        max_piece = 2 * self.inside.cell
        for line in lines_xy:
            for (x, y), d in pieces(line, max_piece):
                total += d
                if self.inside.value(x, y):
                    inside += d
                for field, (raster, _) in self.levels.items():
                    v = raster.value(x, y)
                    if v:
                        per_field[field][v] += d
        areas: dict[str, str | None] = {}
        for field, (_, names) in self.levels.items():
            lengths = per_field[field]
            areas[field] = names[max(lengths, key=lengths.get)] if lengths else None
        return Assignment(share=inside / total if total else 0.0, areas=areas)
