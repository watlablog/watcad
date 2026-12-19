"""Screen-space projection and snapping without Qt or VTK."""

import math

import numpy as np
import pytest

from watcad import sketch as sk
from watcad.sketchprojection import SketchProjection
from watcad.smartpick import SmartPick


@pytest.mark.parametrize("h,v", [((8, 0), (0, -8)), ((6, -2), (4, -3)), ((6, -2), (4, 3))])
def test_screen_round_trip_and_finite_axes(h, v):
    view = SketchProjection((140, 90), h, v)
    pixel = view.origin + 3.5*np.array(h) - 7*np.array(v)
    assert view.screen([3.5, -7]) == pytest.approx(pixel)
    assert view.unproject(tuple(pixel)) == pytest.approx([3.5, -7])
    zoomed = SketchProjection(view.origin, np.multiply(h, 3), np.multiply(v, 3))
    for i, direction in enumerate((h, v)):
        tip, label = view.axis(i)
        assert 0 < math.dist(view.origin, tip) < math.dist(view.origin, label) < 100
        assert tip == pytest.approx(zoomed.axis(i)[0])
        assert (tip-view.origin)/math.dist(tip, view.origin) == pytest.approx(
            direction / np.linalg.norm(direction))


def test_axis_labels_separate_as_the_arrows_converge():
    view = SketchProjection((120, 330), (7, 0.45), (7, -0.45))
    assert not view.edge_on
    h, v = (view.axis(i)[1] for i in (0, 1))
    assert h[1] - v[1] > 18


@pytest.mark.parametrize("angle", [-3.1, -2.9, 0, 2.9, 3.1])
def test_nearly_edge_on_blocks_input_and_grid_on_both_sides(angle):
    view = SketchProjection((100, 80), (10, 0), (0, 10*math.sin(math.radians(angle))))
    assert view.edge_on == (abs(angle) < 3)
    assert (view.unproject((105, 90)) is None) == view.edge_on
    assert bool(list(view.grid_lines(200, 160, 1))) != view.edge_on


@pytest.mark.parametrize("curve,pointer", [
    ({"kind": "line", "points": [[-8, 3], [7, 2]]}, [1, 4]),
    ({"kind": "line", "points": [[-8, 3], [7, 2]]}, [11, 2]),
    ({"kind": "circle", "center": [1, 3], "radius": 8}, [3, 6]),
    ({"kind": "arc", "center": [1, 3], "radius": 8, "start": 6., "end": 6.8}, [10, 4]),
    ({"kind": "arc", "center": [1, 3], "radius": 8, "start": 1., "end": 1.01}, [10, 4]),
])
def test_nearest_on_tilted_finite_curve_matches_dense_screen_sampling(curve, pointer):
    view = SketchProjection((100, 110), (6, 3), (5, 1))
    if curve["kind"] == "line":
        samples = np.linspace(*curve["points"], 20001)
    else:
        t = np.linspace(curve.get("start", 0), curve.get("end", math.tau), 20001)
        samples = curve["center"] + curve["radius"]*np.column_stack((np.cos(t), np.sin(t)))
    offsets = (samples-pointer) @ view.matrix.T
    closest = np.linalg.norm(offsets, axis=1).min()
    hit = view.nearest(pointer, curve, closest+.01)
    assert view.distance(pointer, hit) == pytest.approx(closest, abs=.001)
    assert view.nearest(pointer, curve, closest-.01) is None


def test_tilted_grid_keeps_perpendicular_spacing_and_stays_on_lattice():
    view = SketchProjection((320, 240), (12, 0), (10, 2))
    families = [[], []]
    for a, b, major in view.grid_lines(640, 480, 1):
        direction = (b-a)/math.dist(a, b)
        index = np.argmin(abs(view.unproject(a)-view.unproject(b)))
        coordinate = view.unproject(a)[index]
        assert coordinate == pytest.approx(round(coordinate))
        offset = (a-view.origin) @ [-direction[1], direction[0]]
        families[index].append(offset)
        if abs(offset) < 1e-6:
            assert major
    for offsets in families:
        assert len(offsets) > 5
        assert min(np.diff(sorted(offsets))) >= 10-1e-6


@pytest.mark.parametrize("pointer,grid,x", [
    ([10.2, 2.35], None, 12.08), ([10.2, 2.35], 1, 12), ([10, 2], 1, 12),
])
def test_horizontal_snap_uses_projected_foot_before_grid_rounding(pointer, grid, x):
    view = SketchProjection((0, 0), (10, 0), (8, -2))
    draft = sk.normalize({"entities": []})
    pick = SmartPick().pick(draft, pointer, 1/view.scale, "line", [[0, 0]],
                            grid=grid, projection=view)
    assert pick.kind == "horizontal"
    assert pick.xy == pytest.approx([x, 0])


def test_circle_snap_uses_pixel_distance_but_keeps_true_radius():
    view = SketchProjection((0, 0), (10, 0), (0, -1))
    draft = sk.normalize({"entities": []})
    circle = sk.add_circle(draft, [0, 0], 10)
    pointer = [6, 4]
    pick = SmartPick().pick(draft, pointer, 1/view.scale, "point", [], projection=view)
    assert pick.kind == "coincident" and pick.refs == (circle,)
    assert view.distance(pointer, pick.xy) <= 4
    assert math.hypot(*pick.xy) == pytest.approx(10)
