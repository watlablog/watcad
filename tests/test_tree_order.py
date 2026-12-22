"""Display order and containment must not reorder modeling history."""

import pytest

from watcad import bodycopy
from watcad.dependencies import Deletion
from watcad.document import History, PartDocument, evaluate, rectangle
from watcad.partcodec import decode_document, encode_document
from watcad.partfile import load_history, save_candidate
from watcad.session import validate_record

from test_bodyfile import VIEW


MAIN = ("body", 0)


def test_promote_nested_sets_interleave_and_reopen(tmp_path):
    doc = PartDocument()
    a = "body", doc.add_body()["id"]
    b = "body", doc.add_body()["id"]
    parent = "group", doc.add_group(body_id=a[1])["id"]
    child = "group", doc.add_group(parent_id=parent[1])["id"]
    plane = doc.add_geometry("Plane", plane={"plane": "XY"}, offset=8)
    sketch = doc.add_sketch({"geometry": plane["id"]}, [rectangle(0, 0, 10, 5)])
    doc.add_feature("Pad", sketch["id"], length=3)
    history = History(doc, evaluate(doc))
    revision = history.session.model_revision
    draft = history.draft()
    draft.move_to_root([child, parent], before=b)
    assert draft.tree_roots() == [MAIN, a, parent, b]
    assert draft.group(child[1])["parent_id"] == parent[1]
    assert "body_id" not in draft.group(parent[1])
    history.commit(draft, history.snapshot)
    assert history.session.model_revision == revision
    assert history.undo() and history.document.tree_roots() == [MAIN, a, b]
    assert history.redo() and history.document.tree_roots() == [MAIN, a, parent, b]
    path = tmp_path / "Mixed.watPart"
    save_candidate(history, path, VIEW, None)
    opened, _ = load_history(path)
    assert opened.document.tree_roots() == [MAIN, a, parent, b]
    assert opened.document.step_ids() == doc.step_ids()
    assert opened.snapshot["bodies"][0]["metrics"]["volume"] == pytest.approx(150.)
    draft = opened.draft()
    draft.move_groups([parent[1]], body_id=0)
    assert draft.tree_roots() == [MAIN, a, b]
    draft.move_groups([child[1]])
    assert draft.tree_roots() == [MAIN, a, b, child]
    assert decode_document(draft.name, *encode_document(draft)) == draft


def test_nested_gaps_preserve_unrelated_siblings_and_reject_invalid_moves():
    doc = PartDocument()
    parent = doc.add_group()["id"]
    a = doc.add_group(body_id=0)["id"]
    b = doc.add_group(body_id=0)["id"]
    child = doc.add_group(parent_id=a)["id"]
    root = doc.add_group()["id"]
    body = doc.add_body()["id"]
    doc.reorder_nested_groups([b, root], body_id=0, before_group=a)
    assert doc.tree_roots() == [MAIN, ("group", parent), ("body", body)]
    assert [g["id"] for g in doc.geometry_groups if g.get("body_id") == 0] == [b, root, a]
    doc.reorder_nested_groups([root], parent_id=a, before_group=child)
    assert [g["id"] for g in doc.geometry_groups if g["parent_id"] == a] == [root, child]
    history = History(doc, evaluate(doc))
    revision = history.session.model_revision
    doc = history.draft()
    doc.reorder_nested_groups([root], parent_id=a)
    assert [g["id"] for g in doc.geometry_groups if g["parent_id"] == a] == [child, root]
    history.commit(doc, history.snapshot)
    assert [t["kind"] for t in history.session.operations[-1]["targets"]] == ["tree"]
    assert history.session.model_revision == revision
    before = doc.clone()
    for kwargs in ({}, {"parent_id": child}, {"body_id": 0, "before_group": a},
                   {"body_id": body, "before_group": b}, {"body_id": 0, "before_group": 999}):
        with pytest.raises(ValueError):
            doc.reorder_nested_groups([a], **kwargs)
        assert doc == before
    assert decode_document(doc.name, *encode_document(doc)) == doc


def test_reordered_bodies_without_geometry_use_tree_format(tmp_path):
    doc = PartDocument()
    a = "body", doc.add_body()["id"]
    b = "body", doc.add_body()["id"]
    history = History(doc, evaluate(doc))
    draft = history.draft()
    draft.move_to_root([b], before=a)
    revision = history.session.model_revision
    history.commit(draft, history.snapshot)
    assert history.session.model_revision == revision
    assert draft.bodies == doc.bodies
    path = tmp_path / "Bodies.watPart"
    record, _ = save_candidate(history, path, VIEW, None)
    assert record["metadata"]["schema_version"] == 6
    opened, _ = load_history(path)
    assert opened.document.tree_roots() == [MAIN, b, a]
    record["metadata"]["schema_version"] = 5
    with pytest.raises(ValueError, match="needs version 6"):
        validate_record(record)


def test_append_wrap_reorder_delete_and_paste_follow_tree():
    doc = PartDocument()
    g = "group", doc.add_group()["id"]
    a = "body", doc.add_body()["id"]
    h = "group", doc.add_group()["id"]
    b = "body", doc.add_body()["id"]
    assert doc.tree_roots() == [MAIN, g, a, h, b]
    parent = "group", doc.group_sets([g[1], h[1]])["id"]
    assert doc.tree_roots() == [MAIN, parent, a, b]
    doc.move_to_root([b, parent], before=a)
    assert doc.tree_roots() == [MAIN, b, parent, a]
    nested = doc.add_group(body_id=b[1])
    doc.move_to_root([b, ("group", nested["id"])], before=parent)
    assert nested["body_id"] == b[1]
    clip = bodycopy.capture(doc, evaluate(doc), [a[1], b[1]])
    assert [row["id"] for row in clip.bodies] == [b[1], a[1]]
    pasted, snapshot, (c, d) = bodycopy.paste(doc, clip, after=b[1])
    assert pasted.tree_roots() == [MAIN, b, ("body", c), ("body", d), parent, a]
    deleted = Deletion(pasted, snapshot, [("body", d), parent]).draft()
    assert deleted.tree_roots() == [MAIN, b, ("body", c), a]
    assert decode_document(doc.name, *encode_document(deleted)) == deleted


def test_pinned_rows_and_hidden_tools():
    doc = PartDocument()
    a = "body", doc.add_body()["id"]
    b = "body", doc.add_body()["id"]
    g = "group", doc.add_group()["id"]
    doc.move_to_root([g], before=b)
    operation = doc.add_boolean("Add", b[1])
    before = doc.clone()
    assert doc.tree_roots() == [MAIN, a, g]
    for keys, anchor in (([g], MAIN), ([MAIN], None), ([b], None), ([g], b),
                         ([a], a), ([a, ("group", 888)], None)):
        with pytest.raises(ValueError):
            doc.move_to_root(keys, before=anchor)
        assert doc == before
    restored = Deletion(doc, evaluate(doc), [("feature", operation["id"])]).draft()
    assert restored.tree_roots() == [MAIN, a, g, b]


def test_reject_corrupt_tree_and_pin_partbody_in_legacy_parts():
    doc = PartDocument()
    a = "body", doc.add_body()["id"]
    g = "group", doc.add_group()["id"]
    nested = doc.add_group(body_id=0)["id"]
    model, appearance = encode_document(doc)
    model["bodies"].reverse()
    assert decode_document(doc.name, model, appearance).tree_roots() == [MAIN, a, g]
    for ids in ([], [1, 0, 2], [0, 1], [0, 1, 1], [0, 1, nested], [False, 2, 1], [0, 1, 99]):
        with pytest.raises(ValueError):
            decode_document(doc.name, dict(model, tree_order=ids), appearance)
