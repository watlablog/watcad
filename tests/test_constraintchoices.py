"""Geometric constraint checkboxes against real sketch solves, without Qt."""

from copy import deepcopy
from itertools import permutations
import math

import numpy as np
import pytest

from watcad import external
from watcad import sketch as sk
from watcad.constraintchoices import applicable, choices, matches


@pytest.fixture
def sketch():
    return sk.normalize({"entities": []})


def test_applicable_depends_on_count_type_and_distinct_elements(sketch):
    line = sk.add_line(sketch, [1, 2], [13, 6], auto=False)
    point = sk.endpoints(sketch, line)[0]
    circle = sk.add_circle(sketch, [8, 15], 3)
    assert not applicable(sketch, [])
    assert not applicable(sketch, [line, line])
    assert not applicable(sketch, [sk.ORIGIN, sk.H_AXIS])
    assert applicable(sketch, [line]) == {"fix", "horizontal", "vertical"}
    assert applicable(sketch, [point]) == applicable(sketch, [circle]) == {"fix"}
    assert applicable(sketch, [point, circle]) == {"coincident"}
    assert applicable(sketch, [circle, line]) == applicable(sketch, [line, circle]) == {"tangent"}
    with pytest.raises(sk.SketchError, match="not available"):
        choices(sketch, [circle], {"horizontal"})


@pytest.mark.parametrize("direction,index", [("horizontal", 1), ("vertical", 0)])
def test_direction_and_fix_are_exclusive_and_can_be_unchecked(sketch, direction, index):
    line = sk.add_line(sketch, [1, 2], [13, 6], auto=False)
    original = deepcopy(sketch)
    free, enabled = choices(sketch, [line], set())
    assert free.dof == 4 and enabled == {"horizontal", "vertical", "fix"}
    aligned, enabled = choices(sketch, [line], {direction})
    a, b = sk.curve(aligned.sketch, line)["points"]
    assert a[index] == pytest.approx(b[index])
    assert aligned.dof == 3 and enabled == {direction}
    fixed, enabled = choices(sketch, [line], {"fix"})
    assert fixed.dof == 0 and enabled == {"fix"}
    released, enabled = choices(fixed.sketch, [line], set())
    assert released.dof == 4 and enabled == {"horizontal", "vertical", "fix"}
    assert sketch == original


@pytest.mark.parametrize("direction", ["parallel", "perpendicular"])
def test_direction_and_equal_share_one_edit_and_reverse_order_keeps_ids(sketch, direction):
    a = sk.add_line(sketch, [1, 2], [13, 6], auto=False)
    b = sk.add_line(sketch, [2, 10], [10, 12], auto=False)
    session = sk.SketchSession(sketch)
    preview, enabled = choices(session.sketch, [a, b], {direction})
    assert preview.dof == 7 and enabled == {direction, "equal"}
    with pytest.raises(sk.SketchError):
        choices(session.sketch, [a, b], {"parallel", "perpendicular"})
    pair, enabled = choices(session.sketch, [a, b], {direction, "equal"})
    assert pair.dof == 6 and enabled == {direction, "equal"}
    p, q = (sk.curve(pair.sketch, ref)["points"] for ref in (a, b))
    assert math.dist(*p) == pytest.approx(math.dist(*q))
    dot = abs(np.dot(np.subtract(*p), np.subtract(*q)))
    assert dot == pytest.approx(math.dist(*p)**2 if direction == "parallel" else 0, abs=1e-6)
    assert session.sketch == sketch and not session.undo_stack
    session.commit(pair.sketch, pair)
    again, _ = choices(session.sketch, [b, a], {direction, "equal"})
    assert again.sketch["constraints"] == pair.sketch["constraints"]
    one, _ = choices(session.sketch, [b, a], {"equal"})
    assert one.dof == 7
    assert one.sketch["constraints"] == [c for c in pair.sketch["constraints"] if c["kind"] == "equal"]
    session.undo()
    assert session.sketch == sketch
    session.redo()
    assert session.sketch == pair.sketch


def test_round_relations_disable_conflicting_and_implied_choices(sketch):
    a = sk.add_circle(sketch, [2, 3], 2)
    b = sk.add_circle(sketch, [10, 7], 3)
    assert applicable(sketch, [a, b]) == {"coincident", "concentric", "equal", "tangent"}
    tangent, enabled = choices(sketch, [a, b], {"tangent"})
    assert tangent.dof == 5 and enabled == {"tangent", "equal"}
    pair, enabled = choices(sketch, [a, b], {"concentric", "equal"})
    assert pair.dof == 3 and enabled == {"concentric", "equal"}
    identical, enabled = choices(sketch, [a, b], {"coincident"})
    assert identical.dof == pair.dof and enabled == {"coincident"}


def test_solver_uses_explicit_symmetry_axis(sketch):
    a, b = sk.point(sketch, [4, 3]), sk.point(sketch, [5, -2])
    refs = [a, b, sk.H_AXIS]
    assert applicable(sketch, refs) == {"symmetry"}
    assert not applicable(sketch, [a, sk.H_AXIS, b])
    preview, enabled = choices(sketch, refs, {"symmetry"})
    assert preview.dof == 2 and enabled == {"symmetry"}
    assert sk.position(preview.sketch, a) == pytest.approx(sk.position(preview.sketch, b)*[1, -1])
    relation, = preview.sketch["constraints"]
    assert matches(relation, [b, a, sk.H_AXIS])
    assert not matches(relation, [b, sk.H_AXIS, a])
    assert not matches(relation, [a, b, sk.V_AXIS])


def test_unrelated_free_geometry_does_not_enable_impossible_relations(sketch):
    line = sk.add_line(sketch, [1, 2], [13, 6], auto=False)
    for point in sk.endpoints(sketch, line):
        sk.add_constraint(sketch, "fix", [point])
    sk.add_circle(sketch, [10, 14], 2)
    preview, enabled = choices(sketch, [line], set())
    assert preview.dof == 3 and not enabled


@pytest.mark.parametrize("external_first", [False, True])
def test_isolated_3d_point_stays_fixed_and_last_relation_releases_it(sketch, external_first):
    local = sk.point(sketch, [7, 2])
    point = external.attach(sketch, {"key": None, "center": False, "isolated": True,
                                     "geometry": {"kind": "point", "points": [[5., 6.]]}})
    refs = [point, local] if external_first else [local, point]
    assert not applicable(sketch, [point])
    assert applicable(sketch, refs) == {"coincident"}
    result, enabled = choices(sketch, refs, {"coincident"})
    assert result.dof == 0 and enabled == {"coincident"}
    assert sk.position(result.sketch, local) == pytest.approx([5, 6])
    assert result.sketch["external_refs"] == sketch["external_refs"]
    removed, enabled = choices(result.sketch, refs[::-1], set())
    assert removed.dof == 2 and "external_refs" not in removed.sketch
    assert "external_refs" in sketch and not sketch["constraints"]


def test_exact_quarter_turn_does_not_collapse_a_free_line(sketch):
    a = sk.add_line(sketch, [0, 0], [10, 0], auto=False)
    b = sk.add_line(sketch, [4, 3], [4, 10], auto=False)
    assert "vertical" in choices(sketch, [a], set())[1]
    assert "horizontal" in choices(sketch, [b], set())[1]
    vertical, _ = choices(sketch, [a], {"vertical"})
    assert np.allclose(sk.curve(vertical.sketch, a)["points"], [[5, -5], [5, 5]])
    assert "parallel" in choices(sketch, [a, b], set())[1]
    assert "perpendicular" in choices(sketch, [a, sk.H_AXIS], set())[1]
    assert "perpendicular" in choices(sketch, [sk.V_AXIS, b], set())[1]


def test_symmetry_uses_third_line_even_when_another_is_construction_geometry(sketch):
    a = sk.add_line(sketch, [-30, 5], [-15, 22], auto=False)
    b = sk.add_line(sketch, [30, 5], [15, 22], auto=False)
    axis = sk.add_line(sketch, [0, 2], [0, 35], construction=True, auto=False)
    existing = {"kind": "symmetry", "refs": [a, b, axis]}
    for picks in permutations([a, b, axis]):
        refs = list(picks)
        assert matches(existing, refs) == (picks[2] == axis)
        preview, enabled = choices(sketch, refs, {"symmetry"})
        assert enabled == {"symmetry"}
        relation, = preview.sketch["constraints"]
        assert relation["refs"] == list(picks)


def test_symmetry_availability_follows_remaining_order_after_deselection(sketch):
    a, b = sk.point(sketch, [4, 3]), sk.point(sketch, [-5, 2])
    picks = [a, sk.H_AXIS, b, sk.V_AXIS]
    assert not applicable(sketch, picks)
    assert not choices(sketch, picks, set())[1]

    # Removing the last pick leaves a point in the axis slot.
    invalid = picks[:-1]
    assert not applicable(sketch, invalid)
    with pytest.raises(sk.SketchError, match="not available"):
        choices(sketch, invalid, {"symmetry"})

    # Removing the second pick instead makes the fourth pick the axis.
    picks.remove(sk.H_AXIS)
    assert choices(sketch, picks, set())[1] == {"symmetry"}
    preview, _ = choices(sketch, picks, {"symmetry"})
    assert preview.sketch["constraints"][-1]["refs"] == [a, b, sk.V_AXIS]
    assert sk.position(preview.sketch, a) == pytest.approx(sk.position(preview.sketch, b)*[-1, 1])
