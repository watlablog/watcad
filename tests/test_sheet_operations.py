"""Exercise actual SMLib topology, including reused results and rejected edits."""
from math import asin, pi

import pytest

from watcad import _watcad_native as native
from watcad.shapeops import _decoded, profile


def line(a, b):
    return dict(kind="Line", points=[a, b])


def rectangle(a, b, c, d):
    return dict(kind="Fill", curves=[line(a, b), line(b, c), line(c, d), line(d, a)])


def floor(start=0, end=20):
    return rectangle([start, 0, 0], [end, 0, 0], [end, 20, 0], [start, 20, 0])


def wall(x=5, start=-6, end=14):
    return rectangle([x, 0, start], [x, 20, start], [x, 20, end], [x, 0, end])


def cylinder():
    circle = dict(kind="Circle", radius=10, frame=dict(o=[0, 0, 0], u=[1, 0, 0], v=[0, 1, 0]))
    return dict(kind="Extrude", curves=[circle], direction=[0, 0, 1], length=20)


def test_surface_join_stitches_topology_and_checks_tangency():
    join = dict(kind="Join", surfaces=[floor(), wall(20, 0, 12)])
    result = native.surface3d(join)
    assert result["area"] == pytest.approx(640)
    assert len(result["faces"]) == 2
    assert len(result["edges"]) == 7  # one shared boundary, rather than eight separate edges
    with pytest.raises(ValueError, match="tangent"):
        native.surface3d(dict(join, tangency=True))
    assert native.surface3d(dict(join, surfaces=[floor(), floor(20, 32)], tangency=True))["area"] == pytest.approx(640)


def test_surface_join_tolerance_and_connectivity():
    join = dict(kind="Join", surfaces=[floor(), floor(20.0005, 30)], tolerance=.001)
    assert len(native.surface3d(join)["edges"]) == 7
    with pytest.raises(ValueError, match="separate regions"):
        native.surface3d(dict(join, tolerance=.0001))
    disconnected = dict(join, surfaces=[floor(), floor(21, 30)])
    with pytest.raises(ValueError, match="separate regions"):
        native.surface3d(disconnected)
    assert len(native.surface3d(dict(disconnected, connectivity=False))["edges"]) == 8
    with pytest.raises(ValueError, match="positive"):
        native.surface3d(dict(join, tolerance=0))


def test_plane_split_and_preview_select_the_same_sides():
    plane = dict(kind="Plane", frame=dict(o=[5, 0, 0], u=[0, 1, 0], v=[0, 0, 1]))
    split = dict(kind="Split", target=floor(), cutter=plane)
    result = native.surface3d(split)
    assert result["area"] == pytest.approx(300)
    assert len(result["regions"]) == 2
    for region in result["regions"]:
        assert region["mesh"]["triangles"]
        assert (region["point"][0] > 5) == region["selected"]
        chosen = native.surface3d(dict(split, keep=[region["point"]]))
        assert chosen["area"] == pytest.approx(region["area"])
    assert native.surface3d(dict(split, other=True))["area"] == pytest.approx(100)
    both = native.surface3d(dict(split, both=True))
    assert both["area"] == pytest.approx(400)
    assert len(both["faces"]) == 2
    assert len(both["edges"]) == 7
    with pytest.raises(ValueError, match="inside"):
        native.surface3d(dict(split, keep=[[5, 10, 0]]))
    with pytest.raises(ValueError, match="inside"):
        native.surface3d(dict(split, remove=[[5, 10, 20]]))


def test_splitting_at_on_surface_curves_and_no_cut():
    split = dict(kind="Split", target=floor(), cutter=dict(kind="Curves", curves=[line([3, 0, 0], [3, 20, 0])]))
    assert native.surface3d(split)["area"] == pytest.approx(340)
    with pytest.raises(ValueError, match="Projection"):
        native.surface3d(dict(split, cutter=dict(kind="Curves", curves=[line([3, 0, 1], [3, 20, 1])])))
    with pytest.raises(ValueError, match="does not divide"):
        native.surface3d(dict(split, cutter=dict(kind="Curves", curves=[line([3, 0, 0], [3, 8, 0])])))
    assert native.surface3d(split["target"])["area"] == pytest.approx(400)


@pytest.mark.parametrize("dx,dy", [(0, 1), (1, 0)])  # second case crosses the periodic seam
def test_project_rectangle_then_split_only_one_side_of_a_cylinder(dx, dy):
    body = cylinder()
    rectangle_to_project = rectangle([-3*dy, -3*dx, 5], [3*dy, 3*dx, 5],
                                     [3*dy, 3*dx, 15], [-3*dy, -3*dx, 15])
    front = []
    for edge in rectangle_to_project["curves"]:
        both_sides = native.wire_project(edge, body, [dx, dy, 0])
        for raw in both_sides:
            x, y, _ = raw["points"][len(raw["points"]) // 2]
            if x*dx+y*dy > 0:
                front.append(profile(_decoded(raw)))
    opening = [10*dx, 10*dy, 10]
    spec = dict(kind="Split", target=body, cutter=dict(kind="Curves", curves=front), remove=[opening])
    result = native.surface3d(spec)
    removed = 10 * (2 * 10 * asin(3/10))
    assert len(result["regions"]) == 2
    assert result["area"] == pytest.approx(400*pi-removed)
    assert native.surface_sample(spec, point=opening)["point"] != pytest.approx(opening)
    far_wall = [-10*dx, -10*dy, 10]
    sample = native.surface_sample(spec, point=far_wall)
    assert sample["point"] == pytest.approx(far_wall)
    assert native.surface3d(body)["area"] == pytest.approx(400*pi)


def test_trim_two_surfaces_other_sides_and_reuse():
    trim = dict(kind="Trim", target=floor(), cutter=wall())
    result = native.surface3d(trim)
    assert len(result["faces"]) == 2
    assert len(result["edges"]) == 7
    assert result["area"] == pytest.approx(300+280)
    assert native.surface3d(dict(trim, other=True))["area"] == pytest.approx(100+280)
    assert native.surface3d(dict(trim, other2=True))["area"] == pytest.approx(300+120)
    assert native.surface3d(dict(trim, keep=[[2, 5, 0], [5, 15, -1]]))["area"] == pytest.approx(100+120)
    assert {r["source"] for r in result["regions"]} == {0, 1}
    assert len(result["regions"]) == 4
    assert sum(r["area"] for r in result["regions"] if r["selected"]) == pytest.approx(result["area"])
    face = dict(kind="Extract", source=trim, face=0)
    assert native.surface3d(face)["area"] == pytest.approx(result["faces"][0]["area"])
