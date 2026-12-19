"""The real worker, error and warning strips, and opt-in recovery in the desktop viewer."""

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from test_dressup_gui import capture, click, ready, window
from test_rebuild import fillet_pair
from test_rebuild_bottom import before_bottom
from test_rebuild_chain import rounded_top


def start_second(w):
    document = fillet_pair()
    last = document.features[-1]
    prefix = document.before_feature(last["id"])
    # before_feature keeps the original counters for editing. Here we are
    # starting a new feature with the same name as the reference operation.
    prefix.name_counters["EdgeFillet"] -= 1
    w._reset(prefix)
    ready(w)
    w.viewport.set_view("bottom")
    w.part_selection.restore((t["key"], t["first"]) for t in last["targets"])
    w.start_feature("EdgeFillet")
    assert len(w.panel.feature["targets"]) == 3
    assert len(w.dressup_command.overlay.edges) == 5
    return w.panel


def test_rebuild_warning_preview_details_undo_and_normal_reedit(window):
    w = window
    panel = start_second(w)
    warning = w.rebuild_warning
    assert not warning.isVisible()
    click(panel.preview)
    ready(w)
    assert w.preview_active and not w.history.undo_stack
    assert warning.isVisible() and warning.message.isVisible()
    assert "Warning" in warning.title.text() and not warning.error
    assert warning.geometry().top() >= w.viewport.geometry().bottom()
    assert panel.frameGeometry().bottom() < warning.mapToGlobal(warning.rect().topLeft()).y()
    assert not QApplication.activeModalWidget()
    text = warning.message.text()
    assert "EdgeFillet.1" in text and "EdgeFillet.2" in text and "preserved" in text
    capture(w, "joint-preview")
    click(warning.dismiss)
    click(panel.ok)
    ready(w)
    assert not warning.isVisible()
    assert w.state == "Idle" and len(w.history.undo_stack) == 1
    last = w.history.document.features[-1]
    assert last["radius"] == 1 and last["tangent"]
    assert w.history.snapshot["metrics"]["face_count"] == 28

    item = w.items["feature", last["id"]]
    w.part_tree.menu(w.tree.visualItemRect(item).center())
    menu = QApplication.activePopupWidget()
    action = next(a for a in menu.actions() if a.text() == "Rebuild Details")
    QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(action).center())
    assert warning.isVisible() and warning.message.text() == text
    assert "Warning" in warning.title.text()
    w.undo()
    assert not warning.isVisible() and len(w.part_selection.items) == 3
    w.redo()
    assert warning.isVisible()
    w.start_feature("EdgeFillet", last["id"])
    ready(w)
    assert not warning.isVisible()
    w.panel.radius.setValue(.99)
    click(w.panel.ok)
    ready(w)
    assert w.state == "Idle" and not warning.isVisible()
    assert not w.history.snapshot.get("rebuild_diagnostics")


def test_changes_require_explicit_choice_then_commit(window):
    w = window
    panel = start_second(w)
    before = w.history.snapshot
    panel.radius.setValue(1.005)
    click(panel.ok)
    ready(w)
    assert w.rebuild_warning.isVisible()
    assert "Error" in w.rebuild_warning.title.text() and w.rebuild_warning.error
    assert not QApplication.activeModalWidget()
    assert panel.frameGeometry().bottom() < w.rebuild_warning.mapToGlobal(w.rebuild_warning.rect().topLeft()).y()
    assert w.history.snapshot is before and not w.preview_active
    assert not w.history.undo_stack and w.dressup_command.overlay.failed
    assert set(panel.solution_buttons) == {"radius", "tangent"}
    assert not panel.ok.isEnabled() and not panel.preview.isEnabled()
    assert not any(b.isChecked() for b in panel.solution_buttons.values())
    assert panel.feature["radius"] == 1.005 and panel.feature["tangent"]
    capture(w, "recovery-options")

    click(panel.solution_buttons["radius"])
    ready(w)
    assert w.preview_active and not w.rebuild_warning.isVisible()
    assert panel.radius.value() == pytest.approx(.99495)
    assert panel.propagation.currentData() and panel.ok.isEnabled()
    assert w.history.snapshot is before and not w.history.undo_stack
    click(panel.solution_buttons["tangent"])
    ready(w)
    assert w.preview_active and not panel.propagation.currentData()
    assert panel.radius.value() == 1.005
    assert panel.targets.count() == 3 and not w.history.undo_stack
    click(panel.ok)
    ready(w)
    assert len(w.history.undo_stack) == 1
    last = w.history.document.features[-1]
    assert last["radius"] == 1.005 and not last["tangent"]
    assert len(last["targets"]) == 3
    w.undo()
    assert w.history.snapshot is before and len(w.part_selection.items) == 3


def test_changing_input_invalidates_options_and_cancel_discards_preview(window):
    w = window
    w.resize(940, 590)
    panel = start_second(w)
    panel.radius.setValue(1.005)
    click(panel.preview)
    ready(w)
    assert panel.solution_buttons
    notice = w.rebuild_warning
    assert "Error" in notice.title.text() and notice.isVisible()
    assert panel.frameGeometry().bottom() < notice.mapToGlobal(notice.rect().topLeft()).y()
    error_style = notice.styleSheet()
    panel.radius.setValue(1.)
    assert not panel.solution_buttons and not w.rebuild_warning.isVisible()
    assert panel.preview.isEnabled() and not w.dressup_command.overlay.failed
    click(panel.preview)
    ready(w)
    assert w.rebuild_warning.isVisible()
    assert "Warning" in notice.title.text() and notice.styleSheet() != error_style
    click(panel.cancel)
    assert not w.rebuild_warning.isVisible() and not w.history.undo_stack
    assert len(w.part_selection.items) == 3


def test_unresolved_fillet_without_solutions_is_an_error(window):
    w = window
    panel = start_second(w)
    panel.radius.setValue(999.)
    click(panel.preview)
    ready(w)
    notice = w.rebuild_warning
    assert notice.isVisible() and "Error" in notice.title.text()
    assert not panel.solution_buttons and not w.preview_active
    assert not w.history.undo_stack and not QApplication.activeModalWidget()
    click(notice.dismiss)
    assert not notice.isVisible()
    click(panel.cancel)


def test_vertical_after_top_and_side_warnings(window):
    w, view = window, window.viewport
    doc, top = rounded_top()
    w._reset(doc)
    ready(w)
    # Round the entire end face, including its lower boundary.
    face, = [f for f in top["faces"] if f["planar"] and abs(f["frame"]["o"][0] - 100) < 1e-6
             and abs(f["frame"]["u"][0]) + abs(f["frame"]["v"][0]) < 1e-6]
    w.part_selection.restore([(top["topology_keys"]["face"][face["index"]], None)])
    w.start_feature("EdgeFillet")
    assert len(w.dressup_command.overlay.edges) == 5
    click(w.panel.ok)
    ready(w)
    notice = w.rebuild_warning
    assert notice.isVisible() and not notice.error and "EdgeFillet.2" in notice.message.text()
    previous = w.history.snapshot
    assert previous["metrics"]["face_count"] == 23

    # Edge 8 on the sample is the vertical at (0,60). Its tangent continuation
    # lies on two faces owned by EdgeFillet.1, not EdgeFillet.2.
    edge, = [i for i, ref in enumerate(previous["boundary_refs"]) if ref and ref["kind"] == "line"
             and all(abs(p[0]) < 1e-6 and abs(p[1]-60) < 1e-6 for p in ref["points"])]
    w.part_selection.restore([(previous["topology_keys"]["edge"][edge], None)])
    w.start_feature("EdgeFillet")
    panel = w.panel
    assert len(w.dressup_command.overlay.edges) == 2 and panel.targets.count() == 1
    view.camera.position = (-45, 105, 46)
    view.camera.focal_point = (6, 53, 7)
    view.camera.up = (0, 0, 1)
    view.camera.parallel_scale = 13
    view.redraw()
    click(panel.preview)
    ready(w)
    assert w.preview_active and not panel.solution_buttons
    assert notice.isVisible() and not notice.error and "EdgeFillet.3" in notice.message.text()
    assert w.visible_snapshot["metrics"]["face_count"] == 25
    capture(w, "third-round")
    click(panel.preview)
    assert not w.preview_active and not notice.isVisible()
    click(panel.ok)
    ready(w)
    assert w.history.document.features[-1]["tangent"]
    assert w.history.document.features[-1]["radius"] == 1
    assert len(w.history.undo_stack) == 2
    w.undo()
    assert w.history.snapshot is previous
    assert notice.isVisible() and "EdgeFillet.2" in notice.message.text()
    w.redo()
    assert w.history.snapshot["metrics"]["face_count"] == 25


def test_fourth_fillet_on_bottom_face(window):
    w, view = window, window.viewport
    doc, _ = before_bottom()
    w._reset(doc)
    ready(w)
    before = w.history.snapshot
    view.set_view("bottom")
    click(view, view.qt_position([50, 30, 0]))
    assert view.selection.kind == "face"
    w.start_feature("EdgeFillet")
    panel = w.panel
    assert panel.targets.count() == 1 and len(w.dressup_command.overlay.edges) == 10
    view.camera.position = (-45, 105, -40)
    view.camera.focal_point = (20, 46, 2)
    view.camera.up = (0, 0, -1)
    view.camera.parallel_scale = 23
    view.redraw()
    click(panel.preview)
    ready(w)
    assert w.preview_active and w.visible_snapshot["metrics"]["face_count"] == 35
    assert panel.ok.isEnabled() and not panel.solution_buttons and not panel.error.text()
    assert w.rebuild_warning.isVisible() and not w.rebuild_warning.error
    assert "EdgeFillet.4" in w.rebuild_warning.message.text()
    capture(w, "bottom-perimeter")
    click(panel.ok)
    ready(w)
    last = w.history.document.features[-1]
    assert last["radius"] == 1 and last["tangent"] and len(last["targets"]) == 1
    assert w.history.snapshot["metrics"]["face_count"] == 35
    assert len(w.history.undo_stack) == 1
    w.undo()
    assert w.history.snapshot is before
    w.redo()
    assert w.history.snapshot["metrics"]["face_count"] == 35
