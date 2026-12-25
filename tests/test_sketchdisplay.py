"""Part Design sketches in the live Qt/VTK viewport."""

import os
from pathlib import Path
import time

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

from watcad import sketch
from watcad.document import PartDocument, circle, rectangle
from watcad.sketchdisplay import HIDDEN, HOVER, NORMAL, SELECTED
from gui_helpers import sample_window


def ready(window):
    deadline = time.monotonic() + 60
    while window.busy and time.monotonic() < deadline:
        QTest.qWait(20)
    assert not window.busy and window.history, window.statusBar().currentMessage()
    QApplication.processEvents()


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication(["watcad-test"])
    win = sample_window()
    win.show()
    ready(win)
    yield win
    win.close()
    app.processEvents()


def two_sketches(window):
    doc = PartDocument()
    first = doc.add_sketch({"plane": "XY"}, [rectangle(20, 20, 40, 30)])
    other = doc.add_sketch({"plane": "XY"}, [circle(100, 35, 20)])
    doc.sketches = [sketch.normalize(s) for s in doc.sketches]
    window._reset(doc)
    ready(window)
    window.viewport.set_view("top")
    return first["id"], other["id"]


def point(window, x, y, z=0):
    return QPoint(*map(round, window.viewport.qt_position([x, y, z])))


def test_curve_hover_click_deselect_and_space(window):
    first, other = two_sketches(window)
    layer, view = window.sketch_display, window.viewport
    edge = point(window, 40, 20)
    assert set(layer.actors) == {first, other}
    assert layer.actors[first].prop.color.hex_rgb == NORMAL
    assert view.rect().contains(point(window, 110, 35))
    item = window.items[("sketch", first)]
    none = Qt.MouseButton.NoButton
    QApplication.sendEvent(view, QMouseEvent(QEvent.Type.MouseMove, QPointF(edge), QPointF(edge),
                                            none, none, Qt.KeyboardModifier.NoModifier))
    assert layer.actors[first].prop.color.hex_rgb == HOVER
    assert item.foreground(0).color().name() == HOVER
    assert f"Sketch.1 / PartBody / {window.history.document.name}" in window.statusBar().currentMessage()
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=edge)
    assert window.tree.currentItem() is item
    assert window.selected_key == ("sketch", first)
    assert layer.actors[first].prop.color.hex_rgb == SELECTED
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=point(window, 40, 35))
    assert window.selected_key is None and window.tree.currentItem() is None
    assert layer.actors[first].prop.color.hex_rgb == NORMAL
    window.tree.setCurrentItem(item)
    QTest.keyClick(window.tree, Qt.Key.Key_Space)
    assert first not in layer.actors and layer.pick(edge.x(), edge.y()) is None
    assert item.foreground(0).color().name() == HIDDEN
    assert layer.bounds(None)[0] == pytest.approx(90)
    QTest.keyClick(view, Qt.Key.Key_Space)
    assert set(layer.actors) == {first, other}
    assert not window.history.dirty


def has_color(view, pos, color):
    """Read the real model framebuffer around a logical Qt point on either DPI."""
    image = view.grabFramebuffer()
    x = round(pos.x() * image.width() / view.width())
    y = round(pos.y() * image.height() / view.height())
    target = QColor(color).getRgb()[:3]
    return any(max(abs(a-b) for a, b in zip(target, image.pixelColor(i, j).getRgb())) < 5
               for i in range(x-3, x+4) for j in range(y-3, y+4))


def capture(window, name):
    if directory := os.environ.get("WATCAD_GUI_ARTIFACTS"):
        path = Path(directory)
        path.mkdir(parents=True, exist_ok=True)
        assert window.grab().save(str(path / f"{name}.png"))


def test_xray_sketch_solid_filters_and_support_selection(window):
    doc = PartDocument()
    base = doc.add_sketch({"plane": "XY"}, [rectangle(20, 20, 40, 30)])
    doc.add_feature("Pad", base["id"])
    behind = doc.add_sketch({"plane": "XY"}, [rectangle(30, 25, 20, 20)])
    outside = doc.add_sketch({"plane": "XY"}, [circle(100, 35, 20)])
    window._reset(doc)
    ready(window)
    layer, view = window.sketch_display, window.viewport
    view.set_view("top")
    front = point(window, 40, 25)
    sid = behind["id"]
    assert view.pick_surface(front.x(), front.y())[1][2] == pytest.approx(10)
    assert has_color(view, front, NORMAL)
    assert layer.pick(front.x(), front.y()) == sid
    capture(window, "sketch-xray")
    none = Qt.MouseButton.NoButton
    QApplication.sendEvent(view, QMouseEvent(QEvent.Type.MouseMove, QPointF(front), QPointF(front),
                                            none, none, Qt.KeyboardModifier.NoModifier))
    assert has_color(view, front, HOVER)
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=front)
    assert window.selected_key == ("sketch", sid) and has_color(view, front, SELECTED)
    capture(window, "sketch-xray-selected")
    layer.toggle(sid)
    assert layer.pick(front.x(), front.y()) is None and not has_color(view, front, SELECTED)
    layer.toggle(sid)
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("face"))
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=front)
    assert view.selection.kind == "face"
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("all"))
    edge = point(window, 110, 35)
    assert layer.pick(edge.x(), edge.y()) == outside["id"]
    for mode in ("face", "edge", "point"):
        window.mode_combo.setCurrentIndex(window.mode_combo.findData(mode))
        assert layer.pick(edge.x(), edge.y()) is None
        QTest.mouseDClick(view, Qt.MouseButton.LeftButton, pos=edge)
        QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=edge)
        assert window.state == "Idle" and window.selected_key is None
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("all"))
    window.start_sketch()
    assert window.state == "AwaitSupport"
    assert layer.pick(edge.x(), edge.y()) is None
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=front)
    assert window.panel.sketch["support"]["feature"] == doc.features[0]["id"]
    window.cancel_command()
    QTest.mouseDClick(view, Qt.MouseButton.LeftButton, pos=front)
    assert window.state == "Sketcher" and window.panel.sketch["id"] == sid
    assert not layer.renderer.GetDraw()
    window.cancel_command()
    assert layer.renderer.GetDraw() and has_color(view, front, NORMAL)


def test_xray_profile_and_rotation_axis_picking(window):
    doc = PartDocument()
    base = doc.add_sketch({"plane": "XY"}, [rectangle(20, 20, 40, 30)])
    doc.add_feature("Pad", base["id"])
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(30, 25, 20, 10)])
    axis = sketch.normalize(doc.add_sketch({"plane": "XY"}, []))
    line = sketch.add_line(axis, [26, 42], [54, 42], auto=False)
    doc.sketches[-1] = axis
    window._reset(doc)
    ready(window)
    view = window.viewport
    view.set_view("top")
    window.start_feature("Groove")
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=point(window, 40, 25))
    assert window.panel.sketch.currentData() == profile["id"]
    window.panel.set_target("axis")
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=point(window, 40, 42))
    assert window.panel.reference() == {"kind": "line", "sketch_id": axis["id"], "entity_id": line[1]}
    window.cancel_command()
    view.rotate(20, 11)
    edge = point(window, 40, 25)
    assert has_color(view, edge, NORMAL) and window.sketch_display.pick(edge.x(), edge.y()) == profile["id"]
    capture(window, "sketch-xray-tilted")


def test_single_point_visible_without_construction_lines(window):
    doc = PartDocument()
    profile = sketch.normalize(doc.add_sketch({"plane": "XY"}, []))
    anchor = sketch.point(profile, [50, 60])
    profile["entities"].append({"id": sketch.allocate(profile), "kind": "point",
                                "point": anchor[1], "construction": True})
    sketch.add_line(profile, [0, 0], [20, 20], construction=True, auto=False)
    doc.sketches = [profile]
    window._reset(doc)
    ready(window)
    window.viewport.set_view("top")
    layer = window.sketch_display
    sid = profile["id"]
    assert layer.actors[sid].mapper.dataset.n_points == 1
    marker = point(window, 50, 60)
    assert layer.pick(marker.x(), marker.y()) == sid


def test_feature_preview_commit_history_and_manual_visibility(window):
    first, other = two_sketches(window)
    layer = window.sketch_display
    layer.toggle(other)
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("point"))
    window.start_feature("Pad")
    QTest.mouseClick(window.viewport, Qt.MouseButton.LeftButton, pos=point(window, 40, 20))
    assert window.panel.sketch.currentData() == first
    window.evaluate_feature(False)
    ready(window)
    assert window.preview_active
    assert set(layer.actors) == {first}
    window.cancel_command()
    assert window.mode_combo.currentData() == window.viewport.mode == "point"
    assert set(layer.actors) == {first}
    window.start_feature("Pad")
    window.panel.sketch.setCurrentIndex(window.panel.sketch.findData(first))
    assert window.selected_key == ("sketch", first)
    window.evaluate_feature(True)
    ready(window)
    assert window.history.snapshot["metrics"]["volume"] == pytest.approx(12000)
    assert not layer.actors
    window.undo()
    assert set(layer.actors) == {first}
    window.redo()
    assert not layer.actors
    layer.toggle(first)
    window.undo()
    window.redo()
    assert set(layer.actors) == {first}
    window.open_sample()
    ready(window)
    assert window.mode_combo.currentData() == window.viewport.mode == "point"
    assert not window.sketch_display.actors
    assert set(layer.actors) == {first}


def test_context_menu_and_hidden_sketch_on_moving_support(window):
    layer = window.sketch_display
    assert not layer.actors
    sid = window.history.document.sketches[1]["id"]
    tree = window.tree
    item = window.items[("sketch", sid)]
    item.parent().setExpanded(True)
    tree.customContextMenuRequested.emit(tree.visualItemRect(item).center())
    menu = tree.findChild(QMenu)
    show, = (action for action in menu.actions() if action.text() == "Show")
    assert show.isEnabled()
    show.trigger()
    menu.close()
    assert layer.actors[sid].bounds[4] == pytest.approx(10)
    pad = window.history.document.features[0]
    window.start_feature("Pad", pad["id"])
    window.panel.length.setValue(15)
    window.evaluate_feature(False)
    ready(window)
    assert layer.actors[sid].bounds[4] == pytest.approx(15)
    window.cancel_command()
    assert layer.actors[sid].bounds[4] == pytest.approx(10)


def test_failed_pad_and_fresh_id_on_new_undo_branch(window):
    window.new_part()
    ready(window)
    window._open_sketch({"plane": "XY"})
    sketch.add_line(window.panel.sketch, [20, 30], [60, 30])
    window.finish_sketch()
    ready(window)
    sid = window.history.document.sketches[0]["id"]
    window.start_feature("Pad")
    window.evaluate_feature(True)
    ready(window)
    assert window.panel.error.text() and not window.history.document.features
    assert sid in window.sketch_display.actors
    window.cancel_command()
    window.sketch_display.toggle(sid)
    window.undo()
    assert not window.history.document.sketches
    window._open_sketch({"plane": "YZ"})
    sketch.add_arc(window.panel.sketch, [40, 40], 10, 0., 1.)
    window.finish_sketch()
    ready(window)
    new_id = window.history.document.sketches[0]["id"]
    assert new_id != sid
    assert new_id in window.sketch_display.actors and sid not in window.sketch_display.actors


def test_exit_and_double_click_reedit(window):
    window.new_part()
    ready(window)
    window.tree.setCurrentItem(window.items[("plane", "XY")])
    window.start_sketch()
    sketch.add_rectangle(window.panel.sketch, [300, 200], [340, 220])
    window.finish_sketch()
    ready(window)
    sid = window.history.document.sketches[0]["id"]
    assert window.selected_key == ("sketch", sid)
    assert window.viewport.rect().contains(point(window, 340, 220))
    window.start_feature("Pad")
    assert window.panel.sketch.currentData() == sid
    window.cancel_command()
    view = window.viewport
    QTest.mouseDClick(view, Qt.MouseButton.LeftButton, pos=point(window, 320, 200))
    assert window.state == "Sketcher"
    assert view.rect().contains(point(window, 340, 220))
    assert not view.pointer.buttons
    assert not window.sketch_display.actors[sid].GetVisibility()
    window.cancel_command()
    assert window.sketch_display.actors[sid].GetVisibility()
