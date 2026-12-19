from strassennamen import osm
from strassennamen.areas import Areas
from strassennamen.config import load_region, way_classes
from strassennamen.geo import Projection, Raster

from .conftest import MINI


def test_read_ways_keeps_named_streets_squares_and_paths():
    ways = {w.id: w for w in osm.read_ways(MINI, way_classes())}
    assert ways[1].name == "Berliner Straße" and ways[1].etymology == ["Q64"]
    assert ways[8].cls == "path"
    assert ways[10].cls == "square"
    assert ways[12].wikidata == "Q200"
    assert 13 not in ways  # no name
    assert 14 not in ways  # a river


def test_read_boundaries_assembles_relations():
    found = {(b.name, b.admin_level) for b in osm.read_boundaries(MINI, {4, 9, 10})}
    assert found == {("Berlin", 4), ("West", 9), ("Ost", 9), ("Westend", 10), ("Ostend", 10)}


def test_raster_fills_polygon_with_hole():
    r = Raster((0, 0, 100, 100), 1, 1_000_000)
    outer = [(0, 0), (100, 0), (100, 100), (0, 100)]
    hole = [(40, 40), (60, 40), (60, 60), (40, 60)]
    r.fill([outer, hole], 7)
    assert r.value(10, 10) == 7
    assert r.value(50, 50) == 0
    assert r.value(150, 50) == 0


def test_assign_by_length_and_share_inside():
    region = load_region("berlin")
    proj = Projection(52.55)
    areas = Areas(region, osm.read_boundaries(MINI, {4, 9, 10}), proj)
    west = areas.assign([proj.line([(13.32, 52.52), (13.34, 52.52)])])
    assert west.share == 1.0
    assert west.areas == {"district": "West", "locality": "Westend"}
    mostly_east = areas.assign([proj.line([(13.39, 52.55), (13.45, 52.55)])])
    assert mostly_east.areas["district"] == "Ost"
    outside = areas.assign([proj.line([(13.305, 52.55), (13.20, 52.55)])])
    assert outside.share < 0.1
