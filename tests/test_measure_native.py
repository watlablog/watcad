"""The measurement bridge returns native integrals and points on actual trims."""

import math
import pickle

import numpy as np
import pytest

from watcad import _watcad_native as native
from watcad.document import PartDocument, evaluate, profile, rectangle, sample_document
from watcad.dressup import candidate


def _index(items, kind, center):
    return next(i for i, item in enumerate(items) if item["kind"] == kind and
                np.allclose(item.get("center", item.get("centroid")), center))


def _find(snapshot, kind, center):
    group = "edge" if kind in ("circle", "arc") else "face"
    entries = snapshot["bodies"][0]["measure_items"][group]
    return dict(kind=group, body=0, index=_index(entries, kind, center))


def test_face_properties_respect_inner_loops_and_seams():
    body = native.evaluate_document(*sample_document().payload())["bodies"][0]
    items = body["measure_items"]
    assert len(items["face"]) == len(body["faces"])
    assert len(items["edge"]) == len(body["mesh"]["edges"])
    top = items["face"][_index(items["face"], "plane", [50, 30, 10])]
    assert top["normal"] == pytest.approx([0, 0, 1])
    assert top["area"] == pytest.approx(6000 - 36 * math.pi)
    assert top["perimeter"] == pytest.approx(320 + 24 * math.pi)
    hole = items["face"][_index(items["face"], "cylinder", [10, 10, 5])]
    assert abs(hole["axis"][2]) == pytest.approx(1)
    assert hole["radius"] == pytest.approx(3)
    assert hole["area"] == pytest.approx(60 * math.pi)
    assert hole["perimeter"] == pytest.approx(12 * math.pi)
    rim = items["edge"][_index(items["edge"], "circle", [10, 10, 10])]
    assert rim["radius"] == pytest.approx(3)
    assert rim["length"] == pytest.approx(6 * math.pi)


def test_trimmed_distances_and_missing_query_are_independent():
    def select(snap):
        top = _find(snap, "plane", [50, 30, 10])
        bottom = _find(snap, "plane", [50, 30, 0])
        walls = [_find(snap, "cylinder", [10, y, 5]) for y in (10, 50)]
        rims = [_find(snap, "circle", [10, y, 10]) for y in (10, 50)]
        center = dict(kind="point", point=[10, 10, 10])
        return [(top, center), (center, top), (dict(top, index=10000), bottom),
                (top, bottom), walls, rims, (walls[0], rims[1]), (rims[0], top)]

    snap = native.evaluate_document(*sample_document().payload(), measure_pairs=select)
    a, b, missing, thickness, walls, rims, mixed, touching = snap["measure_pairs"]
    assert missing is None
    assert a[1] == b[0] == [10, 10, 10]
    assert math.dist(*a) == pytest.approx(3)
    assert math.dist(*b) == pytest.approx(3)
    assert math.dist(*thickness) == pytest.approx(10)
    assert np.subtract(*thickness) == pytest.approx([0, 0, 10], abs=1e-6)
    for pair in (walls, rims, mixed):
        assert np.subtract(*pair) == pytest.approx([0, -34, 0], abs=1e-5)
    assert math.dist(*touching) == pytest.approx(0, abs=1e-6)
    assert snap["bodies"][0]["metrics"]["valid"]


def test_sketch_and_extended_supports_against_trim():
    payload = sample_document().payload()
    top = _find(native.evaluate_document(*payload), "plane", [50, 30, 10])
    support = dict(origin=[10, 10, 20], direction=[0, 0, 1])
    ring = dict(center=[10, 10, 10], radius=2, normal=[0, 0, 1])
    others = [dict(kind=k, **support) for k in ("plane", "axis", "ray")]
    others += [dict(kind="line", points=[[10, 10, -50], [10, 10, 60]]),
               dict(kind="circle", **ring),
               dict(kind="arc", points=[[12, 10, 10], [10, 12, 10], [8, 10, 10]], **ring)]
    answers = native.evaluate_document(*payload, measure_pairs=[(top, g) for g in others])["measure_pairs"]
    assert [math.dist(*pair) for pair in answers] == pytest.approx([10, 3, math.sqrt(109), 3, 1, 1])
    assert answers[0][1][2] == pytest.approx(20)
    assert answers[2][1] == pytest.approx([10, 10, 20])


def test_asymmetric_centroidal_inertia_tensor():
    doc = PartDocument()
    s = doc.add_sketch({"plane": "XY"}, [profile([[1000, 0], [1100, 0], [1000, 60]])])
    doc.add_feature("Pad", s["id"], length=10)
    metrics = native.evaluate_document(*doc.payload())["bodies"][0]["metrics"]
    # Unit-density right triangular prism, shifted far from the world origin.
    # The xy covariance is negative, so the tensor's xy entry is positive.
    x, y, z = 100.**2 / 18, 60.**2 / 18, 10.**2 / 12
    xy = 100 * 60 / 36
    expected = np.array([[y+z, xy, 0], [xy, x+z, 0], [0, 0, x+y]]) * 30000
    np.testing.assert_allclose(metrics["inertia"], expected, rtol=1e-6, atol=1e-5)


def test_fillet_radius_on_cylindrical_and_toroidal_patches():
    doc = sample_document()
    before = evaluate(doc)
    top = _find(before, "plane", [50, 30, 10])
    feature = doc.add_dress_up("EdgeFillet", radius=1)
    feature["targets"] = [candidate(before, feature, "face", top["index"])]
    body = evaluate(doc)["bodies"][0]
    patches = [g for f, g in zip(body["faces"], body["measure_items"]["face"])
               if f["feature"] == feature["id"]]
    assert {g["kind"] for g in patches} == {"cylinder", "torus"}
    assert all(g["radius"] == pytest.approx(1) for g in patches)


def test_spherical_corners_and_trimmed_arc_tangents():
    doc = PartDocument()
    sketch = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 12, 12)])
    doc.add_feature("Pad", sketch["id"])
    before = evaluate(doc)
    feature = doc.add_dress_up("EdgeFillet")
    feature["targets"] = [candidate(before, feature, "edge", i) for i in range(12)]
    items = evaluate(doc)["bodies"][0]["measure_items"]
    corners = [f for f in items["face"] if f["kind"] == "sphere"]
    assert len(corners) == 8
    assert all(f["radius"] == pytest.approx(1) for f in corners)
    arc = next(e for e in items["edge"] if e["kind"] == "arc")
    assert arc["length"] == pytest.approx(math.pi / 2)
    start, mid, end = np.asarray(arc["points"])
    a, b = np.asarray(arc["tangents"])
    assert (mid-start) @ a > 0 and (end-mid) @ b > 0
    assert a @ b == pytest.approx(0, abs=1e-6)


def test_face_indices_are_local_to_the_selected_bodies():
    doc = PartDocument()
    second = doc.add_body()["id"]
    for body, x in [(0, 0), (second, 25)]:
        sketch = doc.add_sketch({"plane": "XY"}, [rectangle(x, 0, 10, 10)], body_id=body)
        doc.add_feature("Pad", sketch["id"])

    def select(snap):
        pair = []
        for owner, x in [(0, 10), (second, 25)]:
            faces = snap["bodies"][owner]["measure_items"]["face"]
            index = _index(faces, "plane", [x, 5, 5])
            pair.append(dict(kind="face", body=owner, index=index))
        return [pair]

    context = native.MeasureContext()
    snap = native.evaluate_document(*doc.payload(), measure_pairs=select, measure_context=context)
    (pair,) = snap["measure_pairs"]
    assert np.subtract(pair[1], pair[0]) == pytest.approx([15, 0, 0], abs=1e-6)
    assert context.solve_pairs(select(snap)) == [pair]


def test_measuring_context_publishes_a_single_successful_generation():
    doc = sample_document()
    context = native.MeasureContext()
    with pytest.raises(RuntimeError, match="no solid"):
        native.evaluate_document(*doc.payload(), export_bodies=[123], measure_context=context)
    assert not context.ready
    with pytest.raises(RuntimeError, match="No geometry"):
        context.solve_pairs([])

    first = native.evaluate_document(*doc.payload(), measure_context=context)
    assert context.ready
    with pytest.raises(TypeError):
        pickle.dumps(context)
    pickle.dumps(first)  # The worker reply contains no native handles.
    top = _find(first, "plane", [50, 30, 10])
    bottom = _find(first, "plane", [50, 30, 0])
    rim = _find(first, "circle", [10, 10, 10])
    del first

    doc.features[0]["length"] = 15
    with pytest.raises(RuntimeError, match="already in use"):
        native.evaluate_document(*doc.payload(), measure_context=context)
    updated = native.MeasureContext()
    second = native.evaluate_document(*doc.payload(), measure_context=updated)
    pair = [_find(second, "plane", [50, 30, z]) for z in (15, 0)]
    assert math.dist(*updated.solve_pairs([pair])[0]) == pytest.approx(15)
    del updated, second

    center = dict(kind="point", point=[10, 10, 10])
    for _ in range(3):
        thickness, gap, missing = context.solve_pairs([(top, bottom), (rim, center), (dict(top, body=99), bottom)])
        assert math.dist(*thickness) == pytest.approx(10)
        assert math.dist(*gap) == pytest.approx(3)
        assert missing is None


def test_context_keeps_imported_result_solid_and_trim_loops():
    raw = native.evaluate_document(*sample_document().payload(), export_bodies=[0])
    solid = dict(kind="Solid", id=1, data=raw["exports"][0]["data"])
    context = native.MeasureContext()
    snap = native.evaluate_document([solid], [], measure_context=context)
    top = _find(snap, "plane", [50, 30, 10])
    del snap, raw, solid
    center = dict(kind="point", point=[10, 10, 10])
    assert math.dist(*context.solve_pairs([(top, center)])[0]) == pytest.approx(3)


def test_open_with_fillet_retries_retains_only_the_final_topology():
    from test_partfile import EXAMPLE
    from watcad.partfile import load_history

    context = native.MeasureContext()
    history, _ = load_history(EXAMPLE, evaluator=lambda doc: evaluate(doc, measure_context=context))
    assert history.snapshot["rebuild_diagnostics"] and context.ready
    pair = [_find(history.snapshot, "plane", [50, 30, z]) for z in (10, 0)]
    for _ in range(2):
        assert math.dist(*context.solve_pairs([pair])[0]) == pytest.approx(10)
