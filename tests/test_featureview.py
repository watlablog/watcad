"""3D reference selection and feature guides on the real Qt/VTK viewport."""

import os
from pathlib import Path
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad import sketch as sk
from watcad.document import PartDocument, circle, rectangle, sample_document
from watcad.featureview import _guides
from watcad.ui import ViewerWindow


def test_oblique_sweep_and_off_plane_revolution_guides():
    curve = np.array([[10., 3., 0.], [15., 3., 0.]])
    translation = np.array([0., .6, .8])
    end, rails, axis, arrow = _guides([curve], np.zeros(3), translation, True, 10.)
    assert axis is None and np.allclose(end[0], curve+[0, 6, 8])
    assert np.allclose(arrow[1]-arrow[0], [0, 6, 8])
    assert all(np.allclose(line[1]-line[0], [0, 6, 8]) for line in rails)
    for sign in (-1, 1):
        end, rails, axis, arrow = _guides([curve], np.array([0, 0, 2]), np.array([sign, 0, 0]), False, 90.)
        assert np.allclose(end[0][:, 1:], [2*sign, 2+3*sign])
        assert np.allclose(axis[:, 1:], [0, 2])
        assert np.allclose(rails[0][-1, 1:], end[0][0, 1:])
        assert np.allclose(arrow[0], curve[0])


def ready(window):
    deadline = time.monotonic()+60
    while window.busy and time.monotonic() < deadline:
        QTest.qWait(20)
    assert window.history and not window.busy, window.statusBar().currentMessage()
    QApplication.processEvents()


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication(["watcad-feature-picking"])
    win = ViewerWindow()
    win.confirm_discard = lambda: True
    win.show()
    ready(win)
    yield win
    win.close()
    app.processEvents()


def start(window, document, sid, kind):
    window._reset(document)
    ready(window)
    window.tree.setCurrentItem(window.items[("sketch", sid)])
    window.start_feature(kind)
    ready(window)
    return window.feature_view


def click(window, pos):
    QTest.mouseClick(window.viewport, Qt.MouseButton.LeftButton, pos=QPoint(*map(round, pos)))
    QApplication.processEvents()


def move(window, pos):
    pt = QPointF(*pos)
    event = QMouseEvent(QEvent.Type.MouseMove, pt, pt, Qt.MouseButton.NoButton,
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(window.viewport, event)
    QApplication.processEvents()


def capture(window, name):
    if directory := os.environ.get("WATCAD_GUI_ARTIFACTS"):
        path = Path(directory)
        path.mkdir(parents=True, exist_ok=True)
        assert window.grab().save(str(path / f"{name}.png"))


def test_global_axis_rotation_hover_and_reverse(window):
    document = PartDocument()
    profile = document.add_sketch({"plane": "XY"}, [rectangle(10, 5, 20, 10)])
    document.sketches = [sk.normalize(profile)]
    view = start(window, document, profile["id"], "Shaft")
    panel = window.panel
    assert panel.target == "axis" and list(view.axes) == ["X", "Y", "Z"]
    assert view.axes["Z"].error and not view.axes["X"].error
    click(window, view.axes["Z"].paths[0][-1])
    assert panel.reference() is None and panel.sketch.currentData() == profile["id"]
    window.viewport.rotate(34, 5)
    QTest.qWait(40)
    assert np.allclose(view.project(np.array([3., 2., -1.])), window.viewport.qt_position([3, 2, -1]))
    target = view.axes["X"].paths[0][-1]
    move(window, target)
    assert view.hovered is view.axes["X"]
    assert "X Axis" in window.statusBar().currentMessage()
    capture(window, "axis-pick")
    click(window, target)
    assert panel.reference() == {"kind": "global", "axis": "X"} and not view.axes
    assert view.arrow is not None
    panel.angle.setValue(120)
    capture(window, "axis-sweep")
    before = view.guides[3].copy()
    click(window, view.arrow[-1])
    assert panel.reverse.isChecked()
    assert not np.allclose(view.guides[3], before)
    window.evaluate_feature(False)
    ready(window)
    assert window.preview_active and view.isHidden()
    window.cancel_command()
    assert window.viewport.feature_view is None


def test_other_sketch_line_keeps_profile_and_cannot_pick_hidden_line(window):
    doc = PartDocument()
    p = doc.add_sketch({"plane": "XY"}, [rectangle(5, 5, 25, 15)])
    doc.sketches[0] = sk.normalize(p)
    other = sk.normalize(doc.add_sketch({"plane": "YZ"}, []))
    line = sk.add_line(other, [36, -15], [36, 15], auto=False)
    doc.sketches[1] = other
    view = start(window, doc, p["id"], "Pad")
    panel = window.panel
    panel.normal.setChecked(False)
    panel.set_target("direction")
    target = window.viewport.qt_position([0, 36, 0])
    move(window, target)
    ref = {"kind": "line", "sketch_id": other["id"], "entity_id": line[1]}
    assert view.hovered.ref == ref
    click(window, target)
    assert panel.reference() == ref and panel.sketch.currentData() == p["id"]
    capture(window, "direction-guide")
    window.cancel_command()
    window.sketch_display.toggle(other["id"])
    window.tree.setCurrentItem(window.items[("sketch", p["id"])])
    window.start_feature("Pad")
    ready(window)
    window.panel.normal.setChecked(False)
    window.panel.set_target("direction")
    assert all(item[0] != ref for item in window.feature_view.lines)


def test_planar_face_direction_and_straight_edge_axis(window):
    doc = sample_document()
    pad = doc.features[0]
    profile = doc.add_sketch({"feature": pad["id"], "role": 2}, [circle(35, 24, 8)])
    view = start(window, doc, profile["id"], "Pocket")
    window.viewport.set_view("top")
    window.panel.normal.setChecked(False)
    window.panel.set_target("direction")
    face = window.viewport.qt_position([75, 33, 10])
    move(window, face)
    assert view.hovered.ref == {"kind": "face", "feature": pad["id"], "role": 2}
    click(window, face)
    assert window.panel.reference()["kind"] == "face"
    click(window, view.arrow[-1])
    assert window.panel.reverse.isChecked()
    window.cancel_command()
    window.tree.setCurrentItem(window.items[("sketch", profile["id"])])
    window.start_feature("Groove")
    ready(window)
    window.viewport.set_view("top")
    edge = window.viewport.qt_position([100, 23, 10])
    move(window, edge)
    hit = window.feature_view.hovered
    assert hit.ref["kind"] == "edge" and not hit.error
    click(window, edge)
    assert window.panel.reference() == hit.ref and set(hit.ref) == {"kind", "faces"}
    assert window.panel.sketch.currentData() == profile["id"]


def test_construction_line_and_profile_line_are_individually_selectable(window):
    doc = PartDocument()
    sketch = sk.normalize(doc.add_sketch({"plane": "XY"}, [rectangle(20, 25, 30, 10)]))
    a = sk.add_line(sketch, [15, 18], [60, 18], construction=True, auto=False)
    sk.entity(sketch, a)["axis"] = True
    b = sk.add_line(sketch, [15, 13], [60, 13], construction=True, auto=False)
    sk.entity(sketch, b)["axis"] = True
    doc.sketches[0] = sketch
    guide = start(window, doc, sketch["id"], "Shaft")
    assert window.panel.target == "axis"
    window.viewport.set_view("top")
    click(window, window.viewport.qt_position([34, 13, 0]))
    assert window.panel.reference() == {"kind": "line", "sketch_id": sketch["id"], "entity_id": b[1]}
    assert np.allclose(guide.selected_path, [[15, 13, 0], [60, 13, 0]])
    window.panel.set_target("axis")
    click(window, window.viewport.qt_position([38, 25, 0]))
    assert window.panel.reference()["entity_id"] == sketch["entities"][0]["id"]


def test_datum_plane_and_end_on_direction(window):
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(-24, -22, 48, 44)])
    guide = start(window, doc, profile["id"], "Pad")
    window.viewport.set_view("top")
    window.panel.normal.setChecked(False)
    window.panel.set_target("direction")
    click(window, window.viewport.qt_position([11.8, 7, 0]))
    assert window.panel.reference() == {"kind": "plane", "plane": "XY"}
    assert np.allclose(guide.arrow[0], guide.arrow[1])
    click(window, guide.arrow[-1])
    assert window.panel.reverse.isChecked()
    window.panel.set_target("direction")
    click(window, guide.axes["Z"].paths[0][-1])
    assert window.panel.reference() == {"kind": "global", "axis": "Z"}
    # Both projected X and Y shafts coincide for this camera. Each label
    # must still be separately addressable.
    window.viewport.camera_position = [(100, -100, 0), (0, 0, 0), (0, 0, 1)]
    window.panel.set_target("direction")
    targets = [axis.paths[0][-1] for axis in guide.axes.values()]
    assert np.linalg.norm(targets[1]-targets[0]) >= 22
    for name, target in zip("XY", targets):
        move(window, target)
        assert guide.hovered.ref == {"kind": "global", "axis": name}
