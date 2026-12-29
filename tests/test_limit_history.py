"""Plane-driven sweeps across history, isolation, file and clipboard boundaries."""

import numpy as np
import pytest

from watcad import bodycopy, elementcopy
from watcad.dependencies import Deletion, DependencyGraph
from watcad.document import History, PartDocument, evaluate, rectangle
from watcad.limits import needs_reverse, plane_offsets, profile_offsets
from watcad.partfile import load_history, save_candidate
from watcad.scriptmodel import summary

from test_bodyfile import VIEW


def linked():
    doc = PartDocument()
    other = doc.add_body()["id"]
    refs = []
    for reverse, length in ((False, 8.), (True, 3.)):
        s = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 8, 8)], body_id=other)
        pad = doc.add_feature("Pad", s["id"], length=length, reverse=reverse)
        refs.append({"feature": pad["id"], "role": 2})
    s = doc.add_sketch({"plane": "XY"}, [rectangle(12, 0, 4, 5)])
    doc.add_feature("Pad", s["id"], limit_plane=refs[0],
                    second_limit=dict(length=1., through_all=False, limit_plane=refs[1]))
    return doc, other


def test_two_face_references_and_isolating_both_preserves_shape(tmp_path):
    doc, other = linked()
    feature = doc.features[-1]
    key = "feature", feature["id"]
    assert {link.role for link in DependencyGraph(doc).parents(key)} >= {"First Limit", "Second Limit"}
    snap = evaluate(doc)
    assert snap["bodies"][0]["metrics"]["volume"] == pytest.approx(220.)
    assert "length" not in summary(doc, snap, 0, ())["features"][-1]
    history = History(doc, snap)
    path = tmp_path / "planes.watPart"
    data, _ = save_candidate(history, path, VIEW, None)
    assert data["metadata"]["schema_version"] == 11
    opened, _ = load_history(path)
    draft = opened.draft()
    draft.features[0]["length"] = 13.
    opened.commit(draft, evaluate(draft))
    assert opened.snapshot["bodies"][0]["metrics"]["volume"] == pytest.approx(320.)
    plan = Deletion(draft, opened.snapshot, [("body", other)])
    assert len(plan.issues) == 1 and plan.issues[0].can_isolate
    plan.isolate(key)
    result = plan.draft()
    assert "isolated" in result.features[-1]["second_limit"]["limit_plane"]
    opened.commit(result, evaluate(result))
    assert opened.snapshot["metrics"]["volume"] == pytest.approx(320.)
    assert opened.undo() and opened.document.features[-1] == feature
    assert opened.redo() and opened.document == result


def test_clipboard_isolates_missing_limits_and_rebinds_co_copied_faces(tmp_path):
    doc, other = linked()
    snap = evaluate(doc)
    clip = bodycopy.capture(doc, snap, [0])
    assert len(clip.issues) == 2
    assert {issue["kind"] for _, issue in clip.links} == {"first", "second"}
    dest = PartDocument()
    pending, _, (owner,) = bodycopy.paste(dest, clip)
    assert "pending" in pending.body(owner)
    path = tmp_path / "two-missing-planes.watPart"
    save_candidate(History(pending, evaluate(pending)), path, VIEW, None)
    reopened, _ = load_history(path)
    fixed, result, _ = bodycopy.repair(reopened.document, owner, auto=True)
    assert "isolated" in fixed.features[-1]["limit_plane"]
    assert result["bodies"][owner]["metrics"]["volume"] == pytest.approx(220.)
    clip = bodycopy.capture(doc, snap, [0, other])
    assert not clip.issues
    copied, _, _ = bodycopy.paste(PartDocument(), clip)
    assert copied.features[-1]["limit_plane"]["feature"] == copied.features[0]["id"]
    assert copied.features[-1]["second_limit"]["limit_plane"]["feature"] == copied.features[1]["id"]
    items = elementcopy.capture(doc, snap, [("feature", doc.features[-1]["id"])])
    plan = elementcopy.prepare(PartDocument(), items, target=("body", 0))
    assert {issue["kind"] for issue in plan.issues} == {"first", "second"}
    assert evaluate(plan.draft)["metrics"]["volume"] == pytest.approx(220.)


def test_shapeset_plane_updates_and_cannot_cross_profile():
    doc = PartDocument()
    plane = doc.add_geometry("Plane", method="offset", plane={"plane": "XY"}, offset=7.)
    sketch = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 20, 10)])
    feature = doc.add_feature("Pad", sketch["id"], limit_plane={"geometry": plane["id"]})
    for height in (7., 15.):
        plane["params"]["offset"] = height
        assert evaluate(doc)["metrics"]["volume"] == pytest.approx(200 * height)
    plane["params"]["offset"] = -2.
    with pytest.raises((RuntimeError, ValueError), match="First Limit"):
        evaluate(doc)
    assert not feature["reverse"]
    plane = doc.add_geometry("Plane", method="offset", plane={"plane": "XY"}, offset=5.)
    feature["limit_plane"] = {"geometry": plane["id"]}
    with pytest.raises(ValueError, match="earlier"):
        evaluate(doc)


def test_reverse_is_only_permitted_for_an_explicit_one_sided_pick():
    xyz = np.array([[1., 0., 8.], [3., 0., 10.]])
    distances = plane_offsets({}, {"plane": "XY"}, [0, 0, 1], xyz)
    assert needs_reverse(distances, allow_reverse=True)
    assert not needs_reverse(-distances)
    with pytest.raises(ValueError, match="opposite"):
        needs_reverse(distances)
    with pytest.raises(ValueError, match="crosses"):
        needs_reverse([-1, 2], allow_reverse=True)
    with pytest.raises(ValueError, match="parallel"):
        plane_offsets({}, {"plane": "YZ"}, [0, 0, 1], xyz)


@pytest.mark.parametrize("kind", ["circle", "arc"])
def test_grazing_plane_between_outline_samples_is_rejected(kind):
    angle = np.deg2rad(2.5)
    e = [np.cos(angle), np.sin(angle), 0.]
    support = {"isolated": {"o": [0., 0., 2.],
                            "u": (np.subtract(e, [0., 0., 1.]) / np.sqrt(2)).tolist(),
                            "v": [-e[1], e[0], 0.]}}
    snapshot = {"frames": {1: dict(o=[0., 0., 0.], u=[1., 0., 0.], v=[0., 1., 0.])}}
    curve = dict(kind=kind, center=[0., 0.], radius=2., start=0., end=np.pi)
    offsets = profile_offsets(snapshot, support, [0., 0., 1.], 1, [curve])
    assert offsets[0] == pytest.approx(0.)
    with pytest.raises(ValueError, match="touches"):
        needs_reverse(offsets, allow_reverse=True)


@pytest.mark.parametrize("kind,owner", [("Pad", 0), ("Pocket", 1)])
def test_no_through_all_on_second_side_of_additive_or_negative_sweep(kind, owner):
    doc = PartDocument()
    if owner:
        owner = doc.add_body()["id"]
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(1, 2, 3, 4)], body_id=owner)
    doc.add_feature(kind, profile["id"], second_limit=dict(length=1., through_all=True))
    with pytest.raises(ValueError, match="Second Limit.*Through All"):
        doc.payload()
