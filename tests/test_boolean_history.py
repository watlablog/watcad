"""Operand editing, material sign and chronological dependencies."""

import math

import pytest

from watcad import external, sketch
from watcad.dependencies import Deletion, DependencyGraph, TOOL_RESULT
from watcad.document import History, PartDocument, circle, evaluate, rectangle
from watcad.references import PLANES


def sweep(doc, owner, entity, kind="Pad", **params):
    profile = doc.add_sketch({"plane": "XY"}, [entity], body_id=owner)
    return doc.add_feature(kind, profile["id"], **params)


def nested():
    doc = PartDocument()
    sweep(doc, 0, rectangle(0, 0, 10, 10))
    outer = doc.add_body()["id"]
    sweep(doc, outer, rectangle(8, 2, 6, 6))
    inner = doc.add_body()["id"]
    sweep(doc, inner, rectangle(11, 3, 2, 4))
    cut = doc.add_boolean("Remove", inner, body_id=outer)
    join = doc.add_boolean("Add", outer)
    return doc, outer, inner, cut, join


def test_new_work_inside_a_nested_tool_replays_before_its_parent_and_undo():
    doc, outer, inner, cut, join = nested()
    initial = evaluate(doc)
    assert initial["consumed"] == {outer: join["id"], inner: cut["id"]}
    assert initial["bodies"][0]["metrics"]["volume"] == pytest.approx(1160)
    history = History(doc, initial)
    draft = history.draft()
    hole = sweep(draft, inner, circle(12, 5, 1), "Pocket", reverse=True, length=4)
    assert draft.work_prefix(0) is draft
    assert draft.work_prefix(outer).consumers() == {inner: cut}
    assert not draft.work_prefix(inner).consumers()
    assert draft.predecessors(join) == set(draft.work_prefix(outer).step_ids())
    assert draft.step_ids()[-3:] == [hole["id"], cut["id"], join["id"]]
    assert hole["id"] > join["id"]
    features, sketches = draft.payload()
    assert [f["id"] for f in features[-3:]] == draft.step_ids()[-3:]
    assert all(f["_rank"] == draft.ranks()[f["id"]] for f in features + sketches)
    result = evaluate(draft)
    assert result["bodies"][0]["metrics"]["volume"] == pytest.approx(1160 + math.pi)
    assert result["bodies"][0]["metrics"]["solid_count"] == 2
    history.commit(draft, result)
    assert history.undo() and history.document == doc
    assert history.redo() and history.document == draft
    graph = DependencyGraph(draft)
    key = ("feature", hole["id"])
    assert graph.downstream([key]) == {key, ("feature", cut["id"]), ("feature", join["id"])}
    assert any(link.source == key and link.role == TOOL_RESULT
               for link in graph.parents(("feature", cut["id"])))


def test_operand_can_reference_an_earlier_high_id_but_not_a_later_lower_id():
    doc, outer, inner, cut, join = nested()
    profile = sketch.normalize(doc.add_sketch({"plane": "XY"}, [], body_id=outer))
    doc.sketches[-1] = profile
    hole = sweep(doc, inner, circle(12, 5, 1), "Pocket", reverse=True, length=4)
    assert hole["id"] > profile["id"] > cut["id"]
    prefix = evaluate(doc.before_sketch(profile["id"]))
    edge = next(i for i, ref in enumerate(prefix["boundary_refs"])
                if ref and ref["kind"] == "circle")
    linked = external.attach(profile, external.external_candidate(prefix, PLANES["XY"], "edge", edge))
    ring = sketch.add_circle(profile, [12, 5], 0.5)
    sketch.add_constraint(profile, "equal", [ring, linked])
    doc.sketch(hole["sketch_id"])["entities"][0]["radius"] = 0.7
    solved = evaluate(doc)["resolved_sketches"][profile["id"]]
    assert sketch.curve(solved, ring)["radius"] == pytest.approx(0.7)
    doc.sketch(hole["sketch_id"])["support"] = {"feature": join["id"], "role": 2}
    with pytest.raises(ValueError, match="dependency cycle"):
        doc.payload()


def test_negative_tool_sign_and_pocket_through_limit():
    doc = PartDocument()
    sweep(doc, 0, rectangle(0, 0, 10, 10))
    tool = doc.add_body()["id"]
    first = sweep(doc, tool, rectangle(2, 2, 6, 6), "Pocket", reverse=True)
    pad = sweep(doc, tool, rectangle(4, 4, 2, 2))
    added = sweep(doc, tool, rectangle(7, 4, 2, 2), "Pocket", reverse=True)
    op = doc.add_boolean("Assemble", tool)
    assert doc.negative(tool) and not doc.negative(0)
    assert not doc.can_use_through_all(first) and not doc.can_use_through_all(added)
    features, _ = doc.payload()
    assert [f["negative"] for f in features[:-1]] == [False, True, True, True]
    assert features[-1]["tool_negative"]
    assert evaluate(doc)["bodies"][0]["metrics"]["volume"] == pytest.approx(660)
    op["kind"] = "Add"
    assert evaluate(doc)["bodies"][0]["metrics"]["volume"] == pytest.approx(1000)
    for item in (first, pad, added):
        item["through_all"] = True
        with pytest.raises(ValueError, match="Through All"):
            doc.payload()
        item["through_all"] = False


def test_boolean_delete_restores_tool_but_removing_an_owner_deletes_its_subtree():
    doc, outer, inner, cut, join = nested()
    sweep(doc, inner, circle(12, 5, 1), "Pocket", reverse=True, length=4)
    result = evaluate(doc)
    delete_join = Deletion(doc, result, [("feature", join["id"])])
    assert (("body", outer), "Keep", "Restore tool body") in delete_join.summary()
    restored = delete_join.draft()
    assert restored.consumers() == {inner: cut}
    assert evaluate(restored)["bodies"][0]["metrics"]["volume"] == pytest.approx(1000)
    delete_tool = Deletion(doc, result, [("body", outer)])
    assert ("body", inner) in delete_tool.removed
    issue, = delete_tool.issues
    assert issue.key == ("feature", join["id"]) and not issue.can_isolate
    delete_tool.delete_dependent(issue.key)
    draft = delete_tool.draft()
    assert len(draft.bodies) == 1 and not draft.order
    assert evaluate(draft)["metrics"]["volume"] == pytest.approx(1000)


def test_empty_tool_warning_can_be_resolved_by_creating_its_first_sweep():
    doc = PartDocument()
    tool = doc.add_body()["id"]
    sweep(doc, 0, rectangle(0, 0, 10, 10))
    op = doc.add_boolean("Remove", tool)
    result = evaluate(doc)
    assert "empty" in result["boolean_warnings"][op["id"]]
    assert result["bodies"][0]["metrics"]["volume"] == pytest.approx(1000)
    sweep(doc, tool, rectangle(2, 2, 6, 6))
    changed = evaluate(doc)
    assert not changed["boolean_warnings"]
    assert changed["bodies"][0]["metrics"]["volume"] == pytest.approx(640)


def test_invalid_or_future_tools_and_repeated_orders_are_rejected():
    doc, outer, inner, cut, join = nested()
    for tool, message in ((0, "PartBody"), (outer, "different tool"), (999, "earlier")):
        cut["tool_body_id"] = tool
        with pytest.raises(ValueError, match=message):
            doc.payload()
    cut["tool_body_id"] = inner
    duplicate = doc.clone()
    duplicate.add_boolean("Add", inner)
    with pytest.raises(ValueError, match="already belongs"):
        duplicate.payload()
    doc.set_order([*doc.step_ids()[:-2], join["id"], cut["id"]])
    with pytest.raises(ValueError, match="later steps"):
        doc.payload()
    with pytest.raises(ValueError, match="exactly once"):
        doc.set_order(doc.step_ids() + [cut["id"]])


def test_undo_restores_target_visibility_without_changing_unrelated_bodies():
    doc = PartDocument()
    sweep(doc, 0, rectangle(0, 0, 20, 10))
    other = doc.add_body()["id"]
    tool = doc.add_body()["id"]
    sweep(doc, tool, rectangle(5, 4, 10, 4))
    history = History(doc, evaluate(doc))
    history.hidden_bodies.add(0)
    history.active_body_id = tool
    draft = history.draft()
    draft.add_boolean("Remove", tool)
    history.commit(draft, evaluate(draft), activate=0)
    history.hidden_bodies.discard(0)
    history.hidden_bodies.add(other)
    assert history.undo() and history.active_body_id == tool and history.hidden_bodies == {0, other}
    assert history.redo() and history.active_body_id == 0 and history.hidden_bodies == {other}


def test_reset_nested_body_appearance_follows_tree_ownership():
    from watcad.graphics import reset_targets
    doc, outer, inner, cut, join = nested()
    for owner in (0, outer, inner):
        doc.appearance["body", owner] = {"color": "#abcdef"}
    assert reset_targets(doc, [("body", 0)]) == set(doc.appearance)
    assert reset_targets(doc, [("feature", join["id"])]) == {("body", outer), ("body", inner)}
    assert reset_targets(doc, [("feature", cut["id"])]) == {("body", inner)}
