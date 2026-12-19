"""History-aware fillet regeneration on the four-hole reference part."""

import numpy as np
import pytest

from watcad.document import evaluate, sample_document
from watcad.dressup import candidate, resolve_targets
from watcad.rebuild import RebuildFailure, RebuildPlan


def fillet_pair(radius=1.):
    """Round the end and top, then the three remaining bottom edges."""
    doc = sample_document()
    base = evaluate(doc)
    first = doc.add_dress_up("EdgeFillet", radius=radius)
    for axis, distance in ((0, 100.), (2, 10.)):
        face, = [f for f in base["faces"] if f["planar"] and
                 abs(f["frame"]["o"][axis] - distance) < 1e-6 and
                 abs(f["frame"]["u"][axis]) + abs(f["frame"]["v"][axis]) < 1e-6]
        first["targets"].append(candidate(base, first, "face", face["index"]))
    intermediate = evaluate(doc)
    last = doc.add_dress_up("EdgeFillet", radius=radius)
    for axis, distance in ((0, 0.), (1, 0.), (1, 60.)):
        index, = [i for i, ref in enumerate(intermediate["boundary_refs"])
                  if ref and ref["kind"] == "line" and
                  all(abs(p[2]) < 1e-6 and abs(p[axis] - distance) < 1e-6 for p in ref["points"])]
        last["targets"].append(candidate(intermediate, last, "edge", index))
    return doc


@pytest.mark.parametrize("radius,volume", [(.5, 58829.55326), (1., 58711.05721), (1.5, 58513.42485)])
def test_rebuilds_two_rounds_with_no_loss_of_design_intent(radius, volume):
    doc = fillet_pair(radius)
    unchanged = doc.clone()
    first, last = doc.features[-2:]
    before = evaluate(doc.before_feature(last["id"]))
    targets = resolve_targets(before, last)
    assert len(targets) == 5
    result = evaluate(doc)
    assert doc == unchanged
    metrics = result["metrics"]
    assert metrics["manifold"] and metrics["valid"] and metrics["solid_count"] == 1
    assert metrics["volume"] == pytest.approx(volume, abs=.0001)
    assert metrics["face_count"] == 28
    owners = {(f["feature"], f["role"]) for f in result["faces"]}
    assert {(f["feature"], f["role"]) for f in before["faces"]} < owners
    assert {r for fid, r in owners if fid == last["id"]} == {edge["role"] for edge in targets}
    warning = result["rebuild_diagnostics"][last["id"]]
    assert warning.related_ids == (first["id"], last["id"])
    assert first["name"] in warning.message and last["name"] in warning.message
    assert "preserved" in warning.message
    assert [(a.method, a.stage) for a in warning.attempts] == [
        ("sequential", "surface"), ("combined", "complete")]
    assert warning.edge_keys and set(warning.edge_keys) <= {e["key"] for e in targets if e["kind"] == "curve"}
    # Both propagated edges become spherical patches at the junction of three rounds.
    mesh = result["mesh"]
    for edge in targets:
        if edge["kind"] != "curve":
            continue
        face, = [f for f in result["faces"] if f["feature"] == last["id"] and f["role"] == edge["role"]]
        cells = np.asarray(mesh["triangle_face_ids"]) == face["index"]
        points = np.asarray(mesh["points"])[np.unique(np.asarray(mesh["triangles"])[cells])]
        center = [100 - radius, radius if edge["origin"][1] < 30 else 60 - radius, radius]
        assert np.linalg.norm(points - center, axis=1) == pytest.approx(radius, abs=1e-5)


def test_intervening_step_blocks_regrouping():
    doc = fillet_pair()
    last = doc.features[-1]
    doc.add_sketch({"plane": "XY"}, [])
    last["id"] = doc.allocate()
    with pytest.raises(RebuildFailure) as error:
        evaluate(doc)
    assert len(error.value.diagnostic.attempts) == 1
    assert error.value.diagnostic.feature_id == last["id"]
    assert not error.value.options


def test_direct_intersection_is_not_a_derived_corner():
    doc = fillet_pair()
    last = doc.features[-1]
    intermediate = evaluate(doc.before_feature(last["id"]))
    curve = next(e for e in resolve_targets(intermediate, last) if e["kind"] == "curve")
    last["targets"].append(candidate(intermediate, last, "edge", curve["index"]))
    with pytest.raises(RebuildFailure) as error:
        evaluate(doc)
    assert len(error.value.diagnostic.attempts) == 1
    assert len(last["targets"]) == 4


@pytest.mark.parametrize("radius,reduced", [(1.005, .99495), (1.02, .969), (1.1, None)])
def test_mixed_radii_offer_only_independently_valid_edits(radius, reduced):
    doc = fillet_pair()
    last = doc.features[-1]
    last["radius"] = radius
    unchanged = doc.clone()
    with pytest.raises(RebuildFailure) as error:
        evaluate(doc, recovery_for=last["id"])
    assert doc == unchanged and len(error.value.diagnostic.attempts) == 1
    expected = ([("radius", reduced)] if reduced else []) + [("tangent", False)]
    assert [(o.field, o.value) for o in error.value.options] == expected
    for option in error.value.options:
        trial = doc.clone()
        trial.features[-1][option.field] = option.value
        assert evaluate(trial)["metrics"]["face_count"] == (28 if option.field == "radius" else 26)


def test_candidate_must_rebuild_later_features_too():
    doc = fillet_pair()
    last = doc.features[-1]
    last["radius"] = 1.005
    # Even though two repairs work on the prefix, the later support is absent.
    later = doc.add_sketch({"feature": last["id"], "role": 12345}, [])
    with pytest.raises(RebuildFailure) as error:
        evaluate(doc, recovery_for=last["id"])
    assert not error.value.options
    assert error.value.diagnostic.affected_ids == (later["id"],)


@pytest.mark.parametrize("invalid", ["inputs", "missing corner"])
def test_joint_mapping_must_be_verified_before_adoption(monkeypatch, invalid):
    doc = fillet_pair()
    original = RebuildPlan.prepare

    def reject(self, snapshot):
        if invalid == "inputs":
            raise ValueError("Ambiguous rails.")
        result = original(self, snapshot)
        result["joint_corners"].pop()
        return result

    monkeypatch.setattr(RebuildPlan, "prepare", reject)
    with pytest.raises(RebuildFailure) as error:
        evaluate(doc, recovery_for=doc.features[-1]["id"])
    failure = error.value
    assert [a.stage for a in failure.diagnostic.attempts] == ["surface", "validation"]
    assert [(o.field, o.value) for o in failure.options] == [("radius", .99), ("tangent", False)]
    assert doc.features[-1]["tangent"] and doc.features[-1]["radius"] == 1.
