from strassennamen.geo import Projection
from strassennamen.osm import Way
from strassennamen.streets import build_streets

PROJ = Projection(52.5)


def way(id, name, coords, nodes=None, cls="street", etymology=()):
    return Way(id=id, name=name, cls=cls, nodes=nodes or [id * 100 + i for i in range(len(coords))],
               coords=coords, etymology=list(etymology))


def test_shared_node_joins_ways():
    a = way(7, "A-Straße", [(13.0, 52.0), (13.01, 52.0)], nodes=[1, 2])
    b = way(3, "A-Straße", [(13.01, 52.0), (13.02, 52.0)], nodes=[2, 3], etymology=["Q1"])
    [s] = build_streets([a, b], gap_m=0, proj=PROJ)
    assert s.id == "w3"
    assert s.way_ids == [3, 7]
    assert s.etymology == ["Q1"]
    assert 1300 < s.length < 1400


def test_dual_carriageway_joins_within_gap():
    north = way(1, "Allee", [(13.0, 52.0002), (13.01, 52.0002)])
    south = way(2, "Allee", [(13.0, 52.0), (13.01, 52.0)])
    assert len(build_streets([north, south], gap_m=50, proj=PROJ)) == 1
    assert len(build_streets([north, south], gap_m=10, proj=PROJ)) == 2


def test_same_name_far_apart_stays_separate():
    a = way(1, "Berliner Straße", [(13.0, 52.0), (13.01, 52.0)])
    b = way(2, "Berliner Straße", [(13.2, 52.1), (13.21, 52.1)])
    assert [s.id for s in build_streets([a, b], gap_m=50, proj=PROJ)] == ["w1", "w2"]


def test_different_names_never_join():
    a = way(1, "A-Weg", [(13.0, 52.0), (13.01, 52.0)], nodes=[1, 2])
    b = way(2, "B-Weg", [(13.01, 52.0), (13.02, 52.0)], nodes=[2, 3])
    assert len(build_streets([a, b], gap_m=50, proj=PROJ)) == 2


def test_class_of_street_wins_over_path():
    a = way(1, "Uferweg", [(13.0, 52.0), (13.01, 52.0)], nodes=[1, 2], cls="path")
    b = way(2, "Uferweg", [(13.01, 52.0), (13.011, 52.0)], nodes=[2, 3], cls="street")
    [s] = build_streets([a, b], gap_m=0, proj=PROJ)
    assert s.cls == "street"
