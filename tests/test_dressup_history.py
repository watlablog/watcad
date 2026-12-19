"""Dress-up dependencies use the selected inputs, never their display indices."""

import pytest

from watcad import sketch
from watcad.dependencies import Deletion, DependencyGraph, ORDER
from watcad.document import History, evaluate, rectangle, sample_document
from watcad.dressup import candidate, resolve_targets
from watcad.graphics import reset_targets


def dressed_face(kind):
    doc = sample_document()
    before = evaluate(doc)
    pad = doc.features[0]
    top = next(f for f in before["faces"] if (f["feature"], f["role"]) == (pad["id"], 2))
    feature = doc.add_dress_up(kind)
    feature["targets"].append(candidate(before, feature, "face", top["index"]))
    return doc, before, feature


@pytest.mark.parametrize("kind", ["EdgeFillet", "Chamfer"])
def test_face_tracks_new_holes_and_can_outlive_pocket(kind):
    doc, _, feature = dressed_face(kind)
    key = "feature", feature["id"]
    pad, pocket = [("feature", f["id"]) for f in doc.features[:2]]
    graph = DependencyGraph(doc)
    assert [(p.source, p.role) for p in graph.parents(key)] == [
        (pad, ("Fillet" if kind == "EdgeFillet" else "Chamfer") + " · Face"), (pocket, ORDER)]
    initial = evaluate(doc)
    history = History(doc, initial)
    sketch.add_circle(doc.sketches[1], [50, 30], 3)
    result = evaluate(doc)

    def roles(snap):
        return {f["role"] for f in snap["faces"] if f["feature"] == feature["id"]}

    assert len(roles(initial)) == 8 and len(roles(result)) == 9 and roles(initial) < roles(result)
    history.commit(doc, result)
    plan = Deletion(doc, result, [pocket])
    assert not plan.issues
    assert (key, "Rebuild", "Check remaining references and geometry") in list(plan.summary())
    other = plan.draft()
    history.commit(other, evaluate(other))
    assert len(roles(history.snapshot)) == 4
    assert history.undo() and len(roles(history.snapshot)) == 9
    assert history.redo() and len(roles(history.snapshot)) == 4


def test_explicit_rim_needs_both_faces_and_cannot_be_isolated():
    doc, before, feature = dressed_face("Chamfer")
    rim = next(e for e in resolve_targets(before, feature) if e["kind"] == "circle")
    feature["targets"] = [candidate(before, feature, "edge", rim["index"])]
    sketch.add_circle(doc.sketches[1], [50, 30], 3)
    result = evaluate(doc)
    assert [f["role"] for f in result["faces"] if f["feature"] == feature["id"]] == [rim["role"]]
    key = "feature", feature["id"]
    pad, pocket = [("feature", f["id"]) for f in doc.features[:2]]
    graph = DependencyGraph(doc)
    assert {p.source for p in graph.parents(key) if p.role == "Chamfer · Edge"} == {pad, pocket}
    plan = Deletion(doc, result, [pocket])
    assert [(i.key, i.can_isolate) for i in plan.issues] == [(key, False)]
    plan.delete_dependent(key)
    assert [k for k, action, _ in plan.summary() if action == "Keep"] == [("sketch", doc.sketches[1]["id"])]
    assert evaluate(plan.draft())["metrics"]["volume"] == pytest.approx(60000)
    assert len(doc.features) == 3


def test_owning_body_and_stacked_dress_ups_are_independent():
    doc = sample_document()
    other = doc.add_body()["id"]
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(105, 0, 10, 20)], body_id=other)
    doc.add_feature("Pad", profile["id"])
    before = evaluate(doc)
    for z, radius in ((0, 1.), (10, 2.)):
        feature = doc.add_dress_up("EdgeFillet", body_id=other, radius=radius)
        i = next(i for i, ref in enumerate(before["dressup_refs"])
                 if ref and ref["origin"] == [110, 0, z])
        feature["targets"] = [candidate(before, feature, "edge", i)]
        before = evaluate(doc)
    assert before["bodies"][other]["metrics"]["face_count"] == 8
    assert before["bodies"][0]["metrics"]["volume"] == pytest.approx(58869.026645)
    assert [f["name"] for f in doc.features[-2:]] == ["EdgeFillet.1", "EdgeFillet.2"]
    own = next(k for k in before["topology_keys"]["face"] if k and k[3][0][0] == feature["id"])
    doc.appearance[own] = {"color": "#00ff00"}
    assert own in reset_targets(doc, [("feature", feature["id"])])
    feature["body_id"] = 0
    with pytest.raises(ValueError, match="target body"):
        doc.payload()
