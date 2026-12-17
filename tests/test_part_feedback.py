"""Part Design annotations and preselection in the Mac workbench."""

import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad import sketch as sk
from watcad.document import PartDocument, rectangle
from watcad.featureview import _label_rect
from watcad.ui import ViewerWindow
from watcad.viewport import BODY_COLOR, SELECTED_COLOR


def ready(win):
    deadline = time.monotonic() + 60
    while win.busy and time.monotonic() < deadline:
        QTest.qWait(20)
    assert win.history and not win.busy, win.statusBar().currentMessage()
    QApplication.processEvents()


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication(["watcad-part-feedback"])
    win = ViewerWindow()
    win.confirm_discard = lambda: True
    win.show()
    ready(win)
    yield win
    win.close()
    app.processEvents()


def hover(window, pos):
    pt = QPointF(*pos)
    QApplication.sendEvent(window.viewport, QMouseEvent(
        QEvent.Type.MouseMove, pt, pt, Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
    QApplication.processEvents()


def test_dimension_placement_avoids_edges_and_panels():
    view = QRectF(0, 0, 640, 440)
    panel = QRectF(320, 80, 280, 260)
    for tip in ((5, 5), (637, 435), (400, 170), (310, 170), (500, 350)):
        label = _label_rect(tip, 88, 24, view, [panel])
        assert view.adjusted(8, 8, -8, -8).contains(label)
        assert not label.intersects(panel) and not label.contains(QPointF(*tip))
    assert _label_rect((0, 0), 88, 24, view, [view]) is None
    # With the dialog over the tip and the tree beside it, a diagonal
    # offset is the only way to keep the label clear of both.
    obstacles = [QRectF(190, 120, 340, 380), QRectF(15, 15, 180, 195)]
    label = _label_rect((160, 140), 88, 24, QRectF(0, 0, 540, 470), obstacles)
    assert label and all(not label.intersects(r) for r in obstacles)


def test_pad_dimension_tracks_edits_and_moving_dialog(window):
    pad = window.history.document.features[0]
    window.start_feature("Pad", pad["id"])
    guide, panel = window.feature_view, window.panel
    assert guide.dimension_text == "10 mm"
    panel.length.setValue(15.000123)
    assert guide.dimension_text == "15.000123 mm"
    guide.grab()
    old = guide.dimension_box
    assert old and not old.contains(QPointF(*guide.arrow[-1]))
    panel.move(guide.mapToGlobal(old.center().toPoint() - QPoint(100, 100)))
    QTest.qWait(40)
    frame = panel.frameGeometry()
    frame.moveTopLeft(guide.mapFromGlobal(frame.topLeft()))
    assert old.intersects(QRectF(frame))
    assert not guide.dimension_box.intersects(QRectF(frame))
    panel.length.setValue(16.5)
    assert guide.dimension_text == "16.5 mm"


def test_pocket_preview_only_marks_generated_faces_and_returns_to_guide(window):
    pocket = window.history.document.features[-1]
    window.start_feature("Pocket", pocket["id"])
    guide, panel, view = window.feature_view, window.panel, window.viewport
    assert guide.dimension_text == "Through All"
    panel.preview.click()
    ready(window)
    assert guide.isHidden() and panel.preview_status.isVisible()
    assert not guide.dimension_text and guide.dimension_box is None
    created = [face["index"] for face in window.visible_snapshot["faces"] if face["feature"] == pocket["id"]]
    generated = np.isin(view.data.face_ids, created)
    assert generated.any() and not generated.all()
    colors = view.surface.cell_data["colors"]
    assert np.all(colors[generated] == SELECTED_COLOR)
    assert np.all(colors[~generated] == BODY_COLOR)
    panel.through_all.click()
    panel.length.setValue(3)
    assert guide.dimension_text == "3 mm" and not panel.preview_status.isVisible()
    assert panel.error.isVisible() and not window.preview_active
    assert np.all(view.surface.cell_data["colors"] == BODY_COLOR)


@pytest.mark.parametrize("kind", ["Shaft", "Groove"])
def test_rotation_handle_cursor_and_temporary_axes_during_pan(window, kind):
    doc = PartDocument()
    sketch = sk.normalize(doc.add_sketch({"plane": "XY"}, [rectangle(5, 5, 20, 10)]))
    doc.sketches = [sketch]
    window._reset(doc)
    ready(window)
    window.tree.setCurrentItem(window.items[("sketch", sketch["id"])])
    window.start_feature(kind)
    panel, guide, view = window.panel, window.feature_view, window.viewport
    hover(window, guide.axes["Z"].paths[0][-1])
    assert view.cursor().shape() == Qt.CursorShape.ForbiddenCursor
    pos = QPoint(170, 180)
    QTest.mousePress(view, Qt.MouseButton.MiddleButton, pos=pos)
    assert view.navigating and guide.hovered is None
    x = guide.axes["X"].paths[0][-1]
    assert guide.grab().toImage().pixelColor(QPointF(*x).toPoint() * guide.devicePixelRatioF()).alpha() == 0
    QTest.mouseRelease(view, Qt.MouseButton.MiddleButton, pos=pos + QPoint(8, 0))
    assert not view.navigating
    window.choose_reference({"kind": "global", "axis": "X"})
    panel.angle.setValue(240.75)
    assert guide.dimension_text == "240.75°"
    tip = guide.arrow[-1]
    hover(window, tip)
    assert view.cursor().shape() == Qt.CursorShape.PointingHandCursor
    assert "reverse" in window.statusBar().currentMessage()
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=QPointF(*tip).toPoint())
    assert panel.reverse.isChecked()
    assert guide.dimension_text == "240.75°"
    assert view.cursor().shape() != Qt.CursorShape.PointingHandCursor
    window.cancel_command()
    assert view.cursor().shape() == Qt.CursorShape.ArrowCursor
