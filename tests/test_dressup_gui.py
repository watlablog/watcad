"""Exercise the split button, real VTK picks, edit history and worker transactions."""

import os
from pathlib import Path
import sys
import time

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QPainter, qGray
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad.document import rectangle, sample_document
from watcad.ui import ViewerWindow


def ready(window):
    deadline = time.monotonic() + 60
    while window.busy and time.monotonic() < deadline:
        QTest.qWait(20)
    assert window.history and not window.busy, window.statusBar().currentMessage()
    QApplication.processEvents()


@pytest.fixture
def window(monkeypatch):
    app = QApplication.instance() or QApplication(["watcad-dress-up"])
    # Exceptions in a Qt signal or event filter can bypass pytest.
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda kind, exc, tb: errors.append(exc))
    window = ViewerWindow()
    window.confirm_discard = lambda: True
    window.show()
    ready(window)
    yield window
    window.close()
    app.processEvents()
    assert not errors


def capture(window, name, extension="png"):
    directory = os.environ.get("WATCAD_GUI_ARTIFACTS")
    if not directory:
        return
    QTest.qWait(80)
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    picture = window.grab()
    with QPainter(picture) as painter:
        for widget in (window.panel, window.dressup_palette):
            if widget and widget.isVisible():
                painter.drawPixmap(window.mapFromGlobal(widget.mapToGlobal(QPoint())), widget.grab())
    assert picture.save(str(path / f"dressup-{name}.{extension}"))


def click(widget, xy=None, modifiers=Qt.KeyboardModifier.NoModifier):
    point = widget.rect().center() if xy is None else QPoint(*map(round, xy))
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, modifiers, pos=point)
    QApplication.processEvents()


@pytest.mark.parametrize("kind", ["EdgeFillet", "Chamfer"])
def test_ok_label_visible_when_picking_in_viewport(window, kind):
    window.start_feature(kind)
    panel = window.panel
    view = window.viewport

    def activate(widget, focus):
        widget.activateWindow()
        focus.setFocus()
        deadline = time.monotonic() + 3
        while QApplication.activeWindow() is not widget and time.monotonic() < deadline:
            QTest.qWait(10)
        assert QApplication.activeWindow() is widget

    def check_ok():
        button = panel.ok
        assert button.isEnabled() and button.isDefault() and button.text() == "OK"
        # Sample the lettering and its background, excluding the bezel.
        image = button.grab().toImage()
        w, h = image.width(), image.height()
        light = [qGray(image.pixel(x, y)) for y in range(h // 3, 2 * h // 3)
                 for x in range(w // 3, 2 * w // 3)]
        assert max(light) - min(light) > 80

    field = panel.length1 if panel.chamfer else panel.radius
    activate(panel, field)
    assert not panel.ok.isEnabled()
    activate(window, view)
    click(view, view.qt_position([50, 30, 10]))
    assert panel.targets.count() == 1
    check_ok()
    activate(panel, field)
    check_ok()
    activate(window, view)
    check_ok()


@pytest.mark.parametrize("kind,point,count", [
    ("face", [50, 30, 10], 8),
    ("edge", [50, 0, 10], 1),
    ("edge", [7, 10, 10], 1),
])
def test_fillet_preselection_survives_filter_cancel_and_undo(window, kind, point, count):
    w, view = window, window.viewport
    view.set_view("top")
    click(view, view.qt_position(point))
    assert view.selection.kind == kind
    key = view.snapshot["topology_keys"][kind][view.selection.index]

    def open_fillet():
        click(w.dressup_palette.opener)
        assert w.panel.ok.isEnabled() and w.panel.preview.isEnabled(), w.panel.error.text()
        assert [t["key"] for t in w.panel.feature["targets"]] == [key]
        assert len(w.dressup_command.overlay.edges) == count

    w.mode_combo.setCurrentIndex(w.mode_combo.findData(kind))
    open_fillet()
    click(w.panel.preview)
    ready(w)
    assert w.preview_active
    click(w.panel.cancel)
    assert not w.history.undo_stack
    w.mode_combo.setCurrentIndex(w.mode_combo.findData("all"))
    open_fillet()
    click(w.panel.ok)
    ready(w)
    assert w.state == "Idle" and w.history.document.features[-1]["kind"] == "EdgeFillet"
    w.undo_action.trigger()
    QApplication.processEvents()
    assert len(w.history.document.features) == 2
    open_fillet()
    click(w.panel.cancel)
    # An explicit deselection must win over the previous command's input.
    click(view, (350, 30))
    assert view.selection is None
    click(w.dressup_palette.opener)
    assert not w.panel.ok.isEnabled() and not w.panel.feature["targets"]


def test_fillet_cancel_and_undo_return_the_selected_face(window):
    w, view = window, window.viewport
    click(view, view.qt_position([50, 30, 10]))
    click(w.dressup_palette.opener)
    assert w.panel.ok.isEnabled()
    w.escape()
    click(w.dressup_palette.opener)
    assert w.panel.ok.isEnabled()
    click(w.panel.ok)
    ready(w)
    w.undo()
    click(w.dressup_palette.opener)
    assert w.panel.ok.isEnabled()
    assert len(w.dressup_command.overlay.edges) == 8
    click(w.panel.cancel)
    w.mode_combo.setCurrentIndex(w.mode_combo.findData("edge"))
    assert view.selection.kind == "face"


@pytest.mark.parametrize("kind", ["EdgeFillet", "Chamfer"])
def test_ordered_mixed_dress_up_preview_cancel_and_undo(window, kind):
    w, view = window, window.viewport
    extend = Qt.KeyboardModifier.ControlModifier
    # Pick inside the front wall, two pixels from its top edge. This
    # chooses the wall for Length 1 before the top face claims that edge.
    view.set_view("front")
    x, y = view.qt_position([50, 0, 10])
    click(view, (x, y + 2))
    view.set_view("top")
    w.mode_combo.setCurrentIndex(w.mode_combo.findData("face"))
    click(view, view.qt_position([50, 30, 10]), extend)
    w.mode_combo.setCurrentIndex(w.mode_combo.findData("edge"))
    view.set_view("bottom")
    click(view, view.qt_position([50, 60, 0]), extend)
    w.mode_combo.setCurrentIndex(w.mode_combo.findData("point"))
    click(view, view.qt_position([100, 60, 0]), extend)

    before = w.part_selection.items
    assert [p.kind for p in before] == ["edge", "face", "edge", "point"]
    assert before[0].side and before[0].side != before[1].key[3][0]
    view.set_view("iso")
    view.pan(-135, 0)
    palette = w.dressup_palette
    if kind == "Chamfer":
        click(palette.opener, (4, palette.opener.height() - 4))
        assert palette.isVisible() and w.part_selection.items == before
        click(palette.buttons[kind])
    else:
        click(palette.opener)
    panel, overlay = w.panel, w.dressup_command.overlay
    targets = panel.feature["targets"]
    assert [t["key"] for t in targets] == [p.key for p in before[:3]]
    assert len(overlay.edges) == 9
    assert tuple(overlay.edges[targets[0]["key"]]["first"]) == before[0].side
    assert panel.skipped.isVisible() and "1 point" in panel.skipped.text()
    assert not panel.error.text() and panel.ok.isEnabled() and panel.preview.isEnabled()
    capture(w, f"mixed-{kind}", "jpg")
    click(panel.preview)
    ready(w)
    assert w.preview_active and w.visible_snapshot["metrics"]["face_count"] == 19
    click(panel.cancel)
    assert w.part_selection.items == before and view.mode == "point" and not w.history.undo_stack

    click(palette.opener)
    assert w.panel.feature["kind"] == kind
    click(w.panel.ok)
    ready(w)
    assert w.state == "Idle" and w.history.snapshot["metrics"]["face_count"] == 19
    w.undo()
    assert [p.key for p in w.part_selection.items] == [t["key"] for t in targets]
    click(palette.opener)
    assert w.panel.feature["targets"] == targets and not w.panel.skipped.isVisible()
    click(w.panel.cancel)


def test_mixed_target_body_and_point_exclusions(window):
    w, view = window, window.viewport
    doc = sample_document()
    other = doc.add_body()["id"]
    sketch = doc.add_sketch({"plane": "XY"}, [rectangle(120, 10, 30, 40)], body_id=other)
    doc.add_feature("Pad", sketch["id"], length=5, body_id=other)
    w._reset(doc)
    ready(w)
    view.set_view("top")
    click(view, view.qt_position([120, 30, 5]))
    click(view, view.qt_position([100, 60, 10]), Qt.KeyboardModifier.ControlModifier)
    w.start_feature("EdgeFillet")
    assert not w.panel.ok.isEnabled() and not w.panel.preview.isEnabled()
    assert "2 objects skipped" in w.panel.error.text()
    click(w.panel.cancel)
    click(view, view.qt_position([50, 30, 10]), Qt.KeyboardModifier.ControlModifier)
    w.start_feature("EdgeFillet")
    assert w.panel.targets.count() == 1 and w.panel.ok.isEnabled()
    assert "2 objects skipped" in w.panel.skipped.text()
    assert "1 point" in w.panel.skipped.text() and "1 outside target body" in w.panel.skipped.text()
    assert not w.panel.error.text()
    click(w.panel.cancel)


def test_fillet_unavailable_face_explains_why_and_allows_reselection(window):
    w, view = window, window.viewport
    click(view, view.qt_position([50, 30, 10]))
    click(w.dressup_palette.opener)
    click(w.panel.ok)
    ready(w)
    click(view, view.qt_position([50, 30, 10]))
    click(w.dressup_palette.opener)
    assert not w.panel.ok.isEnabled() and "sharp" in w.panel.error.text()
    view.set_view("bottom")
    click(view, view.qt_position([50, 30, 0]))
    assert w.panel.ok.isEnabled() and not w.panel.error.text()


def test_chamfer_face_from_palette_preview_reverse_and_edit(window):
    w, view = window, window.viewport
    history = w.history
    volume = history.snapshot["metrics"]["volume"]
    palette = w.dressup_palette
    view.pan(-135, 0)
    click(view, view.qt_position([50, 30, 10]))
    assert view.selection.kind == "face"
    click(palette.opener, (4, palette.opener.height() - 4))
    assert palette.isVisible()
    assert [b.toolTip() for b in (palette.current_button, *palette.buttons.values())] == [
        "Edge Fillet", "Edge Fillet", "Chamfer"]
    capture(w, "palette")
    click(palette.buttons["Chamfer"])
    panel, overlay = w.panel, w.dressup_command.overlay
    assert palette.opener.toolTip() == "Chamfer" and palette.opener.property("activeTool")
    assert panel.angle.value() == 45 and panel.mode.currentData() == "angle"
    assert len(overlay.arrows) == 8 and panel.targets.count() == 1
    assert not w.busy and panel.preview.isEnabled()
    panel.length1.setValue(2.)
    panel.angle.setValue(30.)
    panel.mode.setCurrentIndex(1)
    assert panel.length2.value() == pytest.approx(2 / 3**.5, abs=1e-5)
    panel.length2.setValue(1.)
    capture(w, "arrows")
    originals = {key: edge["first"] for key, edge in overlay.edges.items()}
    key = next(key for key in originals if key[2] == "circle")
    click(view, overlay.arrows[key][1])
    assert panel.feature["flipped"] == [key]
    assert overlay.edges[key]["first"] != originals[key]
    click(panel.reverse)
    assert overlay.edges[key]["first"] == originals[key]
    assert all(e["first"] != originals[k] for k, e in overlay.edges.items() if k != key)
    click(panel.preview)
    ready(w)
    assert w.preview_active and not overlay.edges, panel.error.text()
    assert not history.undo_stack and w.visible_snapshot["metrics"]["volume"] < volume
    assert len([f for f in w.visible_snapshot["faces"] if f["feature"] == panel.feature["id"]]) == 8
    capture(w, "preview")
    click(panel.preview)
    assert not w.preview_active and len(overlay.edges) == 8
    click(panel.preview)
    ready(w)
    panel.length1.setValue(1.5)
    assert not w.preview_active and len(overlay.edges) == 8
    click(panel.ok)
    ready(w)
    assert w.state == "Idle" and len(history.undo_stack) == 1, w.statusBar().currentMessage()
    feature = history.document.features[-1]
    assert "sketch_id" not in feature and feature["name"] == "Chamfer.1"
    assert feature["flipped"] == [key] and feature["reverse"]
    view.pan(135, 0)
    item = w.items["feature", feature["id"]]
    assert item.childCount() == 0 and not item.icon(0).isNull()
    assert not palette.opener.property("activeTool") and palette.opener.toolTip() == "Chamfer"
    capture(w, "chamfer")
    w.undo()
    assert history.snapshot["metrics"]["volume"] == volume
    w.redo()
    assert history.snapshot["metrics"]["volume"] < volume
    w.insert_body()
    other = w.active_body_id
    w.toggle_body(0)
    assert 0 in w.hidden_bodies
    w._edit_item(w.items["feature", feature["id"]])
    ready(w)
    assert 0 not in w.hidden_bodies
    assert w.visible_snapshot["metrics"]["volume"] == volume
    assert len(w.dressup_command.overlay.edges) == 8
    w.panel.length1.setValue(.75)
    click(w.panel.ok)
    ready(w)
    assert w.state == "Idle" and w.active_body_id == other
    assert history.document.features[-1]["length1"] == .75
    click(palette.opener)
    assert w.state == "Idle" and "Create a solid" in w.statusBar().currentMessage()


def test_edge_fillet_interactive_selection_and_cancel(window):
    w, view = window, window.viewport
    view.set_view("top")
    first, second = [view.qt_position([50, y, 10]) for y in (0, 60)]
    click(view, first)
    assert view.selection.kind == "edge"
    click(w.dressup_palette.opener)
    panel = w.panel
    assert len(panel.feature["targets"]) == 1
    assert panel.radius.value() == 1 and not panel.chamfer
    pos = QPointF(*second)
    none = Qt.MouseButton.NoButton
    QApplication.sendEvent(view, QMouseEvent(QEvent.Type.MouseMove, pos, pos, none, none,
                                            Qt.KeyboardModifier.NoModifier))
    assert w.preselection.hovered[0] == "edge" and "add" in w.statusBar().currentMessage()
    click(view, second)
    assert len(panel.feature["targets"]) == 2
    click(view, first)
    assert len(panel.feature["targets"]) == 1
    click(view, second)
    assert not panel.ok.isEnabled() and not panel.feature["targets"]
    view.set_render_style("wireframe")
    center = view.qt_position([50, 30, 10])
    click(view, center)
    assert not panel.feature["targets"]
    w.mode_combo.setCurrentIndex(w.mode_combo.findData("face"))
    click(view, center)
    assert len(w.dressup_command.overlay.edges) == 8
    panel.clear.click()
    assert not panel.feature["targets"]
    w.escape()
    assert w.panel is None and not w.history.undo_stack and view.mode == "all"
    view.set_render_style("edges")
    view.set_view("iso")
    view.pan(-135, 0)
    click(w.dressup_palette.opener)
    panel = w.panel
    click(view, view.qt_position([50, 30, 10]))
    panel.radius.setValue(2.)
    capture(w, "radius")
    click(panel.preview)
    ready(w)
    assert w.preview_active, panel.error.text()
    w.escape()
    assert not w.history.undo_stack
    view.pan(135, 0)
    w.start_feature("EdgeFillet")
    click(view, view.qt_position([50, 30, 10]))
    w.panel.radius.setValue(2.)
    QTest.keyClick(view, Qt.Key.Key_Return)
    ready(w)
    assert w.state == "Idle", w.statusBar().currentMessage()
    capture(w, "fillet")
    ident = w.history.document.features[-1]["id"]
    w.tree.setCurrentItem(w.items["feature", ident])
    QApplication.processEvents()
    w.delete_selected()
    ready(w)
    assert not w.delete_dialog and len(w.history.document.features) == 2
    w.undo()
    assert w.history.document.features[-1]["id"] == ident


def test_kernel_failure_keeps_selection_and_recovers(window):
    w, view = window, window.viewport
    w._selection_mode("point")
    w.start_feature("Chamfer")
    assert view.mode == "all" and not w.mode_combo.model().item(3).isEnabled()
    panel = w.panel
    view.set_view("top")
    click(view, view.qt_position([50, 0, 10]))
    panel.angle.setValue(120.)
    assert "Angle" in panel.error.text() and not panel.ok.isEnabled()
    assert len(w.dressup_command.overlay.arrows) == 1
    assert not w.dressup_command.overlay._sections
    panel.angle.setValue(45.)
    assert len(w.dressup_command.overlay._sections) == 1
    panel.length1.setValue(999.)
    click(panel.preview)
    ready(w)
    assert panel.error.text() and "Traceback" not in panel.error.text()
    assert w.visible_snapshot is w.history.snapshot and not w.history.undo_stack
    assert panel.targets.count() == 1 and not w.preview_active
    panel.length1.setValue(.5)
    assert not panel.error.text()
    click(panel.ok)
    ready(w)
    assert w.state == "Idle" and view.mode == "point"
    assert w.mode_combo.model().item(3).isEnabled()
    assert w.history.document.features[-1]["length1"] == .5


def test_reedit_returns_to_input_and_cancel_preserves_downstream_features(window):
    w, view = window, window.viewport
    view.set_view("top")
    click(view, view.qt_position([50, 30, 10]))
    w.start_feature("Chamfer")
    click(w.panel.ok)
    ready(w)
    feature = w.history.document.features[-1]
    view.set_view("bottom")
    w.start_feature("EdgeFillet")
    click(view, view.qt_position([50, 30, 0]))
    click(w.panel.ok)
    ready(w)
    final = w.history.snapshot
    assert final["metrics"]["face_count"] == 26
    w.start_feature("Chamfer", feature["id"])
    ready(w)
    assert w.visible_snapshot["metrics"]["face_count"] == 10
    w.panel.length1.setValue(1.25)
    click(w.panel.preview)
    ready(w)
    assert w.visible_snapshot["metrics"]["face_count"] == 26
    assert w.preview_active
    w.escape()
    assert w.visible_snapshot is final
    assert w.history.document.features[-2]["length1"] == 1.
    assert len(w.history.undo_stack) == 2
