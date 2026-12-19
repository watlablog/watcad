"""Preserve size during placement without constraining later edits."""

from copy import deepcopy

import numpy as np
import pytest

from watcad import sketch as sk
from watcad.constraintchoices import choices


@pytest.fixture
def sketch():
    return sk.normalize({"entities": []})


def test_simple_translation_does_not_swap_the_two_endpoints(sketch):
    line = sk.add_line(sketch, [2, 2], [6, 2])
    result, _ = choices(sketch, [*sk.endpoints(sketch, line), sk.V_AXIS], {"symmetry"})
    assert sk._geometry_values(result.sketch, line) == pytest.approx([-2, 2, 2, 2])


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("start,end", [([40, 2], [44, 2]), ([40, 2], [44, 5]), ([40, 2], [40, 6])])
def test_endpoint_symmetry_keeps_length_and_freedom(sketch, start, end, reverse):
    line = sk.add_line(sketch, start, end, auto=False)
    ends = sk.endpoints(sketch, line)
    refs = [*(reversed(ends) if reverse else ends), sk.V_AXIS]
    length = sk.measure(sketch, "length", [line])
    original = deepcopy(sketch)
    preview, _ = choices(sketch, refs, {"symmetry"})
    assert sketch == original
    assert preview.dof == 2 and preview.free == [line[1]]
    assert [c["kind"] for c in preview.sketch["constraints"]] == ["symmetry"]
    assert set(preview.errors) == {preview.sketch["constraints"][0]["id"]}
    assert sk.measure(preview.sketch, "length", [line]) == pytest.approx(length)
    mid = sk.midpoint(sk.curve(preview.sketch, line))
    assert mid == pytest.approx([0, (start[1] + end[1]) / 2])
    drag = sk.solve(preview.sketch, drag=(ends[1], [8, 3]))
    assert drag.success
    assert sk.measure(drag.sketch, "length", [line]) == pytest.approx(16)


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("axis_kind", ["V", "custom"])
def test_offset_rectangle_moves_as_a_whole_instead_of_growing_across_axis(sketch, reverse, axis_kind):
    bottom, right, top, left = sk.add_rectangle(sketch, [40, 2], [44, 12], auto=False)
    axis, x = sk.V_AXIS, 0
    if axis_kind == "custom":
        x = -15
        axis = sk.add_line(sketch, [x, -20], [x, 25], construction=True, auto=False)
    refs = [right, left, axis] if reverse else [left, right, axis]
    result, _ = choices(sketch, refs, {"symmetry"})
    assert sk._geometry_values(result.sketch, bottom) == pytest.approx([x-2, 2, x+2, 2])
    assert sk._geometry_values(result.sketch, top) == pytest.approx([x+2, 12, x-2, 12])
    assert sk._geometry_values(result.sketch, axis) == pytest.approx(sk._geometry_values(sketch, axis))
    assert result.dof == sk.solve(result.sketch).dof
    centered, _ = choices(result.sketch, [top, bottom, sk.H_AXIS], {"symmetry"})
    assert sk._geometry_values(centered.sketch, bottom) == pytest.approx([x-2, -5, x+2, -5])


@pytest.mark.parametrize("kind,x", [("symmetry", -20), ("coincident", 20)])
def test_moving_an_endpoint_carries_the_independent_second_line(sketch, kind, x):
    first = sk.add_line(sketch, [20, 2], [24, 2])
    second = sk.add_line(sketch, [80, 2], [84, 2])
    refs = [sk.endpoints(sketch, line)[0] for line in (first, second)]
    if kind == "symmetry":
        refs.append(sk.V_AXIS)
    result, _ = choices(sketch, refs, {kind})
    assert sk._geometry_values(result.sketch, first) == pytest.approx([20, 2, 24, 2])
    assert sk._geometry_values(result.sketch, second) == pytest.approx([x, 2, x+4, 2])


@pytest.mark.parametrize("kind", ["horizontal", "vertical"])
def test_orientation_rotates_a_free_line_about_its_midpoint(sketch, kind):
    line = sk.add_line(sketch, [10, 1], [14, 4], auto=False)
    result, _ = choices(sketch, [line], {kind})
    assert sk.measure(result.sketch, "length", [line]) == pytest.approx(5)
    assert sk.midpoint(sk.curve(result.sketch, line)) == pytest.approx([12, 2.5])
    assert result.dof == 3


@pytest.mark.parametrize("target_x,expected", [(2, 4), (12, 12)])
def test_fixed_end_rotates_when_possible_and_extends_only_if_necessary(sketch, target_x, expected):
    line = sk.add_line(sketch, [0, 12], [4, 12], auto=False)
    target = sk.add_line(sketch, [target_x, 1], [target_x, 22], auto=False)
    start, end = sk.endpoints(sketch, line)
    sk.add_constraint(sketch, "fix", [start])
    sk.add_constraint(sketch, "fix", [target])
    result, _ = choices(sketch, [target, end], {"coincident"})
    assert sk.position(result.sketch, start) == pytest.approx([0, 12], abs=sk.DIST_TOL)
    assert sk.position(result.sketch, end)[0] == pytest.approx(target_x)
    assert sk.measure(result.sketch, "length", [line]) == pytest.approx(expected)
    assert result.dof == 1


def test_matching_different_whole_lines_keeps_the_size_of_the_first(sketch):
    a = sk.add_line(sketch, [8, 3], [8, 10], auto=False)
    b = sk.add_line(sketch, [-5, 4], [-5, 6], auto=False)
    for first, second in ((a, b), (b, a)):
        result, _ = choices(sketch, [first, second, sk.V_AXIS], {"symmetry"})
        p = np.array(sk.curve(sketch, first)["points"])
        assert np.allclose(sk.curve(result.sketch, first)["points"], p)
        assert np.allclose(sk.curve(result.sketch, second)["points"], p * [-1, 1])
