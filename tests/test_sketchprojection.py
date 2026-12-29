"""Screen-space projection and snapping without Qt or VTK."""

import math

import numpy as np
import pytest

from watcad import sketch as sk
from watcad.sketchprojection import SelectionWindow, SketchProjection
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


@pytest.mark.parametrize("start,end", [
    ((0, 0), (10, 10)), ((10, 10), (0, 0)), ((0, 10), (10, 0)), ((10, 0), (0, 10)),
])
def test_selection_window_only_fully_enclosed_entities_and_visible_text(start, end):
    view = SketchProjection((0, 0), (1, 0), (0, 1))
    sketch = sk.normalize({"entities": []})
    line = sk.add_line(sketch, [1, 1], [4, 5], auto=False, construction=True)
    arc = sk.add_arc(sketch, [5, 5], 2, 0, math.pi)
    circle = sk.add_circle(sketch, [5, 5], 5)
    sk.add_line(sketch, [-5, 7], [15, 7], auto=False)  # crossing only
    sk.add_line(sketch, [2, 2], [20, 20], auto=False)  # one end
    sk.add_circle(sketch, [5, 5], 5.001)              # center only
    sk.add_arc(sketch, [5, 5], 6, math.pi/4, 3*math.pi/4)  # ends in, middle out
    point = sk.point(sketch, [9, 6])
    sketch["entities"].append({"kind": "point", "id": sk.allocate(sketch),
                               "point": point[1], "construction": True})
    labels = [(51, (2, 2, 4, 7)), (52, (2, -1, 8, 3))]
    box = SelectionWindow(start, view, sk.materialize(sketch), labels, [sk.ORIGIN], False)
    box.move(end)
    assert box.selection == [line, arc, circle, point, ("c", 51)]


@pytest.mark.parametrize("start,end", [(0., math.tau), (5.5, 7.8), (1.15, 1.16), (-2.8, 1.2)])
def test_selection_bounds_on_tilted_circle_and_seam_crossing_arc(start, end):
    view = SketchProjection((54, 84), (6, -2), (3, 4))
    curve = dict(id=12, kind="circle" if end == math.tau else "arc", center=(2., -4.),
                 radius=16., start=start, end=end)
    points = sk.samples(curve, 30000) @ view.matrix.T + view.origin
    bounds = view.curve_bounds(curve)
    assert bounds == pytest.approx((*points.min(axis=0), *points.max(axis=0)), abs=1.e-6)
    box = SelectionWindow(bounds[:2], view, [curve], [], [], False)
    box.move(bounds[2:])
    assert box.selection == [("e", 12)]
    box.move((bounds[2] - .0001, bounds[3]))
    assert box.selection == []


def test_selection_window_toggle_uses_initial_order_without_accumulating_moves():
    view = SketchProjection((0, 0), (1, 0), (0, 1))
    sketch = sk.normalize({"entities": []})
    first = sk.add_circle(sketch, [4, 4], 2)
    second = sk.add_circle(sketch, [8, 8], 2)
    previous = [sk.V_AXIS, second, sk.ORIGIN]
    box = SelectionWindow((0, 0), view, sk.materialize(sketch), [], previous, True)
    for end in ((15, 15), (12, 11)):
        box.move(end)
        assert box.selection == [sk.V_AXIS, sk.ORIGIN, first]
    box.move((7, 7))
    assert box.selection == [*previous, first]
    box.move((2, 2))
    assert box.selection == previous == [sk.V_AXIS, second, sk.ORIGIN]


def test_window_delete_removes_dependencies_and_one_undo_restores_everything():
    sketch = sk.normalize({"entities": []})
    a = sk.add_line(sketch, [2, 2], [5, 2])
    b = sk.add_line(sketch, [30, 6], [35, 6])
    free = sk.add_circle(sketch, [7, 7], 1)
    sk.add_constraint(sketch, "radius", [free], 1)
    dim = sk.add_constraint(sketch, "length", [b], 5)
    session = sk.SketchSession(sketch)
    before = session.sketch
    view = SketchProjection((0, 0), (1, 0), (0, 1))
    box = SelectionWindow((0, 0), view, sk.materialize(before), [(dim["id"], (3, 3, 8, 6))], [], False)
    box.move((10, 10))
    assert box.selection == [a, free, ("c", dim["id"])]
    session.commit(sk.remove_elements(before, box.selection))
    assert [e["id"] for e in session.sketch["entities"]] == [b[1]]
    assert [c["kind"] for c in session.sketch["constraints"]] == ["horizontal"]
    session.undo()
    assert session.sketch == before
    session.redo()
    assert [e["id"] for e in session.sketch["entities"]] == [b[1]]
