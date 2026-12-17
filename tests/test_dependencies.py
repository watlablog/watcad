"""Delete transactions and relationships in chronological multi-body parts."""

import pytest

from watcad import sketch
from watcad.dependencies import Deletion, DependencyGraph, ORDER
from watcad.document import History, PartDocument, evaluate, rectangle, sample_document


def test_delete_pocket_keeps_profile_and_rebuilds_only_surviving_geometry():
    doc = sample_document()
    initial = doc.clone()
    snapshot = evaluate(doc)
    pad, pocket = [("feature", f["id"]) for f in doc.features]
    holes = ("sketch", doc.sketches[-1]["id"])
    plan = Deletion(doc, snapshot, [pocket, pocket])
    assert not plan.issues and plan.removed == {pocket}
    assert {k: action for k, action, _ in plan.summary()} == {pocket: "Delete", holes: "Keep"}
    draft = plan.draft()
    assert draft.sketches == initial.sketches and doc == initial
    assert evaluate(draft)["metrics"]["volume"] == pytest.approx(60000)
    assert [s["id"] for s in draft.features] == [pad[1]]
    draft.add_feature("Pocket", holes[1], through_all=True)
    assert draft.features[-1]["name"] == "Pocket.2"


def test_delete_pad_requires_resolution_and_never_deletes_sketch_automatically():
    doc = sample_document()
    initial = doc.clone()
    snapshot = evaluate(doc)
    pad, pocket = [("feature", f["id"]) for f in doc.features]
    holes = ("sketch", doc.sketches[-1]["id"])
    plan = Deletion(doc, snapshot, [pad])
    assert {(i.key, i.can_isolate) for i in plan.issues} == {(holes, True), (pocket, False)}
    with pytest.raises(ValueError, match="Resolve"):
        plan.draft()
    plan.isolate(holes)
    assert [i.key for i in plan.issues] == [pocket]
    with pytest.raises(ValueError, match="cannot be isolated"):
        plan.isolate(pocket)
    plan.delete_dependent(pocket)
    draft = plan.draft()
    assert not draft.features
    assert len(draft.sketches) == 2
    assert draft.sketches[-1]["support"] == {"isolated": snapshot["frames"][holes[1]]}
    assert evaluate(draft)["frames"][holes[1]] == snapshot["frames"][holes[1]]
    assert not DependencyGraph(draft).parents(holes)
    plan.reset()
    plan.delete_dependent(holes)
    assert [i.key for i in plan.issues] == [pocket]
    plan.delete_dependent(pocket)
    assert plan.draft().sketches == [doc.sketches[0]]
    assert doc == initial


def test_shared_profile_and_body_order_are_distinct_relations():
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 12, 8)])
    first = doc.add_feature("Pad", profile["id"])
    second = doc.add_feature("Pad", profile["id"], reverse=True, length=5)
    a, b = ("feature", first["id"]), ("feature", second["id"])
    sk = ("sketch", profile["id"])
    graph = DependencyGraph(doc)
    assert {l.target for l in graph.children(sk)} == {a, b}
    assert [(l.source, l.role) for l in graph.parents(b)] == [(sk, "Profile"), (a, ORDER)]
    plan = Deletion(doc, {}, [a])
    assert not plan.issues and plan.draft().features == [second]
    plan = Deletion(doc, {}, [a, sk])
    assert [(i.key, i.can_isolate) for i in plan.issues] == [(b, False)]
    plan.delete_dependent(b)
    assert not plan.draft().sketches and not plan.draft().features


def test_delete_active_body_freezes_other_body_face_support_and_direction_in_one_undo():
    doc = PartDocument()
    source = doc.add_body()["id"]
    base = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 10, 10)], body_id=source)
    pad = doc.add_feature("Pad", base["id"], length=7)
    support = {"feature": pad["id"], "role": 2}
    profile = doc.add_sketch(support, [rectangle(3, 3, 5, 4)])
    target = doc.add_feature("Pad", profile["id"], length=3, direction_ref={"kind": "face", **support})
    snapshot = evaluate(doc)
    history = History(doc, snapshot)
    history.active_body_id = source
    body, child = ("body", source), ("feature", target["id"])
    sk = ("sketch", profile["id"])
    graph = DependencyGraph(doc)
    assert {l.target for l in graph.children(body)} == {
        ("sketch", base["id"]), ("feature", pad["id"]), sk, child}
    assert {l.role for l in graph.parents(("body", 0))} == {"Support", "Direction · Face"}
    plan = Deletion(doc, snapshot, [body, ("sketch", base["id"])])
    assert len(plan.removed) == 3
    assert {i.key for i in plan.issues if i.can_isolate} == {sk, child}
    plan.isolate(child)
    plan.isolate(sk)
    draft = plan.draft()
    assert len(draft.bodies) == 1
    assert draft.features[0]["direction_ref"]["kind"] == "isolated"
    result = evaluate(draft)
    assert result["metrics"]["centroid"] == pytest.approx([5.5, 5, 8.5])
    history.commit(draft, result)
    assert history.active_body_id == 0
    assert history.undo() and history.active_body_id == source and history.document == doc
    assert not history.undo()
    assert history.redo() and history.active_body_id == 0 and history.document == draft


def test_cross_body_sketch_line_isolated_with_original_direction_and_reverse():
    doc = PartDocument()
    source = sketch.normalize(doc.add_sketch({"plane": "ZX"}, []))
    doc.sketches[0] = source
    _, line_id = sketch.add_line(source, [0, 0], [4, 3], construction=True)
    other = doc.add_body()["id"]
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 10, 10)], body_id=other)
    ref = {"kind": "line", "sketch_id": source["id"], "entity_id": line_id}
    target = doc.add_feature("Pad", profile["id"], reverse=True, direction_ref=ref)
    snapshot = evaluate(doc)
    plan = Deletion(doc, snapshot, [("sketch", source["id"])])
    assert "Line." in plan.issues[0].reason
    plan.isolate(("feature", target["id"]))
    draft = plan.draft()
    assert draft.features[0]["reverse"] and draft.features[0]["direction_ref"]["kind"] == "isolated"
    assert evaluate(draft)["bodies"][other]["metrics"]["centroid"] == pytest.approx([2, 5, -4])


def test_either_face_breaks_single_edge_relation_and_kernel_errors_can_be_resolved():
    doc = PartDocument()
    a = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 4, 4)])
    first = doc.add_feature("Pad", a["id"])
    second = doc.add_feature("Pad", a["id"], reverse=True)
    other = doc.add_body()["id"]
    b = doc.add_sketch({"plane": "XY"}, [rectangle(0, 3, 4, 4)], body_id=other)
    ref = {"kind": "edge", "faces": [[first["id"], 2], [second["id"], 2]]}
    shaft = doc.add_feature("Shaft", b["id"], axis_ref=ref)
    key = ("feature", shaft["id"])
    snapshot = {"resolved_refs": {key[1]: {"o": [0, 0, 0], "d": [1, 0, 0]}}}
    for feature in (first, second):
        plan = Deletion(doc, snapshot, [("feature", feature["id"])])
        assert len(plan.issues) == 1 and plan.issues[0].can_isolate
        assert "Edge" in plan.issues[0].reason
        plan.isolate(key)
        assert plan.draft().features[-1]["axis_ref"] == {"kind": "isolated", "o": [0, 0, 0], "d": [1, 0, 0]}
    # Rebuilding can break geometry even if the original IDs still exist.
    empty = doc.add_body()
    plan = Deletion(doc, snapshot, [("body", empty["id"])])
    assert not plan.issues
    plan.failed("Shaft.1: The straight edge is missing or ambiguous.")
    assert plan.issues[0].key == key and plan.issues[0].can_isolate
    plan.isolate(key)
    plan.failed("Shaft.1: The operation must leave one valid connected solid.")
    assert not plan.issues[0].can_isolate
    plan.delete_dependent(key)
    assert plan.draft().sketches[-1] == b


def test_removed_bridge_reports_disconnected_successor_without_silent_cascade():
    doc = PartDocument()
    for x in (0, 8, 16):
        profile = doc.add_sketch({"plane": "XY"}, [rectangle(x, 0, 10, 10)])
        doc.add_feature("Pad", profile["id"])
    snapshot = evaluate(doc)
    initial = doc.clone()
    bridge, end = [("feature", f["id"]) for f in doc.features[1:]]
    plan = Deletion(doc, snapshot, [bridge])
    assert plan.removed == {bridge} and not plan.issues
    with pytest.raises(RuntimeError, match="Pad.3") as error:
        evaluate(plan.draft())
    plan.failed(str(error.value))
    assert not plan.issues[0].can_isolate and plan.issues[0].key == end
    assert doc == initial and plan.removed == {bridge}
    plan.delete_dependent(end)
    draft = plan.draft()
    assert draft.sketches == initial.sketches
    assert evaluate(draft)["metrics"]["volume"] == pytest.approx(1000)


@pytest.mark.parametrize("key", [("part", None), ("body", 0), ("plane", "XY"), ("body", 999)])
def test_protected_or_stale_selection_rejects_whole_delete(key):
    doc = PartDocument()
    body = doc.add_body()
    with pytest.raises(ValueError, match="Select"):
        Deletion(doc, {}, [("body", body["id"]), key])
