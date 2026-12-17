"""Part Design preselection using the actual Qt tree and VTK pickers."""

import os
from pathlib import Path
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad.preselection import HOVER, UNAVAILABLE, support_error
from watcad.ui import ViewerWindow
from watcad.viewport import BODY_COLOR, SELECTED_COLOR


def ready(window):
    deadline = time.monotonic() + 60
    while window.busy and time.monotonic() < deadline:
        QTest.qWait(20)
    assert window.history and not window.busy, window.statusBar().currentMessage()
    QApplication.processEvents()


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication(["watcad-preselection"])
    window = ViewerWindow()
    window.confirm_discard = lambda: True
    window.show()
    ready(window)
    yield window
    window.close()
    app.processEvents()


def move(widget, position):
    pt = QPointF(*position)
    none = Qt.MouseButton.NoButton
    QApplication.sendEvent(widget, QMouseEvent(QEvent.Type.MouseMove, pt, pt, none, none,
                                               Qt.KeyboardModifier.NoModifier))


def row(window, key):
    rect = window.tree.visualItemRect(window.items[key])
    move(window.tree.viewport(), (rect.left()+8, rect.center().y()))


def click(view, position):
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=QPoint(*map(round, position)))


def capture(window, name):
    if directory := os.environ.get("WATCAD_GUI_ARTIFACTS"):
        path = Path(directory)
        path.mkdir(parents=True, exist_ok=True)
        assert window.grab().save(str(path / f"preselect-{name}.png"))


def test_face_and_tree_rollover_preserve_selection_and_history(window):
    view, tree = window.viewport, window.tree
    top = view.qt_position([50, 30, 10])
    pad, pocket = [("feature", f["id"]) for f in window.history.document.features]
    camera = tuple(view.camera_position)
    original = window.statusBar().currentMessage()
    move(view, top)
    hit = view.pick(*top)
    assert window.preselection.hovered == ("face", hit.index)
    assert tree.preselected == pad and not tree.currentItem() and not window.items[pad].isExpanded()
    assert "Pad.1" in window.statusBar().currentMessage()
    selected = view.data.face_ids == hit.index
    cyan = QColor(HOVER).getRgb()[:3]
    assert np.all(view.surface.cell_data["colors"][selected] == cyan)
    assert np.all(view.surface.cell_data["colors"][~selected] == BODY_COLOR)
    capture(window, "face")
    move(view, (5, 5))
    assert window.statusBar().currentMessage() == original
    assert np.all(view.surface.cell_data["colors"] == BODY_COLOR)
    click(view, top)
    assert view.selection == hit
    move(view, top)
    assert np.all(view.surface.cell_data["colors"][selected] == SELECTED_COLOR)
    row(window, pocket)
    holes = np.isin(view.data.face_ids, [f["index"] for f in view.snapshot["faces"] if f["feature"] == pocket[1]])
    assert holes.any() and np.all(view.surface.cell_data["colors"][holes] == cyan)
    assert np.all(view.surface.cell_data["colors"][selected] == SELECTED_COLOR)
    assert tree.currentItem() is window.items[pad] and tree.preselected == pocket
    assert view.selection == hit and not window.history.dirty and not window.history.undo_stack
    assert tuple(view.camera_position) == camera
    QApplication.sendEvent(tree.viewport(), QEvent(QEvent.Type.Leave))
    assert tree.preselected is None and np.all(view.surface.cell_data["colors"][holes] == BODY_COLOR)
    assert np.all(view.surface.cell_data["colors"][selected] == SELECTED_COLOR)


def test_plane_preview_uses_faint_fill_without_stealing_clicks(window):
    window.new_part()
    ready(window)
    view = window.viewport
    plane = ("plane", "XY")
    prop = view.datums["XY"].prop
    initial = prop.color, prop.opacity, prop.line_width
    row(window, plane)
    fill = window.preselection.actor
    assert not fill.pickable and 0 < fill.prop.opacity < .3
    assert prop.color.hex_rgb == HOVER and prop.line_width > initial[2]
    assert window.selected_support is None and not view.overlays
    capture(window, "plane")
    QApplication.sendEvent(window.tree.viewport(), QEvent(QEvent.Type.Leave))
    assert (prop.color, prop.opacity, prop.line_width) == initial
    assert "preselected_plane" not in view.renderer.actors
    view.set_view("top")
    pos = view.qt_position([11.8, 7, 0])
    move(view, pos)
    assert window.tree.preselected == plane
    click(view, pos)
    assert window.selected_support == {"plane": "XY"} and view.overlays
    assert window.preselection.hovered is None
    click(view, (10, 10))
    assert window.selected_support is None and not view.overlays


def test_edge_preselection_navigation_and_feature_exclusion(window):
    view = window.viewport
    window.mode_combo.setCurrentIndex(1)
    pos = view.qt_position([100, 30, 10])
    move(view, pos)
    edge = view.pick(*pos)
    assert edge and window.preselection.hovered == ("edge", edge.index)
    assert not window.preselection.actor.pickable
    assert window.tree.preselected == ("feature", window.history.document.features[0]["id"])
    assert view.selection is None
    QTest.mousePress(view, Qt.MouseButton.MiddleButton, pos=QPoint(400, 300))
    assert window.preselection.hovered is None and window.preselection.actor is None
    move(view, pos)
    assert window.preselection.hovered is None
    QTest.mouseRelease(view, Qt.MouseButton.MiddleButton, pos=QPoint(400, 300))
    pos = view.qt_position([100, 30, 10])
    click(view, pos)
    assert view.selection == edge
    move(view, pos)
    assert window.preselection.actor is None and view.highlight_actor is not None
    window.start_feature("Pad")
    move(view, pos)
    assert window.preselection.hovered is None


def test_invalid_support_has_reason_and_does_not_select(window):
    view = window.viewport
    # Keep the curved wall and a nearby valid top face both visible.
    view.set_rotation_center(*view.qt_position([85, 45, 10]))
    view.camera.parallel_scale = 14
    view.redraw()
    window.mode_combo.setCurrentIndex(1)
    window.start_sketch()
    assert view.mode == "face"
    offset = 3 / np.sqrt(2)
    hole = view.qt_position([90 - offset, 50 - offset, 9.5])
    move(view, hole)
    face = view.pick(*hole)
    assert not view.snapshot["faces"][face.index]["planar"]
    assert window.tree.preselected == ("feature", window.history.document.features[1]["id"])
    assert view.cursor().shape() == Qt.CursorShape.ForbiddenCursor
    assert "planar" in window.statusBar().currentMessage()
    assert np.all(view.surface.cell_data["colors"][view.data.face_ids == face.index] == QColor(UNAVAILABLE).getRgb()[:3])
    capture(window, "support")
    click(view, hole)
    assert view.selection is None and window.panel is None and window.state == "AwaitSupport"
    pos = view.qt_position([85, 45, 10])
    move(view, pos)
    assert view.cursor().shape() != Qt.CursorShape.ForbiddenCursor
    click(view, pos)
    assert window.state == "Sketcher" and window.preselection.hovered is None
    window.cancel_command()
    assert view.mode == window.mode_combo.currentData() == "edge"


def test_support_requires_a_unique_planar_tag():
    face = {"feature": 3, "role": 2, "planar": True}
    assert not support_error({"faces": [face]}, face)
    assert "ambiguous" in support_error({"faces": [face, dict(face)]}, face)
    face["role"] = 0
    assert "ambiguous" in support_error({"faces": [face]}, face)
