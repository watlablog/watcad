"""Rebuild a plate's underside, including the arc left by a vertical round."""

from collections import Counter

import numpy as np
import pytest

from watcad.document import History, evaluate, rectangle
from watcad.dressup import candidate, resolve_targets
from watcad.rebuild import RebuildFailure, RebuildPlan

from test_rebuild_chain import add_verticals, face_points, face_roles, rounded_top


def before_bottom(axis=0, side=100, x=0, y=60):
    doc, top = rounded_top()
    face, = [f for f in top["faces"] if f["planar"]
             and abs(f["frame"]["o"][axis] - side) < 1e-6
             and abs(f["frame"]["u"][axis]) + abs(f["frame"]["v"][axis]) < 1e-6]
    second = doc.add_dress_up("EdgeFillet")
    second["targets"] = [candidate(top, second, "face", face["index"])]
    add_verticals(doc, evaluate(doc), (x, y))
    return doc, evaluate(doc)


def add_bottom(doc, before):
    face, = [f for f in before["faces"] if (f["feature"], f["role"]) == (doc.features[0]["id"], 1)]
    fourth = doc.add_dress_up("EdgeFillet")
    fourth["targets"] = [candidate(before, fourth, "face", face["index"])]
    return fourth


@pytest.mark.parametrize("axis,side,x,y", [
    (0, 100, 0, 60), (0, 0, 100, 0), (1, 60, 100, 0), (1, 0, 0, 60),
])
def test_bottom_perimeter_after_top_side_and_vertical(axis, side, x, y):
    doc, before = before_bottom(axis, side, x, y)
    history = History(doc, before)
    fourth = add_bottom(doc, before)
    targets = resolve_targets(before, fourth)
    assert Counter(e["kind"] for e in targets) == {"line": 3, "circle": 4, "arc": 1, "curve": 2}
    explicit = resolve_targets(before, {**fourth, "tangent": False})
    assert len(explicit) == 8 and sum(e["kind"] == "arc" for e in explicit) == 1
    unchanged = doc.clone()
    result = evaluate(doc)
    assert doc == unchanged
    metrics = result["metrics"]
    assert metrics["valid"] and metrics["manifold"] and metrics["solid_count"] == 1
    # Reference obtained by rounding the 19 original edges in a single solve.
    assert metrics["face_count"] == 35 and metrics["volume"] == pytest.approx(58691.66896, abs=.0001)
    assert set(before["topology_keys"]["face"]) < set(result["topology_keys"]["face"])
    assert face_roles(result, fourth) == {e["role"] for e in targets}
    assert result["rebuild_diagnostics"][fourth["id"]].related_ids == tuple(f["id"] for f in doc.features[2:])

    # Two propagated intersections and one explicitly included arc become
    # three distinct spherical patches. The fourth upright must stay sharp.
    centers = set()
    for joint in targets:
        if joint["kind"] not in ("arc", "curve"):
            continue
        u, v, _ = joint["origin"]
        center = (1 if u < 50 else 99, 1 if v < 30 else 59, 1)
        centers.add(center)
        points = face_points(result, fourth, joint)
        assert np.linalg.norm(points - center, axis=1) == pytest.approx(1, abs=1e-5)
    assert len(centers) == 3
    history.commit(doc, result)
    assert history.undo() and history.snapshot is before
    assert history.redo() and history.snapshot is result


def test_bottom_rebuild_does_not_move_prior_rounds_across_a_pocket():
    doc, rounded = before_bottom()
    support = {"feature": doc.features[0]["id"], "role": 2}
    sketch = doc.add_sketch(support, [rectangle(44, 25, 12, 10)])
    pocket = doc.add_feature("Pocket", sketch["id"], length=2.)
    before = evaluate(doc)
    assert rounded["metrics"]["volume"] - before["metrics"]["volume"] == pytest.approx(240., abs=.0001)
    history = History(doc, before)
    fourth = add_bottom(doc, before)
    with pytest.raises(RebuildFailure) as failure:
        evaluate(doc)
    assert failure.value.diagnostic.related_ids == (fourth["id"],)
    assert len(failure.value.diagnostic.attempts) == 1
    assert history.document.features[-1] == pocket
    assert history.snapshot is before and not history.undo_stack


def test_last_upright_can_round_both_ends_after_the_bottom():
    doc, before = before_bottom()
    bottom = add_bottom(doc, before)
    rounded = evaluate(doc)
    final = add_verticals(doc, rounded, (0, 0))
    edges = resolve_targets(rounded, final)
    assert Counter(e["kind"] for e in edges) == {"line": 1, "curve": 2}
    result = evaluate(doc)
    assert face_roles(result, bottom) == face_roles(rounded, bottom)
    assert face_roles(result, final) == {e["role"] for e in edges}
    assert result["metrics"]["face_count"] == 38 and result["metrics"]["valid"]
    assert result["metrics"]["volume"] == pytest.approx(58689.666, abs=.0002)


def test_arc_cannot_be_assigned_to_a_different_earlier_rail(monkeypatch):
    doc, before = before_bottom()
    fourth = add_bottom(doc, before)
    prepare = RebuildPlan.prepare

    def wrong_rail(plan, snapshot):
        item = prepare(plan, snapshot)
        if item["id"] == fourth["id"]:
            arc, = [corner for corner in item["joint_corners"] if "arc_owner" in corner]
            arc["arc_owner"] = next(e["role"] for e in item["edges"] if e["role"] not in arc["meeting"])
        return item

    monkeypatch.setattr(RebuildPlan, "prepare", wrong_rail)
    with pytest.raises(RebuildFailure) as failure:
        evaluate(doc)
    assert failure.value.diagnostic.attempts[-1].stage == "validation"
