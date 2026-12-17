"""Chronological, independently owned BReps in the native modeling process."""

import math

import numpy as np
import pytest

from watcad import _watcad_native, sketch
from watcad.document import PartDocument, circle, rectangle


def replay(document):
    features, sketches = document.payload()
    # Tree traversal order need not match global creation order.
    return _watcad_native.evaluate_document(features[::-1], sketches[::-1])


def plate():
    document = PartDocument()
    profile = document.add_sketch({"plane": "XY"}, [rectangle(0, 0, 40, 30)])
    base = document.add_feature("Pad", profile["id"])
    return document, base, document.add_body()["id"]


def test_interleaved_supports_and_local_through_all():
    doc, base, second = plate()
    top = {"feature": base["id"], "role": 2}
    raised = doc.add_sketch(top, [rectangle(5, 5, 20, 15)], body_id=second)
    boss = doc.add_feature("Pad", raised["id"], length=4,
                           direction_ref={"kind": "face", **top})
    # Return to PartBody using the other body's surface as a sketch support.
    hole = doc.add_sketch({"feature": boss["id"], "role": 2}, [circle(15, 10, 4)])
    pocket = doc.add_feature("Pocket", hole["id"], through_all=True)
    for height in (10, 16):
        base["length"] = height
        result = replay(doc)
        bodies = result["bodies"]
        assert result["frames"][raised["id"]]["o"][2] == pytest.approx(height)
        assert result["frames"][hole["id"]]["o"][2] == pytest.approx(height + 4)
        assert set(result["input_bounds"]) == {pocket["id"]}
        assert result["input_bounds"][pocket["id"]][1] == pytest.approx([40, 30, height])
        assert bodies[0]["metrics"]["volume"] == pytest.approx((1200 - 4 * math.pi) * height)
        assert bodies[second]["metrics"]["volume"] == pytest.approx(1200)
        for body in bodies.values():
            assert body["metrics"]["valid"] and body["metrics"]["solid_count"] == 1
            assert len(body["edge_refs"]) == len(body["mesh"]["edges"])


def test_sketch_support_resolved_at_creation_before_a_face_splits():
    doc, base, second = plate()
    top = {"feature": base["id"], "role": 2}
    early = doc.add_sketch(top, [rectangle(3, 10, 4, 3)], body_id=second)
    slot = doc.add_sketch(top, [rectangle(18, -2, 4, 34)])
    doc.add_feature("Pocket", slot["id"], length=2)
    doc.add_feature("Pad", early["id"], length=3)
    result = replay(doc)
    assert result["bodies"][second]["metrics"]["volume"] == pytest.approx(36)
    late = doc.add_sketch(top, [circle(12, 8, 2)], body_id=second)
    with pytest.raises(RuntimeError, match=late["name"] + ": Sketch support is missing or ambiguous"):
        replay(doc)


def test_cross_body_edge_isolation_preserves_unflipped_axis():
    doc, base, second = plate()
    edges = replay(doc)["bodies"][0]["edge_refs"]
    edge = next(e for e in edges if e and np.allclose(np.array(e["points"])[:, 1:], [[0, 10], [0, 10]]))
    profile = doc.add_sketch({"feature": base["id"], "role": 2}, [rectangle(0, 4, 8, 5)], body_id=second)
    shaft = doc.add_feature("Shaft", profile["id"], angle=20, reverse=True,
                            axis_ref={"kind": "edge", "faces": edge["faces"]})
    prior = replay(doc)
    axis = prior["resolved_refs"][shaft["id"]]
    assert axis["o"] == pytest.approx(edge["points"][0])
    delta = np.subtract(*edge["points"][::-1])
    assert axis["d"] == pytest.approx(delta / np.linalg.norm(delta))
    # Delete the source BRep. Its last valid sketch frame and axis suffice.
    profile["support"] = {"isolated": prior["frames"][profile["id"]]}
    shaft["axis_ref"] = {"kind": "isolated", **axis}
    doc.features.remove(base)
    result = replay(doc)
    assert result["bodies"][0]["mesh"] is None
    for key in ("centroid", "volume", "bounds"):
        np.testing.assert_allclose(result["bodies"][second]["metrics"][key],
                                   prior["bodies"][second]["metrics"][key], atol=1e-6)


def test_sketch_only_body_drives_extrusion_in_another_body():
    doc = PartDocument()
    line = sketch.normalize(doc.add_sketch({"plane": "ZX"}, []))
    doc.sketches[0] = line
    _, eid = sketch.add_line(line, [0, 0], [4, 3], construction=True, auto=False)
    second = doc.add_body()["id"]
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 10, 10)], body_id=second)
    feature = doc.add_feature("Pad", profile["id"], reverse=True,
                              direction_ref={"kind": "line", "sketch_id": line["id"], "entity_id": eid})
    result = replay(doc)
    assert result["bodies"][0]["mesh"] is None
    assert result["resolved_refs"][feature["id"]]["d"] == pytest.approx([.6, 0, .8])
    assert result["bodies"][second]["metrics"]["centroid"] == pytest.approx([2, 5, -4])


def test_native_rejects_invalid_order_ownership_and_empty_target():
    doc, base, second = plate()
    other = doc.add_sketch({"plane": "XY"}, [circle(10, 10, 2)], body_id=second)
    doc.add_feature("Pad", other["id"])
    features, sketches = doc.payload()
    first, last = features
    first["direction_ref"] = {"kind": "face", "feature": last["id"], "role": 2}
    with pytest.raises(RuntimeError, match="Pad.1: Choose an earlier feature"):
        _watcad_native.evaluate_document(features, sketches)
    first["direction_ref"] = {"kind": "normal"}
    last["body_id"] = 0
    with pytest.raises(RuntimeError, match="Pad.2: Choose an earlier profile sketch from this body"):
        _watcad_native.evaluate_document(features, sketches)
    last.update(body_id=second, kind="Pocket", name="Pocket.1")
    with pytest.raises(RuntimeError, match="Pocket.1: This tool requires an existing solid"):
        _watcad_native.evaluate_document(features, sketches)
