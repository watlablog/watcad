"""Body-level actions include organized ShapeSets without changing modeling order."""
import pytest

from watcad import bodycopy
from watcad.dependencies import Deletion, DependencyGraph
from watcad.document import PartDocument, History, evaluate, rectangle
from watcad.graphics import reset_targets


def test_deleting_body_with_nested_sets_detects_external_support():
    doc = PartDocument()
    body = doc.add_body()["id"]
    parent = doc.add_group(body_id=body)["id"]
    child = doc.add_group(parent_id=parent)["id"]
    plane = doc.add_geometry("Plane", plane={"plane": "XY"}, offset=8)["id"]
    profile = doc.add_sketch({"geometry": plane}, [rectangle(0, 0, 10, 10)])
    doc.add_feature("Pad", profile["id"], length=4)
    local = doc.add_group(body_id=0)["id"]
    doc.appearance = {k: {"color": "#ff00ff"} for k in (
        ("group", parent), ("group", child), ("geometry", plane), ("group", local))}
    assert reset_targets(doc, [("body", body)]) == set(doc.appearance) - {("group", local)}
    snap = evaluate(doc)
    graph = DependencyGraph(doc)
    assert any(link.target == ("sketch", profile["id"]) for link in graph.children(("body", body)))
    plan = Deletion(doc, snap, [("body", body)])
    assert plan.removed == {("body", body), ("group", parent), ("group", child), ("geometry", plane)}
    assert len(plan.issues) == 1 and plan.issues[0].can_isolate
    plan.isolate(("sketch", profile["id"]))
    draft = plan.draft()
    h = History(draft, evaluate(draft))
    assert h.snapshot["bodies"][0]["metrics"]["volume"] == pytest.approx(400)
    assert h.snapshot["frames"][profile["id"]]["o"][2] == pytest.approx(8)
    assert set(h.document.appearance) == {("group", local)}


def test_body_copy_can_isolate_inputs_from_own_shapeset():
    doc = PartDocument()
    doc.add_group(body_id=0)
    plane = doc.add_geometry("Plane", plane={"plane": "XY"}, offset=5)["id"]
    profile = doc.add_sketch({"geometry": plane}, [rectangle(0, 0, 10, 10)])
    doc.add_feature("Pad", profile["id"], length=4)
    clip = bodycopy.capture(doc, evaluate(doc), [0])
    assert len(clip.issues) == 1
    pasted, result, ids = bodycopy.paste(PartDocument(), clip, isolate=True)
    assert pasted.sketches[0]["support"]["isolated"]["o"][2] == pytest.approx(5)
    assert result["bodies"][ids[0]]["metrics"]["volume"] == pytest.approx(400)
