"""Selection order guides initial placement while preserving remaining freedoms."""

from copy import deepcopy

import numpy as np
import pytest

from watcad import sketch as sk
from watcad.constraintchoices import choices
from watcad.sketchpriority import solve_selected


@pytest.fixture
def sketch():
    return sk.normalize({"entities": []})


def assert_unchanged(before, after, ref):
    np.testing.assert_allclose(sk._geometry_values(after, ref), sk._geometry_values(before, ref),
                               rtol=0, atol=sk.DIST_TOL)


@pytest.mark.parametrize("reverse", [False, True])
def test_coincident_points_use_first_pick_then_remain_draggable_and_undoable(sketch, reverse):
    refs = [sk.point(sketch, [-4, 3]), sk.point(sketch, [10, 7])]
    if reverse:
        refs.reverse()
    session = sk.SketchSession(sketch)
    preview, _ = choices(session.sketch, refs, {"coincident"})
    assert session.sketch == sketch and not session.undo_stack
    assert preview.dof == 2
    assert [c["kind"] for c in preview.sketch["constraints"]] == ["coincident"]
    for ref in refs:
        assert sk.position(preview.sketch, ref) == pytest.approx(sk.position(sketch, refs[0]))

    session.commit(preview.sketch, preview)
    moved = sk.solve(session.sketch, drag=(refs[1], [20, 30]))
    assert moved.success
    for ref in refs:
        assert sk.position(moved.sketch, ref) == pytest.approx([20, 30])
    session.undo()
    assert session.sketch == sketch
    session.redo()
    assert session.sketch == preview.sketch


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("pair,wanted", [
    ("point line", {"coincident"}),
    ("point circle", {"coincident"}),
    ("line other_line", {"coincident"}),
    ("line other_line", {"parallel"}),
    ("line other_line", {"perpendicular"}),
    ("line other_line", {"equal"}),
    ("line other_line", {"parallel", "equal"}),
    ("line other_line", {"perpendicular", "equal"}),
    ("line circle", {"tangent"}),
    ("circle other_circle", {"coincident"}),
    ("circle other_circle", {"concentric"}),
    ("circle other_circle", {"equal"}),
    ("circle other_circle", {"concentric", "equal"}),
    ("circle other_circle", {"tangent"}),
    ("circle arc", {"equal"}),
], ids=lambda v: "+".join(sorted(v)) if isinstance(v, set) else v.replace(" ", "-"))
def test_free_pair_preserves_only_the_first_pick(sketch, pair, wanted, reverse):
    create = {
        "point": lambda: sk.point(sketch, [2, 11]),
        "line": lambda: sk.add_line(sketch, [2, 3], [14, 7], auto=False),
        "other_line": lambda: sk.add_line(sketch, [0, 14], [9, 11], auto=False),
        "circle": lambda: sk.add_circle(sketch, [8, 15], 3),
        "other_circle": lambda: sk.add_circle(sketch, [18, 12], 4),
        "arc": lambda: sk.add_arc(sketch, [15, 9], 2, 0.2, 2.2),
    }
    refs = [create[name]() for name in pair.split()]
    if reverse:
        refs.reverse()
    original = deepcopy(sketch)
    preview, _ = choices(sketch, refs, wanted)
    assert sketch == original and preview.success
    assert_unchanged(original, preview.sketch, refs[0])
    assert {c["kind"] for c in preview.sketch["constraints"]} == wanted
    assert max(preview.errors.values()) <= sk.DIST_TOL
    assert preview.dof == sk.solve(preview.sketch).dof


@pytest.mark.parametrize("reverse", [False, True])
def test_symmetry_uses_the_first_element_and_the_third_axis_as_references(sketch, reverse):
    refs = [sk.add_circle(sketch, [10, 4], 3), sk.add_circle(sketch, [-4, 7], 5)]
    if reverse:
        refs.reverse()
    axis = sk.add_line(sketch, [2, -10], [2, 15], construction=True, auto=False)
    preview, _ = choices(sketch, [*refs, axis], {"symmetry"})
    assert_unchanged(sketch, preview.sketch, refs[0])
    assert_unchanged(sketch, preview.sketch, axis)
    source = sk.curve(sketch, refs[0])
    reflected = sk.curve(preview.sketch, refs[1])
    x, y = source["center"]
    assert reflected["center"] == pytest.approx([4 - x, y])
    assert reflected["radius"] == pytest.approx(source["radius"])
    assert preview.dof == 7


def test_permanent_fix_on_later_pick_overrides_selection_priority(sketch):
    free, fixed = sk.point(sketch, [2, 3]), sk.point(sketch, [12, 8])
    sk.add_constraint(sketch, "fix", [fixed])
    _, enabled = choices(sketch, [free, fixed], set())
    assert "coincident" in enabled
    result, _ = choices(sketch, [free, fixed], {"coincident"})
    assert result.dof == 0
    for ref in (free, fixed):
        assert sk.position(result.sketch, ref) == pytest.approx([12, 8])
    assert [c["kind"] for c in result.sketch["constraints"]] == ["fix", "coincident"]


@pytest.mark.parametrize("reverse", [False, True])
def test_arc_symmetry_keeps_source_sweep_crossing_zero(sketch, reverse):
    a = sk.add_arc(sketch, [1, 3], 4, 3., 5.)
    b = sk.add_arc(sketch, [6, 9], 1, 1., 4.)
    if reverse:
        a, b = b, a
    result, _ = choices(sketch, [a, b, sk.V_AXIS], {"symmetry"})
    assert_unchanged(sketch, result.sketch, a)
    for start, end in zip(sk.endpoints(sketch, a), reversed(sk.endpoints(result.sketch, b))):
        assert sk.position(result.sketch, end) == pytest.approx(sk.position(sketch, start) * [-1, 1])


@pytest.mark.parametrize("reverse", [False, True])
def test_point_coincident_with_finite_arc_keeps_radius_and_sweep(sketch, reverse):
    p = sk.point(sketch, [-7, -1])
    arc = sk.add_arc(sketch, [3, 0], 4, 0., np.pi/2)
    a, b = (arc, p) if reverse else (p, arc)
    result, _ = choices(sketch, [a, b], {"coincident"})
    assert_unchanged(sketch, result.sketch, a)
    assert sk._on(sk.curve(result.sketch, arc), sk.position(result.sketch, p))
    assert sk._geometry_values(result.sketch, arc)[2:] == pytest.approx([4, 0., np.pi/2])


def test_existing_dimension_on_second_takes_precedence_and_order_does_not_add_fix(sketch):
    a, b = sk.add_circle(sketch, [6, 7], 4), sk.add_circle(sketch, [2, 3], 5)
    sk.add_constraint(sketch, "diameter", [b], 10)
    result, _ = choices(sketch, [a, b], {"equal"})
    assert_unchanged(sketch, result.sketch, b)
    assert sk._geometry_values(result.sketch, a) == pytest.approx([6, 7, 5])
    assert result.dof == 4
    assert set(result.errors) == {c["id"] for c in result.sketch["constraints"]}


def test_two_partially_constrained_points_can_both_move_when_required(sketch):
    a, b = sk.point(sketch, [2, 3]), sk.point(sketch, [12, 8])
    sk.add_constraint(sketch, "dx", [sk.ORIGIN, a], 2)
    sk.add_constraint(sketch, "dy", [sk.ORIGIN, b], 8)
    preview, enabled = choices(sketch, [a, b], set())
    assert "coincident" in enabled
    result, _ = choices(preview.sketch, [a, b], {"coincident"})
    for ref in (a, b):
        assert sk.position(result.sketch, ref) == pytest.approx([2, 8])
    assert result.dof == 0


def test_new_equal_on_existing_parallel_follows_current_selection(sketch):
    a = sk.add_line(sketch, [2, 4], [12, 4], auto=False)
    b = sk.add_line(sketch, [4, 9], [6, 9], auto=False)
    previous = sk.add_constraint(sketch, "parallel", [a, b])
    result, _ = choices(sketch, [b, a], {"parallel", "equal"})
    assert result.sketch["constraints"][0] == previous
    assert_unchanged(sketch, result.sketch, b)
    assert sk._geometry_values(result.sketch, a) == pytest.approx([6, 4, 8, 4])


@pytest.mark.parametrize("kind,value", [("dx", -10), ("dy", 7), ("distance", 24),
                                        ("distance", 0), ("angle", -90), ("angle", 35)])
@pytest.mark.parametrize("reverse", [False, True])
def test_driving_dimension_keeps_first_pick(sketch, kind, value, reverse):
    if kind == "angle":
        a = sk.add_line(sketch, [1, 3], [13, 6], auto=False)
        b = sk.add_line(sketch, [7, 10], [3, 14], auto=False)
    else:
        a, b = sk.point(sketch, [-6, 2]), sk.point(sketch, [9, 5])
    if reverse:
        a, b = b, a
    dimension = sk.add_constraint(sketch, kind, [a, b], value)
    result = solve_selected(sketch, [dimension])
    assert result.success
    assert_unchanged(sketch, result.sketch, a)
    assert sk.measure(result.sketch, kind, [a, b]) == pytest.approx(value, abs=sk.DIST_TOL)
    if kind == "angle":
        assert sk.measure(result.sketch, "length", [b]) == pytest.approx(sk.measure(sketch, "length", [b]))
        assert sk.midpoint(sk.curve(result.sketch, b)) == pytest.approx(sk.midpoint(sk.curve(sketch, b)))


def test_rectangle_corner_order_respects_connected_geometry_in_a_large_sketch(sketch):
    circles = [sk.add_circle(sketch, [i * 3, 100], 1) for i in range(25)]
    a = sk.add_rectangle(sketch, [-30, -20], [-16, -5], auto=False)
    b = sk.add_rectangle(sketch, [10, 10], [30, 22], auto=False)
    first, second = sk.endpoints(sketch, a[2])[0], sk.endpoints(sketch, b[0])[0]
    for source, target in ((first, second), (second, first)):
        result, _ = choices(sketch, [source, target], {"coincident"})
        assert_unchanged(sketch, result.sketch, source)
        assert sk.position(result.sketch, target) == pytest.approx(sk.position(sketch, source))
        assert result.dof == 6 + 3 * len(circles)
        for ref in circles:
            assert_unchanged(sketch, result.sketch, ref)
