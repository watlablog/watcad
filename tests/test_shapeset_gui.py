"""ShapeSet edits through the specification tree, including visibility and Undo."""
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QInputDialog

from test_geometry_workbench import point, ready, window
from test_part_tree import actions, choose, click, context
from test_shapeset_drag import drag

PART = ("part", None)
MAIN = ("body", 0)


def new_set(w, parent):
    choose(context(w, parent), "New ShapeSet")
    key = "group", w.history.active_geometry_group_id
    assert w.items[key].parent() is w.items[parent]
    return key


@pytest.mark.parametrize("extra", [False, True])
def test_define_parent_body_after_working_in_nested_shapeset(window, extra):
    from watcad import sketch

    w = window
    if extra:
        w.insert_body()
    body = "body", w.active_body_id
    parent = new_set(w, body)
    child = new_set(w, parent)
    point(w, 0, 0, 10)
    history = w.history
    count = len(history.undo_stack)

    def check_work(key):
        assert history.work_object == key
        assert [k for k, row in w.items.items() if row.font(0).underline()] == [key]
        assert w.work_object.text() == "Work object  " + w.items[key].text(0)
        menu = context(w, key)
        assert not actions(menu)["Define In Work Object"].isEnabled()
        menu.close()

    check_work(child)
    choose(context(w, body), "Define In Work Object")
    check_work(body)
    choose(context(w, child), "Define In Work Object")
    check_work(child)
    choose(context(w, body), "Define In Work Object")
    assert len(history.undo_stack) == count
    click(w, ("plane", "XY"))
    w.start_sketch()
    assert w.panel.sketch["body_id"] == body[1]
    sketch.add_rectangle(w.panel.sketch, [0, 0], [12, 8])
    w.finish_sketch()
    ready(w)
    w.start_feature("Pad")
    w.evaluate_feature(True)
    ready(w)
    assert history.document.features[-1]["body_id"] == body[1]
    assert history.snapshot["bodies"][body[1]]["metrics"]["volume"] == pytest.approx(960)
    check_work(body)
    p = point(w, 0, 1, 7)
    assert w.items["geometry", p].parent() is w.items[child]
    check_work(child)
    w.undo()
    check_work(body)
    w.redo()
    check_work(child)


def test_create_rename_group_across_bodies_and_undo(window, monkeypatch):
    w = window
    assert w.group_action.text() == "ShapeSet"
    w.insert_body()
    body = ("body", w.active_body_id)
    main = new_set(w, MAIN)
    assert w.items[main].text(0) == "ShapeSet.1"
    assert w.active_body_id == body[1]
    other = new_set(w, body)
    child = new_set(w, other)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("取付穴の基準", True))
    choose(context(w, other), "Rename...")
    assert w.items[other].text(0) == "取付穴の基準"
    # Do not flatten a selected subtree. The new parent follows the first selection.
    click(w, other)
    click(w, child, Qt.KeyboardModifier.ControlModifier)
    click(w, main, Qt.KeyboardModifier.ControlModifier)
    menu = context(w, other)
    assert "Rename..." not in actions(menu)
    count = len(w.history.undo_stack)
    choose(menu, "Group into New ShapeSet")
    wrap = ("group", w.history.active_geometry_group_id)
    assert len(w.history.undo_stack) == count + 1
    assert w.items[wrap].parent() is w.items[body]
    assert w.items[child].parent() is w.items[other]
    assert all(w.items[k].parent() is w.items[wrap] for k in (main, other))
    assert not w.tree.can_move_sets([wrap], child)
    assert not w.tree.can_move_sets([other], wrap)
    w.undo()
    assert wrap not in w.items
    assert w.items[main].parent() is w.items[MAIN]
    assert w.items[other].parent() is w.items[body]
    w.redo()
    click(w, wrap)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("Design A", True))
    QTest.keyClick(w.tree, Qt.Key.Key_F2)
    assert w.items[wrap].text(0) == "Design A"
    choose(context(w, wrap), "Move to...", w.history.document.name)
    assert w.items[wrap].parent() is w.items[PART]
    assert w.items[child].parent() is w.items[other]


def test_drag_sets_and_body_visibility(window, monkeypatch):
    w = window
    w.group_action.trigger()
    first = ("group", w.history.active_geometry_group_id)
    one = point(w, 0, 0, 12)
    w.group_action.trigger()
    second = ("group", w.history.active_geometry_group_id)
    two = point(w, 10, 0, 2)
    w.tree.rows = w.items
    count = len(w.history.undo_stack)
    events = drag(w.tree, monkeypatch, [first, second], MAIN)
    assert events and events[-1][0]
    assert all(w.items[k].parent() is w.items[MAIN] for k in (first, second))
    assert len(w.history.undo_stack) == count + 1
    assert set(w.viewport.geometry_layer.actors) == {one, two}
    w.part_tree.set_visibility([("geometry", one)], False)
    choose(context(w, MAIN), "Hide")
    assert not w.viewport.geometry_layer.actors
    assert w.part_tree.visibility_states([second]) == {False}
    choose(context(w, MAIN), "Show")
    assert set(w.viewport.geometry_layer.actors) == {two}
    w.undo()
    assert all(w.items[k].parent() is w.items[PART] for k in (first, second))
    assert set(w.viewport.geometry_layer.actors) == {two}
    w.start_geometry("Plane")
    assert not w.tree.can_move_sets([first], MAIN)
    w.escape()


def test_delete_body_with_shapesets(window):
    w = window
    w.insert_body()
    body = ("body", w.active_body_id)
    parent = new_set(w, body)
    child = new_set(w, parent)
    pt = point(w, 2, 3, 4)
    click(w, body)
    w.delete_selected()
    ready(w)
    assert w.delete_dialog is None
    assert not w.history.document.geometry_groups
    assert not w.history.document.geometry_features
    assert body not in w.items
    w.undo()
    assert w.items[child].parent() is w.items[parent]
    assert pt in w.viewport.geometry_layer.actors


def check_root_rows(w, *expected):
    root = w.items[PART]
    keys = [root.child(i).data(0, Qt.ItemDataRole.UserRole) for i in range(root.childCount())]
    assert keys[:3] == [("plane", p) for p in ("XY", "YZ", "ZX")]
    assert keys[3:] == [MAIN, *expected] == w.history.document.tree_roots()


def test_promote_and_interleave_subtrees_by_drag(window, monkeypatch):
    w = window
    w.tree.rows = w.items
    w.insert_body()
    a = ("body", w.active_body_id)
    w.insert_body()
    b = ("body", w.active_body_id)
    parent = new_set(w, MAIN)
    child = new_set(w, parent)
    pt = point(w, 10, 12, 8)
    check_root_rows(w, a, b)
    count = len(w.history.undo_stack)
    for key in (a, parent):
        assert drag(w.tree, monkeypatch, [key], MAIN, edge="top")[1] == (False, None)
    assert not drag(w.tree, monkeypatch, [MAIN], b, edge="bottom")
    assert len(w.history.undo_stack) == count

    drag(w.tree, monkeypatch, [parent], b, edge="top")
    check_root_rows(w, a, parent, b)
    assert w.items[child].parent() is w.items[parent]
    assert w.items["geometry", pt].parent() is w.items[child]
    assert w.history.active_geometry_group_id == child[1] and w.active_body_id == b[1]
    assert len(w.history.undo_stack) == count + 1
    w.undo()
    check_root_rows(w, a, b)
    assert w.items[parent].parent() is w.items[MAIN]
    w.redo()
    check_root_rows(w, a, parent, b)
    drag(w.tree, monkeypatch, [b], MAIN, edge="bottom")
    check_root_rows(w, b, a, parent)
    # A Body may only change position, never join a ShapeSet or another Body.
    assert drag(w.tree, monkeypatch, [a], parent)[1] == (False, None)
    drag(w.tree, monkeypatch, [parent], a)
    check_root_rows(w, b, a)
    assert w.items[parent].parent() is w.items[a]
    drag(w.tree, monkeypatch, [parent], None)
    check_root_rows(w, b, a, parent)
    assert pt in w.viewport.geometry_layer.actors
    drag(w.tree, monkeypatch, [parent, b], a, edge="top")
    check_root_rows(w, b, parent, a)
    assert w.items[child].parent() is w.items[parent]


def test_reorder_within_body_and_drag_multiple_out(window, monkeypatch):
    w = window
    w.tree.rows = w.items
    first, second = new_set(w, MAIN), new_set(w, MAIN)
    w.insert_body()
    other = ("body", w.active_body_id)
    drag(w.tree, monkeypatch, [second], first, edge="top")
    assert w.items[MAIN].child(0) is w.items[second]
    assert w.items[MAIN].child(1) is w.items[first]
    drag(w.tree, monkeypatch, [second], first, edge="bottom")
    assert w.items[MAIN].child(1) is w.items[second]
    w.undo()
    count = len(w.history.undo_stack)
    drag(w.tree, monkeypatch, [first, second], PART)
    check_root_rows(w, other, second, first)
    assert len(w.history.undo_stack) == count + 1
    # Appending the same rows a second time is a no-op.
    assert drag(w.tree, monkeypatch, [first, second], None)[1] == (False, None)
    assert len(w.history.undo_stack) == count + 1
    drag(w.tree, monkeypatch, [first, second], other)
    assert w.items[other].child(0) is w.items[second]
    assert w.items[other].child(1) is w.items[first]
    w.undo()
    check_root_rows(w, other, second, first)
    w.undo()
    check_root_rows(w, other)
    assert w.items[MAIN].child(0) is w.items[second]
