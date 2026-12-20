from strassennamen.geo import Projection
from strassennamen.osm import Way
from strassennamen.streets import build_streets, join_pieces, merge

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


def pieces(*specs):
    """Streets from (name, lon0, lon1, cls) at 52.0, one way each."""
    ways = [way(i + 1, name, [(lon0, 52.0), (lon1, 52.0)], cls=cls, etymology=[f"Q{i + 1}"])
            for i, (name, lon0, lon1, cls) in enumerate(specs)]
    return build_streets(ways, gap_m=50, proj=PROJ)


def test_pieces_in_the_same_area_join_up_to_merge_m():
    # 0.01 degrees of longitude at 52° are about 690 m
    streets = pieces(("Lindenstraße", 13.0, 13.01, "street"),
                     ("Lindenstraße", 13.02, 13.025, "street"),
                     ("Lindenstraße", 13.2, 13.21, "street"))
    groups = join_pieces(streets, ["Mitte", "Mitte", "Mitte"], merge_m=1000)
    assert groups == [[0, 1], [2]]  # the third piece is 12 km away
    assert join_pieces(streets, ["Mitte", "Mitte", "Mitte"], merge_m=500) == [[0], [1], [2]]
    assert join_pieces(streets, ["Mitte", "Wedding", "Mitte"], merge_m=1000) == [[0], [1], [2]]
    assert join_pieces(streets, [None, None, None], merge_m=1000) == [[0], [1], [2]]
    assert join_pieces(streets, ["Mitte"] * 3, merge_m=0) == [[0], [1], [2]]


def test_paths_and_streets_do_not_join():
    streets = pieces(("Uferweg", 13.0, 13.01, "street"), ("Uferweg", 13.012, 13.02, "path"))
    assert join_pieces(streets, ["Mitte", "Mitte"], merge_m=1000) == [[0], [1]]


def test_merge_keeps_all_ways_and_puts_the_longest_piece_first():
    short, long_ = pieces(("Lindenstraße", 13.0, 13.002, "path"),
                          ("Lindenstraße", 13.01, 13.03, "street"))
    s = merge([short, long_])
    assert s.id == "w1" and s.way_ids == [1, 2]
    assert s.etymology == ["Q2", "Q1"]  # the longer piece's namesake first
    assert s.cls == "street" and len(s.lines) == len(s.xy) == 2
    assert abs(s.length - (short.length + long_.length)) < 1e-6
    assert merge([short]) is short
