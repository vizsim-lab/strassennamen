"""Geometry without a GIS library: local projection to metres, lengths, densifying, area rasters."""

from __future__ import annotations

import math
from array import array
from collections.abc import Iterable, Sequence

Point = tuple[float, float]
Ring = Sequence[Point]


class Projection:
    """Equirectangular approximation around a reference latitude; accurate enough for a city or a
    German state."""

    def __init__(self, lat: float):
        self.kx = 111_320.0 * math.cos(math.radians(lat))
        self.ky = 110_574.0

    def xy(self, lon: float, lat: float) -> Point:
        return lon * self.kx, lat * self.ky

    def lonlat(self, x: float, y: float) -> Point:
        return x / self.kx, y / self.ky

    def line(self, coords: Iterable[Point]) -> list[Point]:
        return [self.xy(lon, lat) for lon, lat in coords]


def length(pts: Sequence[Point]) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:], strict=False))


def densify(pts: Sequence[Point], step: float) -> list[Point]:
    """Points of the line, at most `step` metres apart."""
    if not pts:
        return []
    out = [pts[0]]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:], strict=False):
        n = int(math.hypot(x1 - x0, y1 - y0) // step)
        for k in range(1, n + 1):
            t = k / (n + 1)
            out.append((x0 + t * (x1 - x0), y0 + t * (y1 - y0)))
        out.append((x1, y1))
    return out


def pieces(pts: Sequence[Point], max_length: float) -> Iterable[tuple[Point, float]]:
    """(midpoint, length) of the pieces of a line, none longer than `max_length`."""
    for (x0, y0), (x1, y1) in zip(pts, pts[1:], strict=False):
        d = math.hypot(x1 - x0, y1 - y0)
        if d == 0:
            continue
        n = max(1, math.ceil(d / max_length))
        for k in range(n):
            t = (k + 0.5) / n
            yield (x0 + t * (x1 - x0), y0 + t * (y1 - y0)), d / n


class Raster:
    """Areas as a raster of ids (0 = none). Polygons are filled row by row with the even-odd rule
    (so holes work), and "which area contains this point?" is answered in O(1)."""

    def __init__(self, box: tuple[float, float, float, float], cell: float, max_cells: int):
        x0, y0, x1, y1 = box
        cell = max(cell, math.sqrt((x1 - x0) * (y1 - y0) / max_cells))
        self.cell = cell
        self.x0, self.y0 = x0 - cell, y0 - cell
        self.width = int((x1 - self.x0) / cell) + 2
        self.height = int((y1 - self.y0) / cell) + 2
        self.values = array("H", bytes(2 * self.width * self.height))

    def fill(self, rings: Sequence[Ring], value: int) -> None:
        rows: dict[int, list[float]] = {}
        c, x0, y0 = self.cell, self.x0, self.y0
        for ring in rings:
            for (ax, ay), (bx, by) in zip(ring, list(ring[1:]) + [ring[0]], strict=False):
                if ay == by:
                    continue
                lo, hi = (ay, by) if ay < by else (by, ay)
                r0 = max(0, math.ceil((lo - y0) / c - 0.5))
                r1 = min(self.height - 1, math.ceil((hi - y0) / c - 0.5) - 1)
                for r in range(r0, r1 + 1):
                    yc = y0 + (r + 0.5) * c
                    rows.setdefault(r, []).append(ax + (yc - ay) * (bx - ax) / (by - ay))
        one = array("H", [value])
        for r, xs in rows.items():
            xs.sort()
            base = r * self.width
            for xa, xb in zip(xs[::2], xs[1::2], strict=False):
                ca = max(0, math.ceil((xa - x0) / c - 0.5))
                cb = min(self.width - 1, math.floor((xb - x0) / c - 0.5))
                if cb >= ca:
                    self.values[base + ca : base + cb + 1] = one * (cb - ca + 1)

    def value(self, x: float, y: float) -> int:
        col = int((x - self.x0) / self.cell)
        row = int((y - self.y0) / self.cell)
        if 0 <= col < self.width and 0 <= row < self.height:
            return self.values[row * self.width + col]
        return 0


def bbox(rings: Iterable[Ring]) -> tuple[float, float, float, float]:
    xs: list[float] = []
    ys: list[float] = []
    for ring in rings:
        for x, y in ring:
            xs.append(x)
            ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)
