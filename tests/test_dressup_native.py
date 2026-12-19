"""Check the resulting SMLib solid, including both chamfer rail positions."""

import math

import numpy as np
import pytest

from watcad import _watcad_native as native
from watcad import sketch as sk
from watcad.document import PartDocument, evaluate, profile, rectangle, sample_document
from watcad.dressup import candidate, resolve_targets


def edge_at(snapshot, center):
    for i, edge in enumerate(snapshot["boundary_refs"]):
        if edge and edge["kind"] in ("line", "circle"):
            position = edge["center"] if edge["kind"] == "circle" else np.mean(edge["points"], axis=0)
            if np.allclose(position, center):
                return i
    raise AssertionError(f"No edge at {center}")


def generated(snapshot, feature):
    metrics = snapshot["metrics"]
    assert metrics["valid"] and metrics["manifold"] and metrics["solid_count"] == 1
    faces = [f for f in snapshot["faces"] if f["feature"] == feature["id"]]
    assert faces and all(f["role"] > 0 for f in faces)
    assert len({f["role"] for f in faces}) == len(faces)
    return faces


def samples(snapshot, feature):
    mesh = snapshot["mesh"]
    ids = [face["index"] for face in generated(snapshot, feature)]
    cells = np.isin(mesh["triangle_face_ids"], ids)
    return np.asarray(mesh["points"])[np.unique(np.asarray(mesh["triangles"])[cells])]


def on_edge(document, kind, center, **parameters):
    before = evaluate(document)
    feature = document.add_dress_up(kind, **parameters)
    feature["targets"] = [candidate(before, feature, "edge", edge_at(before, center))]
    return before, feature


@pytest.mark.parametrize("kind", ["EdgeFillet", "Chamfer"])
@pytest.mark.parametrize("concave", [False, True])
def test_convex_and_concave_volume(kind, concave):
    doc = PartDocument()
    sketch = doc.add_sketch({"plane": "XY"}, [profile(
        [[0, 0], [100, 0], [100, 30], [50, 30], [50, 60], [0, 60]])])
    doc.add_feature("Pad", sketch["id"])
    before, feature = on_edge(doc, kind, [50, 30, 5] if concave else [100, 0, 5])
    result = evaluate(doc)
    (new,) = generated(result, feature)
    assert new["planar"] == (kind == "Chamfer")
    area = 1 - math.pi / 4 if kind == "EdgeFillet" else .5
    difference = result["metrics"]["volume"] - before["metrics"]["volume"]
    assert difference == pytest.approx((10 if concave else -10) * area, rel=1e-6)


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("mode", ["lengths", "angle"])
@pytest.mark.parametrize("shift", [0, 30, -30])
def test_asymmetric_bevel_rails(reverse, mode, shift):
    doc = PartDocument()
    sketch = doc.add_sketch({"plane": "XY"}, [profile([[0, 0], [100, 0], [100 + shift, 60], [0, 60]])])
    doc.add_feature("Pad", sketch["id"])
    before, feature = on_edge(doc, "Chamfer", [100, 0, 5], mode=mode, angle=30, length1=2, length2=1,
                              reverse=reverse)
    result = evaluate(doc)
    points = samples(result, feature)[:, :2]
    beta = math.pi / 2 + math.atan(shift / 60)
    a, b = 2, 1 if mode == "lengths" else 1 / math.sin(beta + math.pi / 6)
    if reverse:
        a, b = b, a
    left = np.array([100 - a, 0])
    right = np.array([100, 0]) + b * np.array([shift, 60]) / math.hypot(shift, 60)
    for expected in (left, right):
        assert np.min(np.linalg.norm(points - expected, axis=1)) < 1e-5
    loss = before["metrics"]["volume"] - result["metrics"]["volume"]
    assert loss == pytest.approx(10 * a * b * math.sin(beta) / 2, rel=1e-6)


@pytest.mark.parametrize("reverse", [False, True])
def test_hole_rim_setbacks(reverse):
    doc = sample_document()
    before, feature = on_edge(doc, "Chamfer", [10, 10, 10], mode="lengths", length1=2, length2=1,
                              reverse=reverse)
    result = evaluate(doc)
    points = samples(result, feature)
    radii = np.linalg.norm(points[:, :2] - [10, 10], axis=1)
    assert radii.max() == pytest.approx(4 if reverse else 5, abs=1e-5)
    assert points[:, 2].min() == pytest.approx(8 if reverse else 9, abs=1e-5)
    assert result["metrics"]["volume"] < before["metrics"]["volume"]


@pytest.mark.parametrize("kind", ["EdgeFillet", "Chamfer"])
def test_all_eight_top_boundaries_keep_roles_after_rebuild(kind):
    doc = sample_document()
    before = evaluate(doc)
    top = next(f for f in before["faces"] if f["role"] == 2)
    feature = doc.add_dress_up(kind)
    feature["targets"] = [candidate(before, feature, "face", top["index"])]
    edges = resolve_targets(before, feature)
    assert len(edges) == 8
    expected = {edge["role"] for edge in edges}
    for height in (10., 14.):
        doc.features[0]["length"] = height
        result = evaluate(doc)
        assert {f["role"] for f in generated(result, feature)} == expected
        assert {(f["feature"], f["role"]) for f in before["faces"]} <= {
            (f["feature"], f["role"]) for f in result["faces"]}
        points = samples(result, feature)
        assert points[:, 2].min() == pytest.approx(height - 1, abs=1e-5)
        assert points[:, 2].max() == pytest.approx(height, abs=1e-5)


@pytest.mark.parametrize("kind", ["EdgeFillet", "Chamfer"])
def test_tangent_chain_including_arc_walls(kind):
    doc = PartDocument()
    section = doc.add_sketch({"plane": "XY"}, [])
    section.update(sk.normalize(section))
    sk.add_arc(section, [10, 0], 5, -np.pi/2, np.pi/2)
    sk.add_line(section, [10, 5], [-10, 5], auto=False)
    sk.add_arc(section, [-10, 0], 5, np.pi/2, 3*np.pi/2)
    sk.add_line(section, [-10, -5], [10, -5], auto=False)
    doc.add_feature("Pad", section["id"])
    _, feature = on_edge(doc, kind, [0, 5, 10], tangent=False)
    # Natural intersection can trim the side walls, but only one new face
    # should be made unless propagation was requested.
    assert len(generated(evaluate(doc), feature)) == 1
    feature.update(tangent=True, mode="lengths", length1=2, length2=1)
    result = evaluate(doc)
    assert len(generated(result, feature)) == 4


def test_asymmetric_chamfer_on_shaft_rim():
    doc = PartDocument()
    profile_ = doc.add_sketch({"plane": "ZX"}, [rectangle(0, 0, 10, 5)])
    doc.add_feature("Shaft", profile_["id"], axis_mode="H")
    _, feature = on_edge(doc, "Chamfer", [0, 0, 10], mode="lengths", length1=2, length2=1)
    points = samples(evaluate(doc), feature)
    assert np.linalg.norm(points[:, :2], axis=1).min() == pytest.approx(3, abs=1e-4)
    assert points[:, 2].min() == pytest.approx(9, abs=1e-5)


def test_three_edge_corner_roles_do_not_depend_on_selection_order():
    doc = PartDocument()
    base = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 12, 12)])
    doc.add_feature("Pad", base["id"])
    before = evaluate(doc)
    feature = doc.add_dress_up("EdgeFillet")
    feature["targets"] = [candidate(before, feature, "edge", i) for i in range(12)]
    roles = {f["role"] for f in generated(evaluate(doc), feature)}
    # One new surface per edge plus eight three-way corner patches.
    assert len(roles) == 20
    feature["targets"].reverse()
    assert {f["role"] for f in generated(evaluate(doc), feature)} == roles


def test_bevel_can_be_referenced_as_a_later_support():
    doc = sample_document()
    _, bevel = on_edge(doc, "Chamfer", [100, 0, 5])
    (face,) = generated(evaluate(doc), bevel)
    support = doc.add_sketch({"feature": bevel["id"], "role": face["role"]}, [rectangle(0, 0, 1, 1)])
    bevel["length1"] = 2.
    result = evaluate(doc)
    (updated,) = generated(result, bevel)
    assert updated["role"] == face["role"]
    assert result["frames"][support["id"]] == updated["frame"]


def test_invalid_angle_from_resolver_reports_feature_without_traceback():
    doc = sample_document()
    _, feature = on_edge(doc, "Chamfer", [100, 0, 5], angle=91)
    with pytest.raises(RuntimeError, match="Angle") as error:
        evaluate(doc)
    assert str(error.value).startswith(feature["name"] + ": ")
    assert "\n" not in str(error.value)


@pytest.mark.parametrize("kind", ["EdgeFillet", "Chamfer"])
def test_reject_oversize_missing_and_duplicate_edges(kind):
    doc = sample_document()
    before = evaluate(doc)
    features, sketches = doc.payload()
    feature = doc.add_dress_up(kind)
    feature["targets"] = [candidate(before, feature, "edge", edge_at(before, [100, 0, 5]))]
    (edge,) = resolve_targets(before, feature)
    for refs in ([edge, edge], [{**edge, "faces": [[1, 1], [2, 2]]}], [{**edge, "d1": 999}]):
        with pytest.raises(RuntimeError, match=feature["name"]):
            native.evaluate_document(features + [{**feature, "edges": refs, "radius": 999.}], sketches)
    assert generated(evaluate(doc), feature)
