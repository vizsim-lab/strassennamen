"""Pipeline commands: `uv run strassennamen fetch|build|site --region berlin`."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from strassennamen import build as build_step
from strassennamen import check, download, osm, site, wikidata
from strassennamen.config import PIPELINE, Paths, load_region

app = typer.Typer(add_completion=False, no_args_is_help=True)
RegionOption = Annotated[str, typer.Option("--region", "-r", help="code from config/regions.yaml")]


def _pbf(region: str, paths: Paths) -> Path:
    return paths.raw / f"{region}-latest.osm.pbf"


@app.command()
def fetch(
    region: RegionOption = "berlin",
    max_age_days: Annotated[
        int, typer.Option(help="download again only when the data are this old (0: always ask)")
    ] = 0,
    stored: Annotated[
        Path | None, typer.Option(help="stored copy of the extract, used if it is newer")
    ] = None,
) -> None:
    """Download the raw data (Geofabrik extract) if it has changed."""
    r = load_region(region)
    extract = download.ensure_extract(r.pbf, _pbf(region, Paths.for_region(region)),
                                      timestamp=osm.data_timestamp, stored=stored,
                                      max_age_days=max_age_days)
    print(extract.message)


@app.command()
def build(
    region: RegionOption = "berlin",
    pbf: Annotated[
        Path | None, typer.Option(help="OSM file instead of the downloaded extract")
    ] = None,
    offline: Annotated[
        bool, typer.Option(help="do not query Wikidata, use the cache only")
    ] = False,
    wikidata_minutes: Annotated[
        float, typer.Option(help="stop the Wikidata queries after this many minutes (0: no limit)")
    ] = 0,
    wikidata_refresh: Annotated[
        bool, typer.Option(help="fetch every Wikidata item again (e.g. after new categories)")
    ] = False,
) -> None:
    """OSM -> streets with areas and namesakes (data/interim/<region>/streets.json)."""
    r = load_region(region)
    paths = Paths.for_region(region)
    try:
        lines = build_step.build(r, paths, pbf or _pbf(region, paths), offline=offline,
                                 wikidata_minutes=wikidata_minutes or None,
                                 wikidata_refresh=wikidata_refresh)
    except wikidata.Incomplete as e:
        print(f"ERROR {e}")
        raise typer.Exit(3) from e
    for line in lines:
        print(line)


@app.command(name="merge-cache")
def merge_cache(
    files: Annotated[list[Path], typer.Argument(help="caches to merge (.jsonl or .jsonl.gz)")],
) -> None:
    """Merge Wikidata caches into pipeline/cache/wikidata.jsonl (with the cache already there)."""
    target = PIPELINE / "cache" / "wikidata.jsonl"
    cache = wikidata.merge_caches([target, *files])
    wikidata.save_cache(target, cache)
    print(f"Wikidata cache: {len(cache)} items from {len(files)} files")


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
