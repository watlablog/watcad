"""Desktop integration for work objects, dependencies and atomic tree commands."""

import os
from pathlib import Path
import time

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QContextMenuEvent, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QDialogButtonBox, QInputDialog, QLabel, QMenu

from watcad import sketch as sk
from watcad.document import PartDocument, rectangle
from gui_helpers import sample_window
from watcad.viewdata import Selection


def ready(window):
    deadline = time.monotonic() + 60
    while window.busy and time.monotonic() < deadline:
        QTest.qWait(20)
    assert window.history and not window.busy, window.statusBar().currentMessage()
    QApplication.processEvents()


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication(["part-tree"])
    win = sample_window()
    win.show()
    ready(win)
    yield win
    for dialog in (win.delete_dialog, win.parents_dialog):
        if dialog:
            dialog.reject()
    destroyed = []
    late_layouts = []
    win.destroyed.connect(lambda: destroyed.append(True))
    win.tree.update_mask = lambda: late_layouts.append(bool(destroyed))
    win.tree.schedule_mask()
    win.close()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    assert destroyed, "Closed viewer still owns native widgets"
    assert not any(late_layouts), "Layout ran after tree destruction"


def capture(window, name, dialog=None):
    if not (directory := os.environ.get("WATCAD_GUI_ARTIFACTS")):
        return
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    QTest.qWait(120)
    image = window.grab()
    if dialog:
        with QPainter(image) as painter:
            painter.drawPixmap(window.width() - dialog.width() - 72, 120, dialog.grab())
    assert image.save(str(path / f"{name}.png"))


def click(window, key, modifiers=Qt.KeyboardModifier.NoModifier):
    tree = window.tree
    row = window.items[key]
    tree.scrollToItem(row)
    QApplication.processEvents()
    rect = tree.visualItemRect(row)
    pos = QPoint(rect.left() + 24, rect.center().y())
    assert tree.itemAt(pos) is row
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, modifiers, pos)
    QApplication.processEvents()
    return pos


def context(window, key):
    tree = window.tree
    item = window.items[key]
    tree.scrollToItem(item)
    rect = tree.visualItemRect(item)
    pos = QPoint(rect.left() + 24, rect.center().y())
    assert tree.itemAt(pos) is item
    target = tree.viewport()
    QTest.mouseClick(target, Qt.MouseButton.RightButton, pos=pos)
    # Synthetic mouse clicks don't always produce a native context event.
    if not QApplication.activePopupWidget():
        event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, target.mapToGlobal(pos))
        QApplication.sendEvent(target, event)
    QApplication.processEvents()
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, QMenu)
    return menu


def actions(menu):
    return {a.text(): a for a in menu.actions() if not a.isSeparator()}


def choose(menu, *path):
    current = menu
    for name in path[:-1]:
        current = actions(current)[name].menu()
    action = actions(current)[path[-1]]
    assert action.isEnabled()
    menu.close()
    action.trigger()
    QApplication.processEvents()


def test_hidden_plane_remains_a_tree_support_and_multiple_planes_share_visibility(window):
    w = window
    w.new_part()
    ready(w)
    view = w.viewport
    view.set_view("top")
    pos = view.qt_position([8, 7, 0])
    xy, yz, zx = (("plane", p) for p in ("XY", "YZ", "ZX"))
    assert view.pick_datum(*pos) == "XY"
    click(w, xy)
    assert w.selected_support == {"plane": "XY"} and view.overlays
    choose(context(w, xy), "Hide")
    assert not view.datums["XY"].visibility and not view.overlays
    assert view.pick_datum(*pos) is None
    assert "Hidden" in w.items[xy].toolTip(0)
    w.preselection._hover(xy)
    assert w.preselection.actor is None
    click(w, yz)
    click(w, xy)
    assert w.selected_support == {"plane": "XY"} and not view.overlays
    w.start_sketch()
    assert w.panel.sketch["support"] == {"plane": "XY"}
    assert not any(actor.visibility for actor in view.datums.values())
    w.cancel_command()
    assert {p for p, actor in view.datums.items() if actor.visibility} == {"YZ", "ZX"}

    click(w, xy)
    click(w, zx, Qt.KeyboardModifier.ShiftModifier)
    menu = context(w, yz)
    assert set(w.part_tree.keys()) == {xy, yz, zx}
    assert set(actions(menu)) == {"Copy", "Show", "Hide"}
    choose(menu, "Hide")
    assert w.history.hidden_planes == {"XY", "YZ", "ZX"} and not view.overlays
    assert not any(actor.visibility for actor in view.datums.values())
    assert not w.history.dirty and not w.history.undo_stack
    QTest.keyClick(w.tree, Qt.Key.Key_Space)
    assert not w.history.hidden_planes and len(view.overlays) == 3
    assert view.pick_datum(*pos) == "XY"
    QTest.keyClick(w.tree, Qt.Key.Key_Space)
    assert not view.overlays and view.pick_datum(*pos) is None
    # A right-click outside the selection acts on that row alone.
    menu = context(w, ("body", 0))
    assert w.part_tree.keys() == [("body", 0)]
    assert "Define In Work Object" in actions(menu)
    menu.close()
    click(w, xy)
    choose(context(w, xy), "Show")
    assert w.history.hidden_planes == {"YZ", "ZX"} and view.datums["XY"].visibility


def test_visibility_does_not_choose_support_or_interrupt_sketch(window):
    w = window
    plane, body = ("plane", "YZ"), ("body", 0)
    sketch = ("sketch", w.history.document.sketches[-1]["id"])
    w.items[sketch].parent().setExpanded(True)
    w.start_sketch()
    choose(context(w, plane), "Hide")
    assert w.state == "AwaitSupport" and w.selected_support is None
    click(w, ("plane", "XY"))
    editor = w.panel
    sk.add_rectangle(editor.sketch, [4, 5], [11, 23])
    before = editor.sketch.copy()
    choose(context(w, plane), "Show")
    choose(context(w, sketch), "Show")
    for action, shown in (("Hide", False), ("Show", True)):
        choose(context(w, body), action)
        assert (w.viewport.data is not None) == shown
        assert (sketch[1] in w.sketch_display.actors) == shown
        assert {p for p, a in w.viewport.datums.items() if a.visibility} == {"YZ"}
        assert w.panel is editor and editor.sketch == before
    choose(context(w, sketch), "Hide")
    choose(context(w, plane), "Hide")
    w.finish_sketch()
    ready(w)
    assert w.state == "Idle" and w.history.hidden_planes == {"YZ"}
    assert sketch[1] not in w.sketch_display.actors
    assert w.history.document.sketches[-1]["id"] == before["id"]


def test_visibility_during_feature_reference_pick_and_preview(window):
    w = window
    pad = w.history.document.features[0]
    w._edit_item(w.items["feature", pad["id"]])
    panel = w.panel
    panel.set_target("direction")
    ready(w)
    reference = panel.reference()
    choose(context(w, ("plane", "XY")), "Hide")
    assert panel.target == "direction" and panel.reference() == reference
    panel.set_target("")
    panel.length.setValue(13)
    w.evaluate_feature(False)
    ready(w)
    preview = w.manager.active.source_snapshot
    for action, shown in (("Hide", False), ("Show", True)):
        menu = context(w, ("body", 0))
        assert set(actions(menu)) == {action}
        choose(menu, action)
        assert w.panel is panel and w.preview_active and panel.length.value() == 13
        assert w.manager.active.source_snapshot is preview and (w.viewport.data is not None) == shown
    w.cancel_command()
    assert not w.history.dirty


def test_visibility_during_fillet_preserves_targets_and_guides(window):
    w = window
    w.part_selection.pick(("edge", 16))
    w.start_feature("EdgeFillet")
    command = w.dressup_command
    edges = set(command.overlay.edges)
    assert edges
    choose(context(w, ("body", 0)), "Hide")
    assert not command.overlay.edges
    w.panel.radius.setValue(.5)
    assert w.panel.ok.isEnabled()
    choose(context(w, ("body", 0)), "Show")
    assert set(command.overlay.edges) == edges and w.panel.radius.value() == .5
    w.cancel_command()


def test_multi_body_tree_menu_unifies_each_property_and_preserves_selection(window, monkeypatch):
    w = window
    doc = PartDocument()
    a, b = (("body", doc.add_body()["id"]) for _ in range(2))
    for j, owner in enumerate((0, a[1], b[1])):
        profile = doc.add_sketch({"plane": "XY"}, [rectangle(30*j, 0, 12, 10)], body_id=owner)
        doc.add_feature("Pad", profile["id"])
    doc.appearance = {a: {"color": "#123456", "transparency": 5},
                      b: {"color": "#652342", "transparency": 60}}
    w._reset(doc)
    ready(w)
    click(w, b)
    choose(context(w, b), "Hide")
    click(w, a)
    click(w, b, Qt.KeyboardModifier.ControlModifier)
    menu = context(w, a)
    assert w.part_tree.ordered_bodies() == [a[1], b[1]]
    options = actions(menu)
    assert {"Copy", "Hide", "Show", "Color", "Transparency", "Reset Property", "Delete"} <= options.keys()
    assert not {"Define In Work Object", "Properties", "Parents/Children...", "Paste..."} & options.keys()
    assert set(actions(options["Boolean Operations"].menu())) == {"Add", "Remove", "Assemble"}
    assert w.selected_key is None and w.selection_label.text() == "2 selected"
    choose(menu, "Hide")
    assert w.hidden_bodies == {a[1], b[1]} and set(w.part_tree.keys()) == {a, b}
    assert {f["body_id"] for f in w.visible_snapshot["faces"]} == {0}
    assert not w.history.dirty and not w.history.undo_stack
    QTest.keyClick(w.tree, Qt.Key.Key_Space)
    assert not w.hidden_bodies and set(w.part_tree.keys()) == {a, b}
    assert {f["body_id"] for f in w.visible_snapshot["faces"]} == {0, a[1], b[1]}
    bar = w.appearance
    assert bar.color.text() == "Mixed" and bar.percent.text() == "Mixed"
    bar.target.setCurrentIndex(bar.target.findData(0))
    menu = context(w, b)
    for label in ("Color", "Transparency"):
        assert not actions(actions(menu)[label].menu())["Mixed"].isEnabled()
    choose(menu, "Color", "Blue")
    assert bar.target.currentData() is None and bar.percent.text() == "Mixed"
    colored = w.history.document.appearance
    assert colored == {a: {"color": "#3d82e0", "transparency": 5},
                       b: {"color": "#3d82e0", "transparency": 60}}
    choose(context(w, a), "Transparency", "50%")
    assert bar.percent.value() == 50 and len(w.history.undo_stack) == 2
    assert all(w.history.document.appearance[k] == {"color": "#3d82e0", "transparency": 50}
               for k in (a, b))
    monkeypatch.setattr(QInputDialog, "getInt", lambda *args: (73, True))
    choose(context(w, a), "Transparency", "Custom...")
    assert all(w.history.document.appearance[k]["transparency"] == 73 for k in (a, b))
    choose(context(w, b), "Reset Property")
    assert not w.history.document.appearance
    w.undo()
    assert all(w.history.document.appearance[k]["transparency"] == 73 for k in (a, b))
    w.undo()
    w.undo()
    assert w.history.document.appearance == colored
    w.undo()
    assert w.history.document.appearance == doc.appearance


def test_mixed_tree_rows_offer_only_shared_commands(window):
    w = window
    body = ("body", 0)
    plane = ("plane", "XY")
    sketch = ("sketch", w.history.document.sketches[0]["id"])
    feature = ("feature", w.history.document.features[0]["id"])
    click(w, body)
    click(w, sketch, Qt.KeyboardModifier.ControlModifier)
    menu = context(w, body)
    assert set(actions(menu)) == {"Copy", "Show", "Hide", "Color", "Transparency", "Reset Property"}
    choose(menu, "Show")
    assert sketch[1] in w.sketch_display.actors
    click(w, plane, Qt.KeyboardModifier.ControlModifier)
    menu = context(w, sketch)
    assert set(actions(menu)) == {"Copy", "Hide"}
    choose(menu, "Hide")
    assert not w.viewport.datums["XY"].visibility and not w.sketch_display.visible[sketch[1]]
    assert w.hidden_bodies == {0} and not w.appearance.color.isEnabled()
    assert set(w.part_tree.keys()) == {plane, sketch, body}
    choose(context(w, plane), "Show")
    assert w.viewport.datums["XY"].visibility and sketch[1] in w.sketch_display.actors
    assert not w.hidden_bodies and w.active_body_id == 0
    click(w, feature)
    click(w, sketch, Qt.KeyboardModifier.ControlModifier)
    menu = context(w, sketch)
    assert set(actions(menu)) == {"Copy", "Delete"}
    menu.close()


def test_multiple_bodies_respect_boolean_work_context(window):
    doc = PartDocument()
    owner = doc.add_body()["id"]
    for i in (0, owner):
        profile = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 10, 10)], body_id=i)
        doc.add_feature("Pad", profile["id"], length=12 if i else 6)
    doc.add_boolean("Add", owner)
    w = window
    w._reset(doc)
    ready(w)
    parent, tool = ("body", 0), ("body", owner)
    click(w, parent)
    click(w, tool, Qt.KeyboardModifier.ControlModifier)
    menu = context(w, parent)
    assert not {"Hide", "Show", "Boolean Operations"} & actions(menu).keys()
    menu.close()
    w.define_in_work_object(owner)
    click(w, tool)
    click(w, parent, Qt.KeyboardModifier.ControlModifier)
    choose(context(w, tool), "Show")
    ready(w)
    assert w.visible_snapshot["bodies"][0]["metrics"]["volume"] == pytest.approx(600)
    assert set(w.part_tree.keys()) == {parent, tool}
    assert {f["body_id"] for f in w.visible_snapshot["faces"]} == {0, owner}
    QTest.keyClick(w.tree, Qt.Key.Key_Space)
    assert not w.visible_snapshot["faces"]
    assert w.manager.active.work_parent is None and w.active_body_id == owner
    assert not w.history.dirty and not w.history.undo_stack


def select_top(window):
    top = next(f for f in window.visible_snapshot["faces"] if f["planar"] and f["role"] == 2)
    window.viewport.select(Selection(window.viewport.generation, "face", top["index"]))
    QApplication.processEvents()
    return top


def visible_row(window, item):
    # itemAt alone still finds a row clipped by the transparent tree's mask.
    # Do not scroll or resize here: both can accidentally repair a stale mask.
    tree = window.tree
    rect = tree.visualItemRect(item)
    assert rect.isValid()
    pos = QPoint(rect.left() + 24, rect.center().y())
    assert tree.itemAt(pos) is item
    assert tree.mask().contains(tree.viewport().mapTo(tree, pos)), item.text(0)
    assert window.childAt(tree.viewport().mapTo(window, pos)) is tree.viewport()
    return pos


@pytest.mark.parametrize("dismiss", ["Close", "Escape", "titlebar"])
def test_dependency_highlight_keeps_following_tree_rows_clickable(window, dismiss):
    w, tree = window, window.tree
    pad_key, pocket_key = [("feature", f["id"]) for f in w.history.document.features]
    pad, pocket = w.items[pad_key], w.items[pocket_key]
    assert not pad.isExpanded()
    w.part_tree.menu(click(w, pad_key))
    menu = QApplication.activePopupWidget()
    action = next(a for a in menu.actions() if a.text() == "Parents/Children...")
    QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(action).center())
    dialog = w.parents_dialog
    assert QTest.qWaitForWindowExposed(dialog)
    parents = dialog.parents
    row = parents.item(0)
    assert row.data(Qt.ItemDataRole.UserRole) == ("sketch", w.history.document.sketches[0]["id"])
    QTest.mouseClick(parents.viewport(), Qt.MouseButton.LeftButton, pos=parents.visualItemRect(row).center())
    QApplication.processEvents()
    assert pad.isExpanded()
    visible_row(w, pocket)
    if dismiss == "Escape":
        # Following the support link reveals Sketch.2 under Pocket.1 too.
        for column in (dialog.children, parents):
            pos = column.visualItemRect(column.item(0)).center()
            QTest.mouseClick(column.viewport(), Qt.MouseButton.LeftButton, pos=pos)
        QApplication.processEvents()
        assert pocket.isExpanded()
        visible_row(w, pocket.child(0))
    if dismiss == "Close":
        button = dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Close)
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    elif dismiss == "Escape":
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
    else:
        dialog.close()
    QApplication.processEvents()
    assert w.parents_dialog is None and not w.delete_action.isEnabled()
    pos = visible_row(w, pocket)
    assert not tree.mask().contains(QPoint(16, tree.height() - 20))
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=pos)
    QApplication.processEvents()
    assert w.selected_key == pocket_key
    assert not w.history.dirty and not w.history.undo_stack


def test_face_selection_reveals_rows_inside_collapsed_body(window):
    body = window.items["body", 0]
    body.setExpanded(False)
    QApplication.processEvents()
    assert not window.tree.visualItemRect(body.child(0)).isValid()
    select_top(window)
    assert body.isExpanded() and not window.delete_action.isEnabled()
    for i in range(body.childCount()):
        visible_row(window, body.child(i))


def test_linked_owners_never_join_a_tree_delete(window):
    w, view = window, window.viewport
    top = select_top(w)
    pad = ("feature", top["feature"])
    pocket = ("feature", w.history.document.features[1]["id"])
    # Pick the hole walls themselves. Rims shared with the pad link to the body.
    walls = [Selection(view.generation, "face", f["index"])
             for f in view.snapshot["faces"] if f["feature"] == pocket[1]]
    assert view.select_many([view.selection, *walls[:2]])
    QApplication.processEvents()
    assert len(w.part_selection.items) == 3 and w.tree.linked_keys == {pad, pocket}
    assert not w.part_tree.keys()
    assert w.part_tree.linked and not w.delete_action.isEnabled()
    QTest.keyClick(w.tree, Qt.Key.Key_Delete)
    assert w.delete_dialog is None and len(w.history.document.features) == 2
    click(w, pocket, Qt.KeyboardModifier.ControlModifier)
    assert w.part_tree.keys() == [pocket] and w.part_tree.deletable()
    assert not w.tree.linked_keys
    assert not w.part_selection.items and not view.selections
    QTest.keyClick(w.tree, Qt.Key.Key_Delete)
    ready(w)
    assert [f["id"] for f in w.history.document.features] == [top["feature"]]


def test_active_body_controls_new_work_and_editing_preserves_it(window):
    w = window
    w.part_tree.menu(click(w, ("part", None)))
    menu = QApplication.activePopupWidget()
    assert [action.text() for action in menu.actions()] == ["Copy", "Paste...", "Apply Material", "Properties"]
    assert menu.actions()[0].isEnabled()
    assert not menu.actions()[1].isEnabled()
    menu.close()
    insert = next(action.menu() for action in w.menuBar().actions() if action.text() == "Insert")
    next(action for action in insert.actions() if action.text() == "Body").trigger()
    owner = w.active_body_id
    assert owner != 0 and w.items["body", owner].font(0).underline()
    assert w.items["body", owner].text(0) == "Body.2"
    assert w.history.snapshot["bodies"][owner]["metrics"] is None
    click(w, ("body", 0))
    assert w.active_body_id == owner
    click(w, ("sketch", w.history.document.sketches[0]["id"]))
    assert w.delete_action.isEnabled()
    top = select_top(w)
    assert not w.delete_action.isEnabled()
    QTest.keyClick(w.tree, Qt.Key.Key_Delete)
    assert w.delete_dialog is None and w.selected_support["feature"] == top["feature"]
    w.start_sketch()
    assert w.panel.sketch["body_id"] == owner
    sk.add_rectangle(w.panel.sketch, [28, 15], [64, 42])
    w.finish_sketch()
    ready(w)
    sid = w.history.document.sketches[-1]["id"]
    assert w.selected_key == ("sketch", sid)
    w.start_feature("Pad")
    assert w.panel.sketch.currentData() == sid
    w.panel.length.setValue(18)
    w.evaluate_feature(True)
    ready(w)
    assert w.state == "Idle", w.statusBar().currentMessage()
    assert w.history.snapshot["bodies"][owner]["metrics"]["volume"] == pytest.approx(36 * 27 * 18)
    assert w.history.snapshot["bodies"][0]["metrics"]["volume"] == pytest.approx(58869.026645)
    w.viewport.fit()
    click(w, ("body", owner))
    capture(w, "body-tree")
    QTest.keyClick(w.tree, Qt.Key.Key_Space)
    assert owner in w.hidden_bodies and all(f["body_id"] == 0 for f in w.visible_snapshot["faces"])
    QTest.keyClick(w.tree, Qt.Key.Key_Space)
    assert not w.hidden_bodies
    w._edit_item(w.items["feature", top["feature"]])
    assert w.panel.body_label.text() == "PartBody"
    w.panel.length.setValue(15)
    w.evaluate_feature(True)
    ready(w)
    assert w.history.snapshot["frames"][sid]["o"][2] == pytest.approx(15)
    assert w.active_body_id == owner
    w.show_parents(("feature", top["feature"]))
    dialog = w.parents_dialog
    assert any("Body.2" in dialog.children.item(i).text() for i in range(dialog.children.count()))
    capture(w, "parents", dialog)
    row = dialog.children.item(0)
    pos = dialog.children.visualItemRect(row).center()
    QTest.mouseClick(dialog.children.viewport(), Qt.MouseButton.LeftButton, pos=pos)
    target = row.data(Qt.ItemDataRole.UserRole)
    assert w.selected_key == target and w.viewport.overlays
    QTest.mouseDClick(dialog.children.viewport(), Qt.MouseButton.LeftButton, pos=pos)
    assert dialog.key == target
    dialog.reject()
    assert not w.viewport.overlays and not w.sketch_display.visible[sid]
    assert w.active_body_id == owner


def test_hidden_target_is_revealed_and_delete_cannot_escape_the_tree(window):
    w = window
    w.insert_body()
    second = w.active_body_id
    w.toggle_body(second)
    assert second in w.hidden_bodies
    click(w, ("plane", "XY"))
    w.start_sketch()
    assert second not in w.hidden_bodies
    assert not w.body_action.isEnabled() and not w.delete_action.isEnabled()
    w.cancel_command()
    top = select_top(w)
    assert not w.part_tree.deletable()
    click(w, ("feature", top["feature"]))
    assert w.part_tree.deletable() and w.selected_support is None
    w.start_feature("Pad")
    QTest.keyClick(w.tree, Qt.Key.Key_Delete)
    assert w.delete_dialog is None
    w.cancel_command()


def test_work_object_and_multi_body_delete(window):
    w = window
    w.insert_body()
    second = w.active_body_id
    w.insert_body()
    third = w.active_body_id
    body2, body3 = ("body", second), ("body", third)
    pos = click(w, body2)
    w.part_tree.menu(pos)
    menu = QApplication.activePopupWidget()
    action = next(a for a in menu.actions() if a.text() == "Define In Work Object")
    action.trigger()
    menu.close()
    assert w.active_body_id == second
    for protected in (("body", 0), ("part", None), ("plane", "XY")):
        click(w, protected)
        assert not w.delete_action.isEnabled()
    click(w, body2)
    click(w, body3, Qt.KeyboardModifier.ShiftModifier)
    assert set(w.part_tree.keys()) == {body2, body3}
    QTest.keyClick(w.tree, Qt.Key.Key_Backspace)
    assert w.delete_dialog is None
    ready(w)
    assert len(w.history.document.bodies) == 1 and w.active_body_id == 0
    w.undo()
    assert len(w.history.document.bodies) == 3 and w.active_body_id == second
    click(w, body2)
    click(w, body3, Qt.KeyboardModifier.ControlModifier)
    assert set(w.part_tree.keys()) == {body2, body3}
    w.delete_action.trigger()
    assert w.delete_dialog is None
    ready(w)
    assert len(w.history.document.bodies) == 1 and w.active_body_id == 0
    w.undo()
    assert len(w.history.document.bodies) == 3 and w.active_body_id == second
    w.redo()
    assert len(w.history.document.bodies) == 1 and w.active_body_id == 0


def test_populated_body_is_deleted_silently_if_other_bodies_survive(window):
    doc = PartDocument()
    other = doc.add_body()["id"]
    for owner in (0, other):
        profile = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 20, 10)], body_id=owner)
        pad = doc.add_feature("Pad", profile["id"])
        top = doc.add_sketch({"feature": pad["id"], "role": 2}, [rectangle(4, 2, 6, 5)], body_id=owner)
        doc.add_feature("Pocket", top["id"], through_all=True)
    window._reset(doc)
    ready(window)
    window.define_in_work_object(other)
    click(window, ("body", other))
    QTest.keyClick(window.tree, Qt.Key.Key_Delete)
    assert window.delete_dialog is None
    ready(window)
    assert window.delete_dialog is None and window.active_body_id == 0
    assert window.history.document.sketches == doc.sketches[:2]
    assert window.history.document.features == doc.features[:2]
    window.undo()
    assert window.history.document == doc and window.active_body_id == other
    assert not window.history.undo_stack


def test_later_operation_can_rebuild_without_confirmation(window):
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 12, 8)])
    first = doc.add_feature("Pad", profile["id"])
    last = doc.add_feature("Pad", profile["id"], reverse=True, length=5)
    window._reset(doc)
    ready(window)
    click(window, ("feature", first["id"]))
    window.delete_selected()
    assert window.delete_dialog is None
    ready(window)
    assert window.delete_dialog is None and window.history.document.features == [last]
    assert window.history.snapshot["metrics"]["volume"] == pytest.approx(480)
    window.undo()
    assert window.history.document == doc


def test_pocket_delete_releases_input_and_cancel_drops_pending_rebuild(window):
    w = window
    original = w.history.document
    pocket = original.features[1]
    key = ("feature", pocket["id"])
    click(w, key)
    QTest.keyClick(w.tree, Qt.Key.Key_Delete)
    assert w.delete_dialog is None and w.busy
    w.escape()
    assert not w.busy and w.state == "Idle" and w.history.document is original
    click(w, key)
    w.delete_selected()
    assert w.delete_dialog is None
    ready(w)
    assert w.delete_dialog is None
    assert len(w.history.document.features) == 1 and w.history.document.sketches == original.sketches
    assert pocket["sketch_id"] in w.sketch_display.actors
    capture(w, "pocket-kept")
    w.undo()
    assert w.history.document == original and not w.sketch_display.visible[pocket["sketch_id"]]
    assert not w.history.undo_stack


def test_pad_delete_resolves_support_and_missing_stock(window):
    w = window
    original = w.history.document
    pad, pocket = original.features
    sid = pocket["sketch_id"]
    frame = w.history.snapshot["frames"][sid]
    click(w, ("feature", pad["id"]))
    QTest.keyClick(w.tree, Qt.Key.Key_Delete)
    dialog = w.delete_dialog
    assert len(dialog.plan.issues) == 2 and not dialog.delete_button.isEnabled()
    assert dialog.delete_button.text() == "Delete" and not dialog.cancel.isDefault()
    QTest.keyClick(dialog.issues, Qt.Key.Key_Return)
    assert not w.busy and w.history.document is original and w.delete_dialog is dialog
    capture(w, "delete", dialog)
    dialog.isolate.click()
    dialog.reset.click()
    dialog.cancel.click()
    assert w.history.document is original and not w.history.undo_stack
    w.delete_selected()
    dialog = w.delete_dialog
    assert dialog.isolate.isEnabled()
    dialog.isolate.click()
    assert not dialog.isolate.isEnabled() and not dialog.delete_button.isEnabled()
    dialog.delete_dependent.click()
    assert dialog.delete_button.isEnabled() and dialog.delete_button.isDefault()
    capture(w, "isolate", dialog)
    dialog.summary.setFocus()
    QTest.keyClick(dialog.summary, Qt.Key.Key_Return)
    assert w.busy and not dialog.delete_button.isEnabled()
    QTest.keyClick(dialog, Qt.Key.Key_Return)
    ready(w)
    assert not w.history.document.features and len(w.history.document.sketches) == 2
    assert w.history.document.sketch(sid)["support"] == {"isolated": frame}
    assert w.history.snapshot["frames"][sid] == frame
    assert set(w.sketch_display.actors) == {s["id"] for s in original.sketches}
    capture(w, "isolated-result")
    w.undo()
    assert w.history.document == original and not w.history.undo_stack
    w.redo()
    assert not w.history.document.features


def test_invalid_rebuild_stays_tentative_until_resolved(window):
    doc = PartDocument()
    for x in (0, 8):
        profile = doc.add_sketch({"plane": "XY"}, [rectangle(x, 0, 10, 10)])
        doc.add_feature("Pad", profile["id"])
    # Disconnected pads are valid. Removing the extension instead leaves
    # this pocket entirely outside the surviving material.
    pocket = doc.add_sketch({"plane": "XY"}, [rectangle(12, 2, 3, 4)])
    doc.add_feature("Pocket", pocket["id"], reverse=True, length=4)
    window._reset(doc)
    ready(window)
    click(window, ("feature", doc.features[1]["id"]))
    window.delete_selected()
    assert window.delete_dialog is None and window.busy
    ready(window)
    dialog = window.delete_dialog
    assert dialog.isVisible() and not dialog.delete_button.isEnabled()
    assert dialog.plan.issues[0].key == ("feature", doc.features[2]["id"])
    assert window.history.document == doc and not window.history.undo_stack
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert window.delete_dialog is None and window.history.document == doc
    window.delete_selected()
    ready(window)
    dialog = window.delete_dialog
    dialog.delete_dependent.click()
    dialog.cancel.setFocus()
    assert dialog.delete_button.isDefault() and not dialog.cancel.isDefault()
    QTest.keyClick(dialog.cancel, Qt.Key.Key_Enter, Qt.KeyboardModifier.KeypadModifier)
    ready(window)
    assert len(window.history.document.features) == 1
    assert window.history.document.sketches == doc.sketches
    window.undo()
    assert window.history.document == doc


def test_delete_body_with_construction_line_keeps_reversed_pad(window):
    w = window
    doc = PartDocument()
    owner = doc.add_body()["id"]
    source = sk.normalize(doc.add_sketch({"plane": "ZX"}, [], body_id=owner))
    doc.sketches[0] = source
    _, eid = sk.add_line(source, [0, 0], [4, 3], construction=True, auto=False)
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 10, 10)])
    ref = {"kind": "line", "sketch_id": source["id"], "entity_id": eid}
    pad = doc.add_feature("Pad", profile["id"], reverse=True, direction_ref=ref)
    w._reset(doc)
    ready(w)
    w.define_in_work_object(owner)
    w.properties(owner)
    dialog = next(d for d in w.findChildren(QDialog) if d.windowTitle() == "Part Properties")
    chooser = dialog.findChild(QComboBox)
    assert chooser.currentData() == owner
    assert "No solid" in [label.text() for label in dialog.findChildren(QLabel)]
    chooser.setCurrentIndex(chooser.findData(0))
    assert "Valid connected solid" in [label.text() for label in dialog.findChildren(QLabel)]
    dialog.close()
    w.show_parents(("feature", pad["id"]))
    w.parents_dialog.show_key(("sketch", source["id"]))
    assert w.viewport.overlays and source["id"] not in w.sketch_display.actors
    w.parents_dialog.reject()
    click(w, ("body", owner))
    w.delete_action.trigger()
    dialog = w.delete_dialog
    assert dialog.plan.issues[0].key == ("feature", pad["id"])
    dialog.isolate.click()
    dialog.delete_button.click()
    dialog.cancel.click()
    assert not w.busy and w.history.document == doc and not w.history.undo_stack
    w.delete_selected()
    dialog = w.delete_dialog
    dialog.isolate.click()
    dialog.delete_button.click()
    ready(w)
    assert w.active_body_id == 0
    assert w.history.snapshot["metrics"]["centroid"] == pytest.approx([2, 5, -4])
    assert w.history.document.features[0]["direction_ref"]["kind"] == "isolated"
    w.undo()
    assert w.active_body_id == owner and w.history.document == doc
    # Selecting both ends of the reference leaves no broken dependency.
    click(w, ("body", owner))
    click(w, ("feature", pad["id"]), Qt.KeyboardModifier.ControlModifier)
    w.delete_action.trigger()
    assert w.delete_dialog is None
    ready(w)
    assert w.delete_dialog is None and w.history.document.sketches == [profile]
    assert not w.history.document.features and w.active_body_id == 0
    w.undo()
    assert w.history.document == doc and not w.history.undo_stack
