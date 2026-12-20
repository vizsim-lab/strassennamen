"""Configuration and paths (pipeline/config/ is the single source of settings)."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

PIPELINE = Path(__file__).resolve().parents[2]
REPO = PIPELINE.parent
CONFIG_DIR = PIPELINE / "config"


@dataclass(frozen=True)
class Level:
    field: str
    title: str
    admin_level: int


@dataclass(frozen=True)
class Region:
    code: str
    name: str
    pbf: str
    boundary_admin_level: int
    boundary_name: str
    levels: tuple[Level, ...]
    min_share: float = 0.5
    gap_m: float = 50.0
    merge_m: float = 0.0
    raster_cell_m: float = 20.0


@dataclass(frozen=True)
class Paths:
    raw: Path
    interim: Path
    cache: Path
    out: Path

    @classmethod
    def for_region(cls, region: str, root: Path | None = None) -> Paths:
        """`root` replaces pipeline/ (tests); public/data/ then lives next to it."""
        pipeline = root or PIPELINE
        repo = root.parent if root else REPO
        return cls(
            raw=pipeline / "data" / "raw" / region,
            interim=pipeline / "data" / "interim" / region,
            cache=pipeline / "cache",
            out=repo / "public" / "data",
        )


@cache
def load_yaml(name: str) -> dict:
    return yaml.safe_load((CONFIG_DIR / f"{name}.yaml").read_text(encoding="utf-8"))


def load_region(code: str) -> Region:
    regions = load_yaml("regions")
    if code not in regions:
        known = ", ".join(regions)
        raise KeyError(f"region {code!r} missing in config/regions.yaml (known: {known})")
    r = regions[code]
    return Region(
        code=code,
        name=r["name"],
        pbf=r["pbf"],
        boundary_admin_level=int(r["boundary"]["admin_level"]),
        boundary_name=r["boundary"]["name"],
        levels=tuple(Level(lv["field"], lv["title"], int(lv["admin_level"])) for lv in r["levels"]),
        min_share=float(r.get("min_share", 0.5)),
        gap_m=float(r.get("gap_m", 50)),
        merge_m=float(r.get("merge_m", 0)),
        raster_cell_m=float(r.get("raster_cell_m", 20)),
    )


def way_classes() -> dict[tuple[str, str], str]:
    """(key, value) -> class, e.g. ("highway", "residential") -> "street"."""
    out: dict[tuple[str, str], str] = {}
    for key, classes in load_yaml("ways").items():
        for cls, values in classes.items():
            for value in values:
                out[(key, value)] = cls
    return out
