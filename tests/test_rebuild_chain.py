"""Further vertical fillets can reach corners of the same earlier top round."""

import numpy as np
import pytest

from watcad.dependencies import Deletion
from watcad.document import History, evaluate, sample_document
from watcad.dressup import candidate, resolve_targets
from watcad.rebuild import RebuildFailure


def rounded_top():
    doc = sample_document()
    base = evaluate(doc)
    top, = [f for f in base["faces"] if (f["feature"], f["role"]) == (doc.features[0]["id"], 2)]
    feature = doc.add_dress_up("EdgeFillet")
    feature["targets"] = [candidate(base, feature, "face", top["index"])]
    return doc, evaluate(doc)


def add_verticals(doc, before, *corners):
    feature = doc.add_dress_up("EdgeFillet")
    for x, y in corners:
        index, = [i for i, ref in enumerate(before["boundary_refs"])
                  if ref and ref["kind"] == "line"
                  and all(abs(p[0] - x) < 1e-6 and abs(p[1] - y) < 1e-6 for p in ref["points"])]
        feature["targets"].append(candidate(before, feature, "edge", index))
    return feature


def face_roles(snapshot, feature):
    return {f["role"] for f in snapshot["faces"] if f["feature"] == feature["id"]}


def face_points(result, feature, edge):
    patch, = [f for f in result["faces"] if (f["feature"], f["role"]) == (feature["id"], edge["role"])]
    mesh = result["mesh"]
    cells = np.asarray(mesh["triangle_face_ids"]) == patch["index"]
    points = np.asarray(mesh["points"])[np.unique(np.asarray(mesh["triangles"])[cells])]
    assert len(points) >= 3
    return points


def check_sphere(result, feature, joint, x, y):
    # A dropped tangent continuation would leave a mitred junction here.
    points = face_points(result, feature, joint)
    center = [x - 1 if x else 1, y - 1 if y else 1, 9]
    assert np.linalg.norm(points - center, axis=1) == pytest.approx(1, abs=1e-5)


@pytest.fixture(scope="module")
def paired():
    doc, top = rounded_top()
    add_verticals(doc, top, (100, 60), (0, 0))
    return doc, evaluate(doc)


def extend(doc, before, x, y):
    feature = add_verticals(doc, before, (x, y))
    line, joint = resolve_targets(before, feature)
    assert (line["kind"], joint["kind"]) == ("line", "curve")
    assert {fid for fid, _ in joint["key"][3]} == {doc.features[2]["id"]}
    unchanged = doc.clone()
    result = evaluate(doc)
    assert doc == unchanged
    assert result["metrics"]["valid"] and result["metrics"]["manifold"]
    assert result["metrics"]["solid_count"] == 1
    assert set(before["topology_keys"]["face"]) < set(result["topology_keys"]["face"])
    assert face_roles(result, feature) == {line["role"], joint["role"]}
    check_sphere(result, feature, joint, x, y)
    ids = tuple(f["id"] for f in doc.features[2:])
    reports = result["rebuild_diagnostics"]
    assert set(reports) == set(ids[1:])
    for step, fid in enumerate(ids[1:], 2):
        assert reports[fid].related_ids == ids[:step]
    return result


@pytest.mark.parametrize("axis,side,x,y,volume", [
    (0, 100, 0, 60, 58764.44436), (0, 0, 100, 0, 58764.44436),
    (1, 60, 100, 0, 58755.86030), (1, 0, 0, 60, 58755.86030),
])
def test_top_face_then_side_face_then_edge_8(axis, side, x, y, volume):
    doc, top = rounded_top()
    face, = [f for f in top["faces"] if f["planar"] and
             abs(f["frame"]["o"][axis] - side) < 1e-6 and
             abs(f["frame"]["u"][axis]) + abs(f["frame"]["v"][axis]) < 1e-6]
    second = doc.add_dress_up("EdgeFillet")
    second["targets"] = [candidate(top, second, "face", face["index"])]
    targets = resolve_targets(top, second)
    bottom, = [e for e in targets if abs(e["origin"][2]) < 1e-6]
    joints = [e for e in targets if e["kind"] == "curve"]
    assert len(targets) == 5 and len(joints) == 2
    before = evaluate(doc)
    assert before["metrics"]["face_count"] == 23
    # The third selection is a single straight Edge 8 on the sample. Follow
    # its position instead of baking in the kernel's current display order.
    result = extend(doc, before, x, y)
    assert result["metrics"]["face_count"] == 25
    assert result["metrics"]["volume"] == pytest.approx(volume, abs=.0001)
    assert face_roles(result, second) == {edge["role"] for edge in targets}
    # Trimmed cylinder mesh vertices can differ slightly from the exact surface.
    section = face_points(result, second, bottom)[:, [axis, 2]]
    assert np.linalg.norm(section - [side - 1 if side else 1, 1], axis=1) == pytest.approx(1, abs=2e-5)
    for joint in joints:
        u, v, _ = joint["origin"]
        check_sphere(result, second, joint, 0 if u < 50 else 100, 0 if v < 30 else 60)


def test_third_fillet_connects_to_top_across_two_earlier_verticals(paired):
    previous, before = paired
    doc = previous.clone()
    third = extend(doc, before, 0, 60)
    assert third["metrics"]["face_count"] == 24
    assert third["metrics"]["volume"] == pytest.approx(58777.1288, abs=.0001)
    fourth = extend(doc, third, 100, 0)
    assert fourth["metrics"]["face_count"] == 26
    assert fourth["metrics"]["volume"] == pytest.approx(58775.0543, abs=.0001)


def test_all_four_verticals_in_separate_features_in_another_order():
    doc, result = rounded_top()
    for x, y in ((100, 0), (0, 60), (0, 0), (100, 60)):
        result = extend(doc, result, x, y)
    assert result["metrics"]["volume"] == pytest.approx(58775.0543, abs=.0001)


def test_edit_or_delete_intermediate_vertical_without_reassigning_later_corner(paired):
    previous, before = paired
    doc = previous.clone()
    third = add_verticals(doc, before, (0, 60))
    history = History(doc, evaluate(doc))
    expected = face_roles(history.snapshot, third)
    edited = doc.clone()
    second = edited.features[-2]
    second["targets"].pop()
    history.commit(edited, evaluate(edited))
    assert len(face_roles(history.snapshot, second)) == 2
    assert face_roles(history.snapshot, third) == expected
    plan = Deletion(history.document, history.snapshot, [("feature", second["id"])])
    assert not plan.issues
    remaining = plan.draft()
    history.commit(remaining, evaluate(remaining))
    assert face_roles(history.snapshot, third) == expected
    assert not face_roles(history.snapshot, second)
    assert set(history.snapshot["rebuild_diagnostics"]) == {third["id"]}
    assert history.undo() and len(face_roles(history.snapshot, second)) == 2
    assert history.undo() and len(face_roles(history.snapshot, second)) == 4


@pytest.mark.parametrize("barrier", ["sketch", "different radius"])
def test_rebuild_extension_respects_history_and_radius(paired, barrier):
    previous, before = paired
    doc = previous.clone()
    if barrier == "sketch":
        doc.add_sketch({"plane": "XY"}, [])
    third = add_verticals(doc, before, (0, 60))
    if barrier == "different radius":
        third["radius"] = 1.005
    with pytest.raises(RebuildFailure) as error:
        evaluate(doc)
    assert error.value.diagnostic.feature_id == third["id"]
    assert len(error.value.diagnostic.attempts) == 1
