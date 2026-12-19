"""Pipeline commands: `uv run strassennamen fetch|build|site --region berlin`."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from strassennamen import build as build_step
from strassennamen import check, download, site
from strassennamen.config import Paths, load_region

app = typer.Typer(add_completion=False, no_args_is_help=True)
RegionOption = Annotated[str, typer.Option("--region", "-r", help="code from config/regions.yaml")]


def _pbf(region: str, paths: Paths) -> Path:
    return paths.raw / f"{region}-latest.osm.pbf"


@app.command()
def fetch(region: RegionOption = "berlin") -> None:
    """Download the raw data (Geofabrik extract) if it has changed."""
    r = load_region(region)
    _, message = download.fetch(r.pbf, _pbf(region, Paths.for_region(region)))
    print(message)


@app.command()
def build(
    region: RegionOption = "berlin",
    pbf: Annotated[
        Path | None, typer.Option(help="OSM file instead of the downloaded extract")
    ] = None,
    offline: Annotated[
        bool, typer.Option(help="do not query Wikidata, use the cache only")
    ] = False,
) -> None:
    """OSM -> streets with areas and namesakes (data/interim/<region>/streets.json)."""
    r = load_region(region)
    paths = Paths.for_region(region)
    for line in build_step.build(r, paths, pbf or _pbf(region, paths), offline=offline):
        print(line)


@app.command(name="site")
def site_command(
    region: RegionOption = "berlin",
    previous: Annotated[
        Path | None, typer.Option(help="published state (folder or .tar.gz)")
    ] = None,
    tiles: Annotated[bool, typer.Option(help="build vector tiles (manby)")] = True,
) -> None:
    """Interim -> public/data/ (tiles, names.json, stats.json, manifest.json)."""
    r = load_region(region)
    figures, report = site.write(r, Paths.for_region(region), tiles=tiles)
    ok, messages = check.compare(figures, site.previous_stats(previous, region))
    for line in report + messages:
        print(line)
    if not ok:
        raise typer.Exit(2)


if __name__ == "__main__":
    app()
