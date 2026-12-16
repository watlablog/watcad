from copy import deepcopy
import math

import numpy as np
import pytest

from watcad.document import History, PartDocument, circle, evaluate, profile, rectangle, sample_document, validate_entities


def assert_solid(snapshot, volume):
    metrics = snapshot["metrics"]
    assert metrics["valid"] and metrics["manifold"] and metrics["solid_count"] == 1
    assert metrics["volume"] == pytest.approx(volume, rel=1e-6)
    assert len(snapshot["faces"]) == metrics["face_count"]


def test_editable_sample_follows_pad_height():
    document = sample_document()
    initial = evaluate(document)
    assert_solid(initial, 60000 - 360 * math.pi)
    document.features[0]["length"] = 15
    result = evaluate(document)
    assert_solid(result, (6000 - 36 * math.pi) * 15)
    assert np.allclose(result["metrics"]["centroid"], [50, 30, 7.5], atol=1e-5)
    assert result["frames"][document.sketches[1]["id"]]["o"][2] == pytest.approx(15)
    assert {face["role"] for face in result["faces"] if face["feature"] == document.features[0]["id"]} >= {1, 2}


@pytest.mark.parametrize("plane", ["XY", "YZ", "ZX"])
def test_circle_pad_in_each_plane(plane):
    document = PartDocument()
    sketch = document.add_sketch({"plane": plane}, [circle(0, 0, 10)])
    document.add_feature("Pad", sketch["id"], length=12)
    assert_solid(evaluate(document), 300 * math.pi)


@pytest.mark.parametrize("angle,reverse", [(90,False),(360,False),(90,True)])
def test_shaft_from_profile_touching_axis(angle, reverse):
    document = PartDocument()
    sketch = document.add_sketch({"plane":"ZX"}, [rectangle(0, 0, 10, 5)])
    document.add_feature("Shaft", sketch["id"], axis_mode="H", angle=angle, reverse=reverse)
    result = evaluate(document)
    assert_solid(result, 250 * math.pi * angle / 360)
    if angle == 90:
        expected = [[0, -5 if reverse else 0, 0], [5, 0 if reverse else 5, 10]]
        assert np.allclose(result["metrics"]["bounds"], expected, atol=1e-5)


@pytest.mark.parametrize("angle", [90, 360])
def test_groove_and_construction_axis(angle):
    document = PartDocument()
    sketch = document.add_sketch({"plane":"ZX"}, [rectangle(0,0,10,5)], axis=[[0,0],[1,0]])
    document.add_feature("Shaft", sketch["id"], axis_mode="construction")
    sketch = document.add_sketch({"plane":"ZX"}, [rectangle(4,4,2,2)])
    document.add_feature("Groove", sketch["id"], axis_mode="H", angle=angle)
    assert_solid(evaluate(document), 250 * math.pi - 18 * math.pi * angle / 360)


def test_polygon_pad_blind_pocket_and_nested_profiles():
    document = PartDocument()
    sketch = document.add_sketch({"plane":"XY"}, [profile([[0,0],[20,0],[20,20],[0,20]])])
    pad = document.add_feature("Pad", sketch["id"], length=10)
    sketch = document.add_sketch({"feature":pad["id"],"role":2}, [circle(10,10,4)])
    document.add_feature("Pocket", sketch["id"], length=3)
    assert_solid(evaluate(document), 4000 - 12*math.pi)
    nested = PartDocument()
    sketch = nested.add_sketch({"plane":"XY"}, [circle(0,0,10),circle(0,0,4)])
    nested.add_feature("Pad",sketch["id"],length=10)
    assert_solid(evaluate(nested), 210*math.pi)


@pytest.mark.parametrize("entities", [
    [profile([[0,0],[10,10],[0,10],[10,0]])],
    [circle(0,0,0)],
    [rectangle(0,0,10,10),circle(10,5,6)],
    [circle(0,0,10),circle(10,0,10)],
])
def test_invalid_profiles_rejected(entities):
    with pytest.raises(ValueError):
        validate_entities(entities)


def test_invalid_parameters_and_cycle():
    document = sample_document()
    document.features[0]["length"] = -1
    with pytest.raises(ValueError, match="Length"):
        evaluate(document)
    document = sample_document()
    document.sketches[0]["support"] = {"feature": document.features[1]["id"], "role": 1}
    with pytest.raises(ValueError, match="cycle"):
        evaluate(document)
    document = PartDocument()
    sketch = document.add_sketch({"plane":"XY"}, [circle(0,0,10)])
    document.add_feature("Shaft",sketch["id"])
    with pytest.raises(ValueError, match="one side"):
        evaluate(document)


def test_failed_update_and_history_are_atomic():
    original = sample_document()
    snapshot = evaluate(original)
    history = History(original, snapshot)
    candidate = original.clone()
    candidate.features[0]["length"] = 15
    rebuilt = evaluate(candidate)
    history.commit(candidate,rebuilt)
    assert history.dirty
    assert history.undo() and history.document == original and history.snapshot is snapshot
    assert history.redo() and history.document == candidate
    history.undo()
    candidate.features[0]["length"] = 20
    history.commit(candidate,evaluate(candidate))
    assert not history.redo()
    before = history.document.clone()
    broken = before.clone()
    broken.features[1]["reverse"] = True
    with pytest.raises(RuntimeError):
        evaluate(broken)
    assert history.document == before


def test_empty_document_and_missing_face_reference():
    assert evaluate(PartDocument())["mesh"] is None
    document = sample_document()
    document.sketches[1]["support"]["role"] = 999999
    with pytest.raises(RuntimeError, match="missing or ambiguous"):
        evaluate(document)


def test_reverse_pad_and_sketch_on_shaft_cap():
    document = PartDocument()
    sketch = document.add_sketch({"plane":"XY"}, [rectangle(0,0,20,10)])
    document.add_feature("Pad",sketch["id"],length=8,reverse=True)
    result=evaluate(document)
    assert_solid(result,1600)
    assert np.allclose(result["metrics"]["bounds"],[[0,0,-8],[20,10,0]],atol=1e-5)
    document = PartDocument()
    sketch = document.add_sketch({"plane":"ZX"}, [rectangle(0,0,10,5)])
    shaft = document.add_feature("Shaft",sketch["id"],axis_mode="H")
    result=evaluate(document)
    top=next(face for face in result["faces"] if face["planar"] and abs(face["frame"]["o"][2]-10)<1e-5)
    sketch=document.add_sketch({"feature":shaft["id"],"role":top["role"]},[circle(0,0,2)])
    document.add_feature("Pocket",sketch["id"],through_all=True)
    assert_solid(evaluate(document),240*math.pi)
