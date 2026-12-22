"""Organization leaves geometry history, references and design revision intact."""
import pytest

from watcad import shapesets
from watcad.dependencies import Deletion
from watcad.document import History, PartDocument, evaluate
from watcad.partcodec import decode_document, encode_document
from watcad.partfile import load_history, save_candidate
from watcad.session import validate_record

from test_bodyfile import VIEW


def model():
    doc = PartDocument()
    first = doc.add_group(body_id=0)["id"]
    a, b, c = [("geometry", doc.add_geometry("Point", x=x, y=0, z=4)["id"]) for x in range(3)]
    line = ("geometry", doc.add_geometry("Line", method="two_points",
                                        points=[{"geometry": a[1]}, {"geometry": b[1]}])["id"])
    other = doc.add_group(parent_id=first)["id"]
    return doc, first, other, a, b, c, line


def test_mixed_shape_order_round_trip_delete_and_prefix(tmp_path):
    doc, first, other, a, b, c, line = model()
    history = History(doc, evaluate(doc))
    revision = history.session.model_revision
    snap = history.snapshot
    draft = history.draft()
    shapesets.move(draft, [a, line], first, before=("group", other))
    draft.rename_geometry(line[1], "  始点と終点  ")
    order = [a, line, ("group", other), b, c]
    assert draft.group_children(first) == order
    assert draft.before_feature(line[1]).group_children(first) == [a, ("group", other), b, c]
    assert draft.step_ids() == doc.step_ids()
    history.commit(draft, snap)
    assert history.session.model_revision == revision and history.snapshot is snap
    path = tmp_path / "MixedChildren.watPart"
    record, _ = save_candidate(history, path, VIEW, None)
    assert record["metadata"]["schema_version"] == 7
    record["metadata"]["schema_version"] = 6
    with pytest.raises(ValueError, match="needs version 7"):
        validate_record(record)
    restored, _ = load_history(path)
    assert restored.document.group_children(first) == order
    assert restored.document.geometry(line[1])["name"] == "始点と終点"
    assert restored.snapshot["geometries"][line[1]]["length"] == pytest.approx(1)
    assert restored.document.step_ids() == doc.step_ids()
    removed = Deletion(restored.document, restored.snapshot, [c]).draft()
    assert removed.group_children(first) == order[:-1]
    removed.move_groups([other])
    assert removed.group_children(first) == [a, line, b]
    assert removed.tree_roots() == [("body", 0), ("group", other)]
    assert history.undo() and history.document.group_children(first) == doc.group_children(first)
    assert history.redo() and history.document.group_children(first) == order


def test_wrap_unwrap_in_place_and_inherit_properties():
    doc, first, other, a, b, c, line = model()
    initial = doc.step_ids()
    nested = ("group", other)
    shapesets.move(doc, [a], other)
    assert shapesets.roots(doc, [a, nested, line]) == [nested, line]
    wrap = shapesets.wrap(doc, [nested, b, a])
    assert doc.group_children(first) == [("group", wrap["id"]), c, line]
    assert doc.group_children(wrap["id"]) == [nested, b]
    assert doc.group_children(other) == [a]
    doc.appearance["group", wrap["id"]] = {"color": "#ffffff", "transparency": 30}
    doc.appearance[b] = {"transparency": 70}
    assert shapesets.unwrap(doc, wrap["id"]) == [nested, b]
    assert doc.active_geometry_group_id == first
    assert doc.group_children(first) == [nested, b, c, line]
    assert doc.appearance == {nested: {"color": "#ffffff", "transparency": 30},
                              b: {"color": "#ffffff", "transparency": 70}}
    assert doc.step_ids() == initial
    with pytest.raises(ValueError):
        shapesets.unwrap(doc, first)
    with pytest.raises(ValueError):
        shapesets.move(doc, [("group", first), c], other)
    assert decode_document(doc.name, *encode_document(doc)) == doc


def test_order_by_dependencies_and_move_unshared_parents():
    doc, first, other, a, b, c, line = model()
    nested = "group", other
    shapesets.move(doc, [b], other)
    shapesets.move(doc, [line], first, before=nested)
    assert doc.group_children(first) == [line, nested, a, c]
    doc.set_group_order(first, shapesets.automatic_order(doc, first))
    assert doc.group_children(first) == [nested, a, line, c]
    second = ("geometry", doc.add_geometry("Line", method="two_points", group_id=first,
                                          points=[{"geometry": b[1]}, {"geometry": c[1]}])["id"])
    assert shapesets.with_parents(doc, [line], shared=False) == [a, line]
    assert shapesets.with_parents(doc, [line], shared=True) == [a, b, line]
    assert shapesets.with_parents(doc, [line, second], shared=False) == [a, b, c, line, second]
    # Sibling sets can cross-reference without creating a modeling cycle.
    right = doc.add_group(parent_id=first)["id"]
    shapesets.move(doc, [a, second], right)
    shapesets.move(doc, [line], other)
    with pytest.raises(ValueError, match="Interdependent"):
        shapesets.automatic_order(doc, first)
    doc.payload()


def test_malformed_orders_and_rename_collision():
    doc, first, other, a, b, c, line = model()
    for name in ("", " ", " Point.1 ", "X\0Y"):
        with pytest.raises(ValueError):
            doc.rename_geometry(line[1], name)
    order = [i for _, i in doc.group_children(first)]
    for bad in ([], order[1:], order + [other], [first, *order[1:]], [False, *order[1:]]):
        definition, appearance = encode_document(doc)
        definition["geometry_groups"][0]["child_order"] = bad
        with pytest.raises(ValueError):
            decode_document("Invalid", definition, appearance)


def test_auto_hidden_only_for_whole_inputs_and_undo_preserves_other_view_edits():
    doc = PartDocument()

    def line(p, q):
        return doc.add_geometry("Line", method="two_points", points=[p, q])["id"]

    axis = line([-5, 0, 0], [5, 0, 0])
    cutter = line([0, -4, 0], [0, 4, 0])
    tail = line([0, 0, 0], [4, 4, 0])
    parts = doc.add_geometry("Split", target={"geometry": axis}, cutter={"geometry": cutter}, both=True)["id"]
    h = History(doc, evaluate(doc))
    h.hidden_geometry.add(axis)
    draft = h.draft()
    part = h.snapshot["geometries"][parts]["components"][0]
    draft.add_geometry("Join", elements=[{"geometry": tail}, {"geometry": parts, "component": part["key"]}])
    h.commit(draft, evaluate(draft))
    assert h.hidden_geometry == {tail, axis}
    h.hidden_geometry.add(parts)
    assert h.undo() and h.hidden_geometry == {axis, parts}
    assert h.redo() and h.hidden_geometry == {tail, axis, parts}
    assert h.undo()
    draft = h.draft()
    draft.add_geometry("Split", target={"geometry": cutter}, cutter={"geometry": axis})
    h.commit(draft, evaluate(draft))
    assert h.hidden_geometry == {cutter, axis, parts}
    assert h.undo()
    draft = h.draft()
    draft.add_geometry("Trim", target={"geometry": cutter}, cutter={"geometry": axis}, keep_inputs=True)
    h.commit(draft, evaluate(draft))
    assert h.hidden_geometry == {axis, parts}
