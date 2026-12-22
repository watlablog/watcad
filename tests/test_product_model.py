"""Product hierarchy, scoped constraints and reversible editing."""

from copy import deepcopy
from uuid import uuid4

import numpy as np
import pytest

from watcad.assembly import IDENTITY, capture_lock, matrix, solve_product
from watcad.product import MoveConfirmation, ProductDocument, ProductHistory


def component(doc, parent="root", **kwargs):
    return doc.add_node("Part", parent, path="/Parts/P.watPart", document_id=str(uuid4()),
                        revision=str(uuid4()), **kwargs)["id"]


def posed(x, y, z, angle=0):
    return [x, y, z, 0., 0., float(np.sin(angle / 2)), float(np.cos(angle / 2))]


def lock(doc, *ids, parent="root"):
    targets = [dict(node=i) for i in ids]
    c = doc.add_constraint("Fix" if len(ids) == 1 else "Fix Together", targets, parent)
    capture_lock(doc, c)
    return c["id"]


def test_empty_tree_reordering_and_unique_names():
    doc = ProductDocument()
    assert doc.node("root")["name"] == "Product" and not doc.nodes
    a, b, c = [component(doc) for _ in range(3)]
    assert [n["name"] for n in doc.nodes] == ["P.1", "P.2", "P.3"]
    with pytest.raises(ValueError, match="unique"):
        doc.rename(a, "P.2")
    doc.rename(a, "Pin")
    doc.move([a, c], "root", 3)
    assert [n["id"] for n in doc.nodes] == [b, a, c]
    doc.move(a, "root", 0)
    assert [n["id"] for n in doc.nodes] == [a, b, c]
    branch = doc.add_node("Internal", name="Frame", index=1)["id"]
    sub = doc.add_node("Internal", branch)["id"]
    other = doc.add_node("Internal", name="Nested")["id"]
    doc.move([sub, branch, a], other)
    assert doc.descendants(other) == [a, branch, sub]
    assert doc.branch(sub, other) == branch
    assert doc.node(sub)["parent"] == branch
    assert doc.node(a)["name"] == "Pin"
    assert doc.branch(other, sub) is None
    doc.validate()


def test_no_external_children_or_cycles_and_failed_move_is_atomic():
    doc = ProductDocument()
    branch = doc.add_node("Internal")["id"]
    sub = doc.add_node("Internal", branch)["id"]
    a = component(doc, sub)
    ext = doc.add_node("Product")["id"]
    original = doc.clone()
    for target in (sub, branch, ext, a):
        with pytest.raises(ValueError):
            doc.move(branch, target, confirm=True)
        assert doc == original
    with pytest.raises(ValueError):
        doc.add_node("Internal", ext)
    with pytest.raises(ValueError):
        doc.move("root", sub)
    with pytest.raises(ValueError):
        doc.remove("root")
    doc.node(branch)["parent"] = sub
    with pytest.raises(ValueError, match="cycle"):
        doc.validate()


def test_move_rebases_parent_local_fix_and_preserves_together_without_update():
    doc = ProductDocument()
    old = doc.add_node("Internal", pose=posed(10, 0, 3, 1))["id"]
    new = doc.add_node("Internal", pose=posed(-40, 5, -8, -1.2))["id"]
    a, b = [component(doc, old, pose=posed(i * 6, 3, 2, i / 2)) for i in (1, 2)]
    fixed, together = lock(doc, a, parent=old), lock(doc, a, b, parent=old)
    doc, _, _ = solve_product(doc, {})
    prior = doc.world_poses()
    relative = deepcopy(doc.constraint(together)["locks"])
    assert doc.move([a, b], new) == []
    doc.validate()
    assert not doc.pending and doc.applied == doc.constraints
    assert doc.constraint(fixed)["parent"] == doc.constraint(together)["parent"] == new
    assert doc.constraint(together)["locks"] == relative
    assert doc.constraint(fixed)["locks"][0] == pytest.approx(doc.node(a)["pose"])
    for i in (a, b):
        assert matrix(doc.world_pose(i)) == pytest.approx(matrix(prior[i]))
    solved, _, _ = solve_product(doc, {})
    for i in (a, b):
        assert matrix(solved.world_pose(i)) == pytest.approx(matrix(prior[i]))


def test_move_changes_rigid_scope_only_on_confirmation_and_undoes_once():
    doc = ProductDocument()
    group = doc.add_node("Internal")["id"]
    a, b = component(doc, pose=posed(3, 2, 1)), component(doc)
    fixed, pair = lock(doc, a), lock(doc, a, b)
    doc, _, _ = solve_product(doc, {})
    history = ProductHistory(doc)
    draft = history.draft()
    with pytest.raises(MoveConfirmation) as error:
        draft.move(a, group)
    assert draft == doc
    assert error.value.affected == [doc.constraint(pair)["name"]]
    draft.move(a, group, confirm=True)
    history.commit(draft)
    assert history.document.constraint(fixed)["parent"] == group
    assert not history.document.constraint(pair)["enabled"]
    assert not next(c for c in history.document.applied if c["id"] == pair)["enabled"]
    assert history.document.pending
    assert history.undo() and history.document == doc
    assert history.redo() and history.document == draft
    assert len(history.undo_stack) == 1


def test_removing_constraints_preserves_applied_until_update_and_removing_subtree_cleans_links():
    doc = ProductDocument()
    group = doc.add_node("Internal")["id"]
    a, b = component(doc, group), component(doc, group)
    fixed = lock(doc, a, parent=group)
    lock(doc, a, b, parent=group)
    doc, _, _ = solve_product(doc, {})
    doc.remove(fixed)
    assert doc.pending and len(doc.applied) == 2 and len(doc.constraints) == 1
    doc, _, _ = solve_product(doc, {})
    assert not doc.pending and doc.applied == doc.constraints
    h = ProductHistory(doc)
    h.active_id = group
    draft = h.draft()
    draft.remove([group, a])
    assert not draft.nodes and not draft.constraints and not draft.applied
    h.commit(draft)
    assert h.active_id == "root" and h.dirty
    assert h.undo() and h.active_id == group and not h.dirty
    assert len(h.document.nodes) == 3


def test_identity_and_model_revision_ignore_names_visibility_and_reorder():
    h = ProductHistory()
    original = h.session.model_revision
    doc = h.draft()
    a, b = component(doc), component(doc)
    h.commit(doc)
    revision = h.session.model_revision
    assert revision != original
    draft = h.draft()
    draft.move(b, "root", 0)
    draft.rename(a, "Right")
    draft.node(b)["visible"] = False
    h.commit(draft)
    assert h.session.model_revision == revision
    draft.node(a)["pose"][0] += 10
    h.commit(draft)
    assert h.session.model_revision != revision
    assert h.undo() and h.session.model_revision == revision
    assert h.undo() and h.undo() and not h.dirty
    assert h.session.model_revision == original
    assert not h.commit(h.draft())
    draft = h.draft()
    draft.add_node("Internal")
    h.commit(draft)
    assert not h.redo()
    assert [op["action"] for op in h.session.operations] == ["commit"]*3 + ["undo"]*3 + ["commit"]


@pytest.mark.parametrize("bad", [
    {"pose": [0] * 7}, {"pose": [float("inf"), *IDENTITY[1:]]}, {"visible": 1},
    {"parent": "missing"}, {"id": "root"}, {"name": " "},
])
def test_validate_rejects_invalid_occurrences(bad):
    h = ProductHistory()
    doc = h.draft()
    key = component(doc)
    doc.node(key).update(bad)
    with pytest.raises(ValueError):
        h.commit(doc)
    assert not h.dirty and not h.undo_stack


def test_persistent_constraints_only_and_separate_components():
    doc = ProductDocument()
    a, b = component(doc), component(doc)
    target = dict(node=a, kind="face", body=0, key=["face", [[2, 4]]])
    c = doc.add_constraint("Offset", [target, dict(target, node=b)], value=-2.)
    doc.validate()
    c["targets"][1]["index"] = 3
    with pytest.raises(ValueError, match="transient"):
        doc.validate()
    c["targets"][1] = target
    with pytest.raises(ValueError, match="separate"):
        doc.validate()
    c["enabled"] = False
    doc.validate()
