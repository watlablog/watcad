"""Multi-document integration with real Qt actions, viewports and the modeling process."""

import os
from pathlib import Path
import shutil
import sys

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QListWidget, QMessageBox, QPushButton, QToolButton

from test_file_gui import choose, ready, save
from watcad.branding import application_icon
from watcad.document import History, PartDocument, evaluate, sample_document
from watcad.partfile import save_candidate
from watcad.storage import read_part
from watcad.ui import ViewerWindow


@pytest.fixture
def window(monkeypatch):
    app = QApplication.instance() or QApplication(["watcad-documents"])
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda kind, exc, tb: errors.append(exc))
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Cancel)
    w = ViewerWindow()
    w.show()
    ready(w)
    yield w
    if w in app.topLevelWidgets():
        ready(w)
        if w.panel:
            w.cancel_command()
        w.confirm_discard = lambda: True
        w.files.confirm_modified = lambda keys: []
        w.close()
    app.processEvents()
    assert not errors


def part(path, *, style="edges", scale=54, empty=False):
    doc = PartDocument() if empty else sample_document()
    history = History(doc, evaluate(doc))
    view = dict(active_body=0, hidden_bodies=[], visible_sketches=[], style=style,
                position=[50., 30., 150.], focal_point=[50., 30., 5.], up=[0., 1., 0.],
                parallel_scale=scale, rotation_center=[50., 30., 5.])
    save_candidate(history, path, view, None)
    return path


def capture(w, name):
    if folder := os.environ.get("WATCAD_GUI_ARTIFACTS"):
        Path(folder).mkdir(exist_ok=True, parents=True)
        assert w.grab().save(str(Path(folder) / f"{name}.png"))


def test_application_icon_sizes_and_menu_defaults(window):
    icon = application_icon()
    assert {s.width() for s in icon.availableSizes()} == {16, 32, 64, 128, 256, 512, 1024}
    window.setWindowIcon(icon)
    assert window._action("Text only", lambda: None).icon().isNull()
    assert not window.sketch_action.icon().isNull()


def test_blank_new_close_reopen_and_most_recent_document(window):
    w = window

    def check_blank():
        assert not w.documents and w.active_key is None and w.history is None
        assert w.isVisible() and w.workspace.tabs.count() == 0
        assert not w.style_palette.opener.property("activeTool")
        assert not w.selection_label.text() and w.statusBar().currentMessage() == "Ready"
        assert all(a.isEnabled() for a in (w.new_action, w.open_action, w.sample_action))
        assert not any(a.isEnabled() for a in (
            w.save_action, w.save_as_action, w.close_action, w.close_all_action,
            w.undo_action, w.redo_action, w.sketch_action, w.body_action, w.mode_combo,
            w.feature_palette.opener, w.style_palette.opener, w.appearance.color))

    check_blank()
    assert w.close_action.shortcut() == QKeySequence(QKeySequence.StandardKey.Close)
    assert not w.workspace.windowed
    capture(w, "blank")
    w.new_action.trigger()
    ready(w)
    assert w.history.document.name == "Part1" and not w.history.document.features
    first = w.active_key
    w.insert_body()
    w.new_action.trigger()
    ready(w)
    second = w.active_key
    assert w.history.document.name == "Part2" and w.documents[first].history.dirty
    w.sample_action.trigger()
    ready(w)
    third = w.active_key
    assert len(w.history.document.features) == 2 and w.workspace.tabs.count() == 3
    w.activate_document(first)
    w.activate_document(third)
    w.close_action.trigger()
    assert w.active_key == first and list(w.documents) == [first, second]
    w.undo_action.trigger()
    assert not w.history.dirty
    w.close_all_action.trigger()
    check_blank()
    w.sample_action.trigger()
    ready(w)
    assert w.viewport.isValid() and w.history.snapshot["metrics"]
    w.close_action.trigger()
    check_blank()


def test_open_queue_deduplicates_and_reports_failure_without_dropping_later_files(window, tmp_path, monkeypatch):
    w = window
    a = part(tmp_path / "First.watPart", style="soft")
    b = part(tmp_path / "Second.WATPART", style="wireframe", scale=88)
    bad = tmp_path / "Broken.watPart"
    bad.write_bytes(b"invalid")
    paths = [bad, a, a, tmp_path / "Missing.watPart", b]
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *args, **kw: (list(map(str, paths)), ""))
    w.open_action.trigger()
    ready(w)
    first, second = w.documents.values()
    assert [d.history.session.path for d in (first, second)] == [a, b]
    assert w.active_key == second.key
    assert w.rebuild_warning.error
    message = w.rebuild_warning.message.text()
    assert bad.name in message and "Missing.watPart" in message
    assert first.viewport.render_style == second.viewport.render_style == "soft"
    assert first.viewport.camera.parallel_scale == 54 and second.viewport.camera.parallel_scale == 88
    w.insert_body()
    w.files.open_paths([a])
    ready(w)
    assert w.active_key == first.key and len(w.documents) == 2 and second.history.dirty
    w.files.open_paths([b])
    ready(w)
    assert w.history is second.history and w.history.dirty and len(w.history.document.bodies) == 2
    w.style_palette.buttons["wireframe"].defaultAction().trigger()
    assert first.viewport.render_style == second.viewport.render_style == "wireframe"
    assert not first.history.dirty
    w.undo()
    w.close_all_action.trigger()
    assert not w.documents
    w.files.open_paths([a])
    ready(w)
    assert w.viewport.render_style == "wireframe"
    w.save_action.trigger()
    ready(w)
    assert read_part(a)[0]["view_state"]["style"] == "wireframe"


def test_same_identity_different_paths_and_save_as_open_target(window, tmp_path, monkeypatch):
    w = window
    original = part(tmp_path / "Bracket.watPart")
    duplicate = tmp_path / "Copy" / original.name
    duplicate.parent.mkdir()
    shutil.copyfile(original, duplicate)
    w.files.open_paths([original, duplicate])
    ready(w)
    a, b = w.documents.values()
    assert a.key != b.key and a.history.session.document_id == b.history.session.document_id
    assert w.rebuild_warning.isVisible() and not w.rebuild_warning.error
    assert "ID" in w.rebuild_warning.message.text()
    assert w.active_key == b.key
    w.insert_body()
    choose(monkeypatch, original)
    monkeypatch.setattr(w.files, "confirm_replace", lambda path: pytest.fail("Already open"))
    w.save_as_action.trigger()
    ready(w)
    assert w.rebuild_warning.error and b.history.dirty
    assert b.history.session.path == duplicate and original.read_bytes() == duplicate.read_bytes()
    save(w, monkeypatch, tmp_path / "Fork.watPart")
    assert w.active_key == b.key and b.history.session.document_id != a.history.session.document_id
    assert w.history is b.history and not w.history.dirty
    assert "Fork.watPart" in w.workspace.tabs.tabText(w.workspace.tabs.currentIndex())
    assert original.read_bytes() == duplicate.read_bytes()


def test_many_parts_scroll_to_window_menu_choice_and_close_inactive_tab(window, tmp_path):
    w = window
    w.resize(860, 550)
    paths = [part(tmp_path / f"Production bracket {i:02d}.watPart", empty=True) for i in range(11)]
    w.files.open_paths(paths)
    ready(w)
    tabs = w.workspace.tabs
    assert len(w.documents) == tabs.count() == 11
    assert tabs.currentIndex() == 10 and tabs.tabData(10) == w.active_key
    arrows = [button for button in tabs.findChildren(QToolButton)
              if button.isVisible() and button.arrowType() in (Qt.ArrowType.LeftArrow, Qt.ArrowType.RightArrow)]
    assert len(arrows) == 2 and tabs.tabRect(0).left() < 0
    first = tabs.tabData(0)
    w.workspace.documents[first].trigger()
    QApplication.processEvents()
    assert w.active_key == first and tabs.currentIndex() == 0 and tabs.tabRect(0).left() >= 0
    assert [key for key, action in w.workspace.documents.items() if action.isChecked()] == [first]
    tabs.tabCloseRequested.emit(1)
    assert w.active_key == first and tabs.count() == 10
    assert [d.history.session.path for d in w.documents.values()] == [paths[0], *paths[2:]]
    capture(w, "tab-overflow")


def test_switch_retains_camera_selection_history_and_edit_lock(window):
    w = window
    w.open_sample()
    ready(w)
    first = w.documents[w.active_key]
    w.insert_body()
    body = w.active_body_id
    w.standard_palette.buttons["front"].defaultAction().trigger()
    first.viewport.pan(22, -12)
    first.viewport.zoom(.15)
    camera = tuple(first.viewport.camera_position), first.viewport.camera.parallel_scale
    w.tree.setCurrentItem(w.items["plane", "XY"])
    w.mode_combo.setCurrentIndex(w.mode_combo.findData("edge"))
    w.open_sample()
    ready(w)
    second = w.documents[w.active_key]
    assert w.active_body_id == 0 and w.viewport.mode == "edge"
    w.standard_palette.buttons["top"].defaultAction().trigger()
    assert first.viewport is not second.viewport
    assert (tuple(first.viewport.camera_position), first.viewport.camera.parallel_scale) == camera
    assert w.viewport.camera.direction == pytest.approx((0., 0., -1.))
    assert not w.undo_action.isEnabled()
    w.toggle_tree()
    assert first.tree.isHidden() and second.tree.isHidden()
    w.toggle_tree()
    w.workspace.tabs.setCurrentIndex(0)
    QApplication.processEvents()
    assert w.active_key == first.key and w.tree.currentItem() is w.items["plane", "XY"]
    assert w.active_body_id == body and w.undo_action.isEnabled()
    w.start_sketch()
    ready(w)
    editor = w.panel
    assert editor and w.state == "Sketcher"
    assert not w.new_action.isEnabled() and not w.open_action.isEnabled()
    QTest.mouseClick(w.workspace.tabs, Qt.MouseButton.LeftButton, pos=w.workspace.tabs.tabRect(1).center())
    assert w.active_key == first.key and w.panel is editor
    assert "Finish or cancel" in w.statusBar().currentMessage()
    w.cancel_command()
    w.undo_action.trigger()
    assert not first.history.dirty and not second.history.dirty
    w.activate_document(second.key)
    assert not w.redo_action.isEnabled()
    w.start_feature("Pad", w.history.document.features[0]["id"])
    w.panel.length.setValue(17)
    w.evaluate_feature(False)
    ready(w)
    assert w.preview_active
    w.activate_document(first.key)
    assert w.active_key == second.key and w.preview_active
    w.cancel_command()
    w.activate_document(first.key)
    w.redo_action.trigger()
    assert w.active_body_id == body and first.history.dirty and not second.history.dirty


def test_windowed_first_click_activates_and_selects_only_target_model(window):
    w = window
    for direction in ("top", "iso"):
        w.open_sample()
        ready(w)
        w.viewport.set_view(direction)
    a, b = w.documents.values()
    tabs = w.workspace
    capture(w, "tabs")
    tabs.set_windowed(True)
    tabs.arrange("horizontal")
    QTest.qWait(70)
    assert w.active_key == b.key
    assert a.viewport.standard_view == "top" and b.viewport.standard_view == "iso"
    # After tiling, the two cameras still have their original settings. Fit
    # only the right-hand model to its new, narrower subwindow.
    original = a.viewport.camera.parallel_scale
    b.viewport.zoom(.3)
    before_fit = b.viewport.camera.parallel_scale
    w.fit_action.trigger()
    QApplication.processEvents()
    assert b.viewport.camera.parallel_scale != before_fit
    assert a.viewport.camera.parallel_scale == original
    capture(w, "horizontal")
    position = QPoint(*map(round, a.viewport.qt_position((50, 30, 10))))
    QTest.mouseClick(a.viewport, Qt.MouseButton.LeftButton, pos=position)
    assert w.active_key == a.key and a.viewport.selection.kind == "face"
    assert not b.viewport.selections
    old_selection = a.viewport.selection
    old_history = a.history
    for layout in ("vertical", "tile"):
        tabs.arrange(layout)
        QApplication.processEvents()
        assert a.viewport.isValid() and b.viewport.isValid()
        assert w.history is old_history and a.viewport.selection == old_selection
    tabs.set_windowed(False)
    assert w.active_key == a.key and a.viewport.selection == old_selection
    tabs.set_windowed(True)
    assert a.viewport.standard_view == "top" and b.viewport.standard_view == "iso"
    w.start_feature("Pad", w.history.document.features[0]["id"])
    QTest.mouseClick(b.viewport, Qt.MouseButton.LeftButton, pos=b.viewport.rect().center())
    assert w.active_key == a.key and not b.viewport.selections and w.panel
    w.cancel_command()


def test_file_drop_on_blank_and_model_bypasses_mesh_import(window, tmp_path):
    w = window

    def drop(widget, paths):
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
        args = (Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        point = QPointF(widget.rect().center())
        for event in (QDragEnterEvent(point, *args), QDropEvent(point, *args)):
            QApplication.sendEvent(widget, event)
            assert event.isAccepted()
        ready(w)

    paths = [part(tmp_path / f"Plate{i}.watPart") for i in range(5)]
    drop(w.workspace.area.viewport(), paths[:2])
    assert len(w.documents) == 2
    w.mode_combo.setCurrentIndex(w.mode_combo.findData("point"))
    drop(w.viewport, paths[2:4])
    assert len(w.documents) == 4
    drop(w.tree.viewport(), paths[4:])
    assert [d.history.session.path for d in w.documents.values()] == paths
    assert all(d.viewport.mode == "point" and d.viewport.point_markers is not None
               for d in w.documents.values())
    assert w.history.session.path == paths[-1] and len(w.history.document.features) == 2


def test_close_all_checklist_saves_selected_new_parts_only(window, tmp_path, monkeypatch):
    w = window
    for _ in range(2):
        w.new_part()
        ready(w)
        w.insert_body()
    docs = list(w.documents.values())
    selected = tmp_path / "Selected.watPart"
    choose(monkeypatch, selected)

    def select_second(dialog):
        assert dialog.windowTitle() == "Save Modified Documents"
        parts = dialog.findChild(QListWidget)
        assert parts.count() == 2
        assert all(parts.item(row).checkState() == Qt.CheckState.Checked for row in range(2))
        assert [parts.item(i).text() for i in range(2)] == [d.history.document.name for d in docs]
        parts.item(0).setCheckState(Qt.CheckState.Unchecked)
        button = next(b for b in dialog.findChildren(QPushButton) if b.text() == "Save Selected")
        button.click()
        return dialog.result()

    monkeypatch.setattr(QDialog, "exec", select_second)
    w.close_all_action.trigger()
    ready(w)
    assert not w.documents and w.isVisible()
    assert read_part(selected)[1].document_id == docs[1].history.session.document_id
    assert docs[0].history.session.path is None


def test_close_all_is_transactional_on_cancel_and_failed_save(window, tmp_path, monkeypatch):
    w = window
    paths = [part(tmp_path / f"Part{i}.watPart", empty=True) for i in range(3)]
    w.files.open_paths(paths)
    ready(w)
    docs = list(w.documents.values())
    for doc in docs:
        w.activate_document(doc.key)
        w.insert_body()
    assert len(docs) == 3 and all(d.history.dirty for d in docs)
    monkeypatch.setattr(w.files, "confirm_modified", lambda keys: None)
    assert not w.close()
    assert w.isVisible() and list(w.documents.values()) == docs
    paths[1].write_bytes(b"external changes")
    monkeypatch.setattr(w.files, "confirm_modified", lambda keys: [d.key for d in docs[:2]])
    w.close_all_action.trigger()
    ready(w)
    assert w.rebuild_warning.error and list(w.documents.values()) == docs
    assert not docs[0].history.dirty and docs[1].history.dirty and docs[2].history.dirty
    assert len(read_part(paths[0])[0]["model"]["bodies"]) == 2
    assert paths[1].read_bytes() == b"external changes"
    assert len(read_part(paths[2])[0]["model"]["bodies"]) == 1
    monkeypatch.setattr(w.files, "confirm_modified", lambda keys: [docs[2].key])
    w.close_all_action.trigger()
    ready(w)
    assert not w.documents and w.isVisible()
    assert paths[1].read_bytes() == b"external changes"
    assert len(read_part(paths[2])[0]["model"]["bodies"]) == 2


def test_child_close_and_document_specific_notices_and_appearance(window):
    w = window
    for _ in range(2):
        w.open_sample()
        ready(w)
    a, b = w.documents.values()
    w.workspace.set_windowed(True)
    w.workspace.arrange("horizontal")
    w.rebuild_warning.display("Part 2 details")
    w.appearance.target.setCurrentIndex(w.appearance.target.findData(0))
    w.appearance.apply({"transparency": 45})
    assert b.history.dirty and not a.history.dirty
    w.workspace.documents[a.key].trigger()
    assert w.history is a.history and w.rebuild_warning.isHidden()
    assert w.appearance.target.currentData() is None
    assert not w.history.document.appearance
    w.rebuild_warning.display("Part 1 error", error=True)
    w.rebuild_warning.dismiss.click()
    w.workspace.documents[b.key].trigger()
    assert w.rebuild_warning.isVisible() and w.rebuild_warning.message.text() == "Part 2 details"
    assert not w.rebuild_warning.error
    w.workspace.windows[b.key].close()  # Simulate Cancel on the unsaved change.
    assert list(w.documents) == [a.key, b.key]
    w.undo_action.trigger()
    w.workspace.windows[b.key].close()
    QApplication.processEvents()
    assert list(w.documents) == [a.key] and w.active_key == a.key
    assert w.rebuild_warning.isHidden() and w.rebuild_warning.diagnostic == "Part 1 error"
    w.workspace.windows[a.key].close()
    assert not w.documents and w.isVisible()
