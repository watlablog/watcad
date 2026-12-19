"""Regression tests for isolated drag solves and continuous previews without Qt."""

from copy import deepcopy

import numpy as np
import pytest

from watcad import sketch as sk
from watcad.sketchdrag import SketchDrag, connected


class Worker:
    """Advance worker completions by hand, so motion can outrun the solver."""

    def __init__(self):
        self.job = None

    def submit(self, sketch, callback, drag=None):
        self.job = sketch, callback, drag

    def complete(self):
        sketch, callback, drag = self.job
        self.job = None
        callback(sk.solve(sketch, drag), None)


def draft():
    return sk.normalize({"entities": []})


def test_connected_uses_local_geometry_not_shared_datums_and_measurements():
    sketch = draft()
    rect = sk.add_rectangle(sketch, [0, 0], [20, 15])
    line = sk.add_line(sketch, [0, 0], [-15, -15], auto=False)
    a, b = sk.endpoints(sketch, line)
    sk.add_constraint(sketch, "coincident", [a, sk.ORIGIN])
    measure = sk.add_constraint(sketch, "distance", [b, sk.endpoints(sketch, rect[2])[0]], 30)
    measure["reference"] = True
    section = connected(sketch, [a])
    assert [e["id"] for e in section["entities"]] == [line[1]]
    assert set(section["points"]) == {a[1], b[1]}
    assert [c["kind"] for c in section["constraints"]] == ["coincident"]
    together = connected(sketch, [line, rect[0]])
    assert together["entities"] == sketch["entities"]
    assert measure not in together["constraints"]
    assert measure in SketchDrag(sketch, line, [1, 1]).moving


def test_same_external_witness_does_not_couple_independent_elements():
    sketch = draft()
    a = sk.add_line(sketch, [0, 5], [10, 5], auto=False)
    b = sk.add_line(sketch, [0, -5], [10, -5], auto=False)
    sketch["external_refs"] = {-1: {"geometry": {"kind": "line", "points": [[0, 0], [10, 0]]}}}
    for line in (a, b):
        sketch["constraints"].append({"id": sk.allocate(sketch), "kind": "parallel",
                                       "refs": [line, ("external", -1)]})
    section = connected(sketch, [a])
    assert section["external_refs"] == sketch["external_refs"]
    assert len(section["entities"]) == len(section["constraints"]) == 1


@pytest.mark.parametrize("kind", ["line", "endpoint", "circle", "arc", "point"])
def test_direct_preview_uses_absolute_displacement_and_never_changes_original(kind):
    sketch = draft()
    if kind in ("line", "endpoint"):
        ref = sk.add_line(sketch, [10, 20], [30, 50], auto=False)
        if kind == "endpoint":
            ref = sk.endpoints(sketch, ref)[0]
    elif kind == "point":
        p = sk.point(sketch, [10, 20])
        ref = ("e", sk.allocate(sketch))
        sketch["entities"].append({"id": ref[1], "kind": "point", "point": p[1]})
    elif kind == "circle":
        circle = sk.add_circle(sketch, [10, 20], 5)
        ref, = sk.endpoints(sketch, circle)
    else:
        ref = sk.add_arc(sketch, [10, 20], 5, .2, 1.2)
    original, worker = deepcopy(sketch), Worker()
    drag = SketchDrag(sketch, ref, [10, 20])
    frames = []
    for x in (15.1, 15.2, 15.3):
        targets = drag.targets([x, 20.5])
        drag.preview(worker, targets, lambda part, error: frames.append(part))
    assert worker.job is None
    assert sketch == original
    assert [next(iter(part["points"].values())) for part in frames] == [
        [15.1, 20.5], [15.2, 20.5], [15.3, 20.5]]
    if kind in ("line", "endpoint"):
        end = sk.materialize(frames[-1])[0]["points"][1]
        assert end == pytest.approx([35.3, 50.5] if kind == "line" else [30, 50])
    if kind == "arc":
        assert sk.materialize(frames[-1])[0]["radius"] == 5


def test_degenerate_free_line_is_never_committed():
    sketch = draft()
    line = sk.add_line(sketch, [5, 7], [30, 10], auto=False)
    original = deepcopy(sketch)
    drag = SketchDrag(sketch, sk.endpoints(sketch, line)[0], [5, 7])
    errors = []
    for method in (drag.preview, drag.finish):
        method(Worker(), drag.targets([30, 10]), lambda _, error: errors.append(error))
    assert all("zero length" in error for error in errors)
    assert sketch == original


def test_constrained_gesture_shows_completed_frames_then_commits_final_target():
    sketch = draft()
    sk.add_rectangle(sketch, [-30, -20], [-15, -12], dimensions=True)
    line = sk.add_line(sketch, [8, 5], [30, 5])
    handle = sk.endpoints(sketch, line)[1]
    worker, frames = Worker(), []
    drag = SketchDrag(sketch, handle, [30, 5])
    assert not drag.direct
    assert len(drag.part["entities"]) == 1

    def show(part, error):
        assert not error
        frames.append(sk.position(part, handle))

    for x in (32, 33, 34, 35):
        drag.preview(worker, drag.targets([x, 8]), show)
    worker.complete()
    assert frames[0] == pytest.approx([32, 8])
    worker.complete()
    assert np.allclose(frames, [[32, 8], [35, 8]])
    assert worker.job is None
    drag.preview(worker, drag.targets([36, 9]), show)
    drag.preview(worker, drag.targets([37, 9]), show)
    commits = []
    drag.finish(worker, drag.targets([38, 12]), lambda result, _: commits.append(result))
    worker.complete()
    assert len(worker.job[0]["entities"]) == 5  # full validation after solving the small component
    worker.complete()
    assert len(commits) == 1 and commits[0].success
    assert sk.position(commits[0].sketch, handle) == pytest.approx([38, 12])
    assert len(frames) == 2 and worker.job is None


def solve_gesture(sketch, ref, start, end):
    gesture = SketchDrag(sketch, ref, start)
    worker, results = Worker(), []
    gesture.finish(worker, gesture.targets(end), lambda result, error: results.append(result))
    while worker.job:
        worker.complete()
    [solved] = results
    assert solved.success, solved.message
    assert solved.dof == sk.solve(sketch).dof
    assert max(solved.errors.values()) < sk.DIST_TOL
    assert solved.sketch["constraints"] == sketch["constraints"]
    return solved.sketch


@pytest.mark.parametrize("both_axes", [False, True])
def test_symmetric_rectangle_projects_incompatible_drag_onto_allowed_motion(both_axes):
    s = draft()
    bottom, right, top, left = sk.add_rectangle(s, [-20, -12], [20, 12])
    sk.add_constraint(s, "symmetry", [left, right, sk.V_AXIS])
    if both_axes:
        sk.add_constraint(s, "symmetry", [bottom, top, sk.H_AXIS])
    moved = solve_gesture(s, top, [8, 12], [15, 20])
    assert np.allclose(sk.curve(moved, top)["points"], [[20, 20], [-20, 20]])
    y = -20 if both_axes else -12
    assert np.allclose(sk.curve(moved, bottom)["points"], [[-20, y], [20, y]])


@pytest.mark.parametrize("kind", ["point", "line", "circle", "arc"])
def test_symmetric_pair_moves_about_the_original_sketch_axis(kind):
    s = draft()
    axis = sk.add_line(s, [0, -25], [0, 25], construction=True)
    if kind == "point":
        right, left = sk.point(s, [10, 4]), sk.point(s, [-10, 4])
    elif kind == "line":
        right = sk.add_line(s, [10, 4], [15, 8], auto=False)
        left = sk.add_line(s, [-15, 8], [-10, 4], auto=False)
    elif kind == "circle":
        right, left = sk.add_circle(s, [10, 4], 3), sk.add_circle(s, [-10, 4], 3)
    else:
        right = sk.add_arc(s, [10, 4], 3, np.pi/2, np.pi)
        left = sk.add_arc(s, [-10, 4], 3, 0, np.pi/2)
    sk.add_constraint(s, "symmetry", [right, left, axis])
    handle = sk.endpoints(s, right)[0] if kind == "circle" else right
    moved = solve_gesture(s, handle, [10, 4], [14, 9])
    assert np.allclose(sk.curve(moved, axis)["points"], [[0, -25], [0, 25]])
    if kind == "point":
        assert sk.position(moved, right) == pytest.approx([14, 9])
        assert sk.position(moved, left) == pytest.approx([-14, 9])
    elif kind == "line":
        assert np.allclose(sk.curve(moved, right)["points"], [[14, 9], [19, 13]])
        assert np.allclose(sk.curve(moved, left)["points"], [[-19, 13], [-14, 9]])
    else:
        for ref, x in ((right, 14), (left, -14)):
            curve = sk.curve(moved, ref)
            assert curve["center"] == pytest.approx([x, 9])
            assert curve["radius"] == pytest.approx(3)


def test_symmetric_points_preserve_fixed_component_and_allow_axis_drag():
    s = draft()
    a, b = sk.point(s, [10, 4]), sk.point(s, [-10, 4])
    axis = sk.add_line(s, [0, -25], [0, 25], construction=True)
    sk.add_constraint(s, "symmetry", [a, b, axis])
    sk.add_constraint(s, "dx", [sk.ORIGIN, b], -10)
    moved = solve_gesture(s, a, [10, 4], [14, 9])
    assert sk.position(moved, a) == pytest.approx([10, 9])
    assert sk.position(moved, b) == pytest.approx([-10, 9])
    moved = solve_gesture(moved, axis, [0, 10], [2, 10])
    assert np.allclose(sk.curve(moved, axis)["points"], [[2, -25], [2, 25]])
    assert sk.position(moved, b) == pytest.approx([-10, 9])
    assert sk.position(moved, a) == pytest.approx([14, 9])


def test_drag_fixed_length_endpoint_follows_arc_and_fully_fixed_point_is_rejected():
    s = draft()
    line = sk.add_line(s, [0, 0], [6, 8])
    sk.add_constraint(s, "length", [line], 10)
    base, end = sk.endpoints(s, line)
    moved = solve_gesture(s, end, [6, 8], [10, 10])
    assert np.allclose(sk.position(moved, base), [0, 0])
    assert sk.position(moved, end) == pytest.approx([10/np.sqrt(2)] * 2)
    blocked = sk.solve(s, drag=[(base, [7, 2])])
    assert not blocked.success and blocked.sketch == s


def test_sparse_symmetric_profile_does_not_shrink_on_diagonal_drag():
    s = draft()
    bottom, right, top, left = sk.add_rectangle(s, [-30, -15], [30, 15])
    sk.add_constraint(s, "symmetry", [left, right, sk.V_AXIS])
    sk.add_constraint(s, "symmetry", [bottom, top, sk.H_AXIS])
    # More than 60 linked coordinates switches the solver to a sparse Jacobian.
    last = sk.endpoints(s, bottom)[0]
    for i in range(12):
        line = sk.add_line(s, [-30-5*i, -15], [-35-5*i, -15], auto=False)
        first, end = sk.endpoints(s, line)
        sk.add_constraint(s, "coincident", [last, first])
        sk.add_constraint(s, "horizontal", [line])
        last = end
    moved = solve_gesture(s, top, [8, 15], [12, 20])
    assert np.allclose(sk.curve(moved, top)["points"], [[30, 20], [-30, 20]], atol=1e-6, rtol=0)


def test_free_circle_rim_preview_tracks_radius_from_original_center_and_never_mutates_history():
    sketch = draft()
    circle = sk.add_circle(sketch, [4, -7], 5)
    before = deepcopy(sketch)
    worker = Worker()
    gesture = SketchDrag(sketch, circle, [9, -7])
    assert gesture.direct
    frames = []
    for xy in ([4, -4.75], [7, -3], [-8, -12]):
        gesture.preview(worker, gesture.targets(xy), lambda part, error: frames.append(part))
    assert worker.job is None and sketch == before
    assert [sk.entity(frame, circle)["radius"] for frame in frames] == pytest.approx([2.25, 5, 13])
    for frame in frames:
        assert sk.curve(frame, circle)["center"] == [4, -7]


@pytest.mark.parametrize("constrained", [False, True])
def test_circle_cannot_collapse_to_zero_radius(constrained):
    sketch = draft()
    circle = sk.add_circle(sketch, [8, 3], 4)
    if constrained:
        sk.add_constraint(sketch, "fix", sk.endpoints(sketch, circle))
    before, worker = deepcopy(sketch), Worker()
    gesture = SketchDrag(sketch, circle, [12, 3])
    outcomes = []
    for method in (gesture.preview, gesture.finish):
        method(worker, gesture.targets([8, 3]), lambda result, error: outcomes.append((result, error)))
        while worker.job:
            worker.complete()
    assert all(error or not result.success for result, error in outcomes)
    assert sketch == before


@pytest.mark.parametrize("kind", ["diameter", "radius", "center", "fix"])
def test_circle_drag_respects_each_constrained_freedom(kind):
    sketch = draft()
    circle = sk.add_circle(sketch, [12, 8], 8)
    center, = sk.endpoints(sketch, circle)
    if kind in ("diameter", "radius"):
        sk.add_constraint(sketch, kind, [circle], 16 if kind == "diameter" else 8)
    else:
        sk.add_constraint(sketch, "fix", [circle if kind == "fix" else center])
    before = deepcopy(sketch)
    for handle in (center, circle):
        result = sk.solve(sketch, drag=(handle, [17, 20]))
        if handle == center and kind in ("diameter", "radius"):
            assert result.success
            assert sk._geometry_values(result.sketch, circle) == pytest.approx([17, 20, 8])
        elif handle == circle and kind == "center":
            assert result.success
            assert sk._geometry_values(result.sketch, circle) == pytest.approx([12, 8, 13])
        else:
            assert not result.success and result.sketch == before
        assert result.sketch["constraints"] == before["constraints"]
    assert sketch == before


def test_tangent_center_drag_cannot_resize_and_rim_drag_cannot_translate():
    sketch = draft()
    circle = sk.add_circle(sketch, [12, 8], 8)
    center, = sk.endpoints(sketch, circle)
    sk.add_constraint(sketch, "tangent", [circle, sk.H_AXIS])
    moved = solve_gesture(sketch, center, [12, 8], [17, 20])
    assert sk._geometry_values(moved, circle) == pytest.approx([17, 8, 8])
    blocked = sk.solve(sketch, drag=(circle, [17, 20]))
    assert not blocked.success and blocked.sketch == sketch


@pytest.mark.parametrize("relation", ["equal", "symmetry"])
def test_constrained_rim_drag_resizes_related_circle_without_extra_locks(relation):
    sketch = draft()
    right = sk.add_circle(sketch, [12, 8], 8)
    left = sk.add_circle(sketch, [-12, 8], 8)
    refs = [right, left] + ([sk.V_AXIS] if relation == "symmetry" else [])
    sk.add_constraint(sketch, relation, refs)
    resized = solve_gesture(sketch, right, [20, 8], [17, 20])
    assert sk._geometry_values(resized, right) == pytest.approx([12, 8, 13])
    assert sk._geometry_values(resized, left) == pytest.approx([-12, 8, 13])


def test_sparse_equal_circles_share_radius_during_rim_drag():
    sketch = draft()
    circles = [sk.add_circle(sketch, [i * 10, 4], 2) for i in range(22)]
    for a, b in zip(circles, circles[1:]):
        sk.add_constraint(sketch, "equal", [a, b])
    resized = solve_gesture(sketch, circles[0], [2, 4], [3, 8])
    for i, circle in enumerate(circles):
        assert sk._geometry_values(resized, circle) == pytest.approx([i * 10, 4, 5], abs=sk.DIST_TOL)
