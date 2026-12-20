"""Non-driving measurement links and delete choices."""

import pytest

from watcad.dependencies import Deletion, DependencyGraph
from watcad.document import History, evaluate, rectangle, sample_document
from watcad.measurement import direct, solid_target
from watcad.partfile import load_history, save_candidate

from test_bodyfile import VIEW


def _hole(doc, snapshot):
    i = next(i for i, ref in enumerate(snapshot["boundary_refs"]) if ref and ref["kind"] == "circle")
    item = doc.add_measure("item", [solid_target(snapshot, "edge", i)], {})
    item["result"] = direct(doc, snapshot, item)
    return "measure", item["id"]


def test_hole_losing_either_parent_can_freeze_or_remove_in_one_step(tmp_path):
    doc = sample_document()
    snapshot = evaluate(doc)
    key = _hole(doc, snapshot)
    pad, pocket = [("feature", f["id"]) for f in doc.features]
    history = History(doc, snapshot)
    graph = DependencyGraph(doc)
    assert {link.source for link in graph.parents(key)} == {pad, pocket}
    assert [(link.target, link.role) for link in graph.children(pocket)] == [(key, "Edge")]
    assert graph.downstream([pocket]) == {pocket}
    assert not Deletion(doc, snapshot, [key, pocket]).draft().measures
    assert Deletion(doc, snapshot, [key]).draft().features == doc.features

    plan = Deletion(doc, snapshot, [pocket])
    issue, = plan.issues
    assert issue.key == key and issue.can_isolate and "Pocket.1" in issue.reason
    with pytest.raises(ValueError, match="Resolve"):
        plan.draft()
    plan.delete_dependent(key)
    assert not plan.draft().measures
    plan.reset()
    plan.isolate(key)
    assert (key, "Isolate", "Keep the last verified measurement as Fixed") in plan.summary()
    draft = plan.draft()
    assert not DependencyGraph(draft).parents(key)
    assert draft.measure(key[1])["fixed"] and not doc.measure(key[1])["fixed"]
    history.commit(draft, evaluate(draft))
    assert history.snapshot["metrics"]["volume"] == pytest.approx(60000)
    assert history.undo() and history.document == doc and history.redo()
    path = tmp_path / "fixed.watPart"
    save_candidate(history, path, VIEW, None)
    loaded, _ = load_history(path)
    item = loaded.document.measure(key[1])
    assert item["fixed"] and not item["error"] and item["result"]["radius"] == pytest.approx(3.)


def test_sketch_and_plane_parents_are_independent_of_their_body():
    doc = sample_document()
    sketch = doc.sketches[-1]
    sketch_key, plane = ("sketch", sketch["id"]), ("plane", "XY")
    m = doc.add_measure("between", [
        dict(kind="sketch", id=sketch["id"], ref=["e", sketch["entities"][0]["id"]]),
        dict(kind="plane", name="XY")], {})
    m["result"] = direct(doc, evaluate(doc), m)
    key = ("measure", m["id"])
    graph = DependencyGraph(doc)
    assert [link.source for link in graph.parents(key)] == [sketch_key, plane]
    assert all(any(link.target == key for link in graph.children(k)) for k in (plane, sketch_key, ("body", 0)))
    assert key not in graph.members["body", 0]
    # Losing the sketch, even with its Pocket selected too, needs an explicit choice.
    plan = Deletion(doc, {}, [sketch_key, ("feature", doc.features[-1]["id"])])
    issue, = plan.issues
    assert issue.key == key and issue.can_isolate
    plan.isolate(key)
    assert not DependencyGraph(plan.draft()).parents(key)


def test_explicit_inertia_targets_prompt_but_whole_part_tracks_changes():
    doc = sample_document()
    owner = doc.add_body()["id"]
    sketch = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 10, 10)], body_id=owner)
    doc.add_feature("Pad", sketch["id"])
    total = doc.add_measure("inertia", [dict(kind="part")], {})
    selected = doc.add_measure("inertia", [dict(kind="body", id=owner)], {})
    history = History(doc, evaluate(doc))
    part_key, selected_key = ("measure", total["id"]), ("measure", selected["id"])
    plan = Deletion(history.document, history.snapshot, [("body", owner)])
    assert [link.source for link in plan.graph.parents(part_key)] == [("part", None)]
    assert [link.source for link in plan.graph.parents(selected_key)] == [("body", owner)]
    assert [i.key for i in plan.issues] == [selected_key]
    plan.isolate(selected_key)
    draft = plan.draft()
    history.commit(draft, evaluate(draft))
    assert history.document.measure(part_key[1])["result"]["bodies"] == [0]
    assert history.document.measure(selected_key[1])["result"]["volume"] == pytest.approx(1000.)


def test_linked_sources_removed_outside_delete_keep_repairable_errors(tmp_path):
    doc = sample_document()
    snapshot = evaluate(doc)
    key = _hole(doc, snapshot)
    doc.features.pop()
    history = History(doc, evaluate(doc))
    assert history.document.measure(key[1])["error"]
    path = tmp_path / "broken.watPart"
    save_candidate(history, path, VIEW, None)
    loaded, _ = load_history(path)
    graph = DependencyGraph(loaded.document)
    assert [link.source for link in graph.parents(key)] == [("feature", doc.features[0]["id"])]
    assert loaded.document.measure(key[1])["error"] and not loaded.dirty
    clean = Deletion(loaded.document, loaded.snapshot, [key]).draft()
    assert not clean.measures and clean.features == doc.features


def test_relation_dialog_and_choice_labels():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QWidget
    from watcad.dependencyui import DeleteDialog, ParentsDialog

    app = QApplication.instance() or QApplication(["watcad-measure-dependency"])
    window = QWidget()
    doc = sample_document()
    snapshot = evaluate(doc)
    key = _hole(doc, snapshot)
    window.history = History(doc, snapshot)
    pocket = ("feature", doc.features[-1]["id"])
    parents = ParentsDialog(window, key)
    assert parents.parents.count() == 2
    parents.show_key(pocket)
    assert "MeasureItem.1" in parents.children.item(0).text()
    dialog = DeleteDialog(window, Deletion(doc, snapshot, [pocket]))
    assert "Fixed" in dialog.status.text()
    assert not dialog.delete_button.isEnabled()
    dialog.isolate.click()
    assert dialog.delete_button.isEnabled() and dialog.plan.draft().measure(key[1])["fixed"]
    dialog.reset.click()
    dialog.delete_dependent.click()
    assert dialog.delete_button.isEnabled() and not dialog.plan.draft().measures
    dialog.reject()
    window.close()
    app.processEvents()
    assert window.history.document == doc
