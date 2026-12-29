"""Camera and plane editing together in the live Qt/VTK workbench."""

import os
from pathlib import Path
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad import sketch as sk
from watcad.cadview import to_world
from gui_helpers import sample_window


LEFT, MID, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton
ALT, NONE = Qt.KeyboardModifier.AltModifier, Qt.KeyboardModifier.NoModifier


def ready(window):
    deadline = time.monotonic() + 30
    while window.busy or getattr(window.panel, "solving", False):
        assert time.monotonic() < deadline, window.statusBar().currentMessage()
        QTest.qWait(15)
    QApplication.processEvents()


@pytest.fixture(scope="module")
def window():
    app = QApplication.instance() or QApplication(["watcad-sketch-navigation"])
    win = sample_window()
    win.show()
    ready(win)
    yield win
    win.close()
    app.processEvents()


@pytest.fixture(autouse=True)
def reset(window):
    yield
    if window.panel:
        window.cancel_command()
    QApplication.processEvents()


def capture(window, name):
    if path := os.environ.get("WATCAD_GUI_ARTIFACTS"):
        Path(path).mkdir(parents=True, exist_ok=True)
        assert window.grab().save(str(Path(path) / f"sketch-{name}.png"))


def pixel(editor, xy):
    return QPointF(*editor.screen(xy)).toPoint()


def move(view, pos, buttons=Qt.MouseButton.NoButton, modifier=NONE):
    point = QPointF(pos)
    QApplication.sendEvent(view, QMouseEvent(QEvent.Type.MouseMove, point, point,
                          Qt.MouseButton.NoButton, buttons, modifier))
    QApplication.processEvents()


def drag(view, start, delta, button=LEFT, modifier=NONE):
    end = start + delta
    QTest.mousePress(view, button, modifier, start)
    move(view, end, button, modifier)
    QTest.mouseRelease(view, button, modifier, end)
    QApplication.processEvents()


def camera(view):
    return np.array(tuple(view.camera_position)), view.camera.parallel_scale


@pytest.mark.parametrize("plane", ["XY", "YZ", "ZX", "face"])
def test_rotated_plane_matches_vtk_and_cancel_restores_camera(window, plane):
    view = window.viewport
    view.set_view("iso")
    view.pan(20, 42)
    original, scale = camera(view)
    support = {"plane": plane}
    if plane == "face":
        top = next(f for f in window.history.snapshot["faces"] if f["planar"] and f["role"] == 2)
        support = {"feature": top["feature"], "role": top["role"]}
    window._open_sketch(support)
    ready(window)
    editor = window.panel
    assert window.normal_action.isVisible()
    normal = np.array(view.camera.direction)
    drag(view, QPoint(420, 260), QPoint(95, 54), modifier=ALT)
    assert not np.allclose(view.camera.direction, normal)
    for xy in ([0, 0], [20, -10], [-6, 15]):
        expected = view.qt_position(to_world(view.sketch_frame, [xy])[0])
        assert editor.screen(xy) == pytest.approx(expected)
        assert view.plane_coordinates(*expected) == pytest.approx(xy, abs=1e-8)
    p = pixel(editor, [24, 12])
    target = view.plane_coordinates(p.x(), p.y())
    QTest.mouseClick(view, MID, pos=p)
    assert view.rotation_center == pytest.approx(to_world(view.sketch_frame, [target])[0])
    assert editor.screen(target) == pytest.approx([view.width()/2, view.height()/2])
    view.pan(-40, 12)
    target = view.plane_coordinates(view.width()/2, view.height()/2)
    window.normal_action.trigger()
    assert view.camera.direction == pytest.approx(normal)
    assert editor.screen(target) == pytest.approx([view.width()/2, view.height()/2])
    assert not editor.session.undo_stack
    window.cancel_command()
    assert not window.normal_action.isVisible()
    assert camera(view)[0] == pytest.approx(original)
    assert view.camera.parallel_scale == pytest.approx(scale)


def test_angled_edit_pan_zoom_and_edge_on_recovery(window):
    view = window.viewport
    window._open_sketch({"plane": "XY"})
    ready(window)
    editor = window.panel
    window.set_sketch_tool("line")
    QTest.mouseClick(view, LEFT, pos=pixel(editor, [28, 22]))
    pending = [p[:] for p in editor.pending]
    assert pending == [[28, 22]]
    for button in (LEFT, RIGHT):
        start = view.rect().center()
        end = start + QPoint(37, 23)
        before = np.array(view.camera.direction)
        QTest.mousePress(view, MID, pos=start)
        QTest.mousePress(view, button, pos=start)
        move(view, end, MID | button)
        assert view.navigation.mode == "rotate"
        assert not np.allclose(view.camera.direction, before)
        QTest.mouseRelease(view, button, pos=end)
        QTest.mouseRelease(view, MID, pos=end)
        assert editor.pending == pending
    before = editor.screen(pending[0])
    drag(view, start, QPoint(15, -21), MID)
    assert editor.screen(pending[0]) == pytest.approx(before + [15, -21])
    scale = view.camera.parallel_scale
    p = QPointF(start)
    QApplication.sendEvent(view, QWheelEvent(p, p, QPoint(), QPoint(0, 120),
        Qt.MouseButton.NoButton, NONE, Qt.ScrollPhase.NoScrollPhase, False))
    assert view.camera.parallel_scale < scale
    assert editor.pending == pending and not editor.session.undo_stack
    view.set_view("front")
    ready(window)
    assert editor.projection.edge_on and view.plane_coordinates(40, 50) is None
    assert "edge-on" in window.statusBar().currentMessage()
    QTest.mouseClick(view, LEFT, pos=start)
    # A deferred release from a solve may also arrive without a mouse event.
    editor.pointer("release", 45, 28, False)
    assert editor.pending == pending and not editor.sketch["entities"]
    window.normal_action.trigger()
    drag(view, start, QPoint(-100, 42), modifier=ALT)
    assert not editor.projection.edge_on
    assert editor.pending == pending
    QTest.mouseClick(view, LEFT, pos=pixel(editor, [52, 36]))
    ready(window)
    assert len(editor.sketch["entities"]) == 1
    line = next(iter(editor.annotations.curves.values()))
    assert np.allclose(line["points"], [[28, 22], [52, 36]])
    original = camera(view)[0]
    a, b = pixel(editor, [52, 36]), pixel(editor, [64, 27])
    drag(view, a, b-a)
    ready(window)
    assert camera(view)[0] == pytest.approx(original)
    # The move follows the actual mouse pixel, without rounding to the creation grid.
    assert np.allclose(editor.annotations.curves[line["id"]]["points"][1], editor.unproject((b.x(), b.y())))
    assert editor.selection
    start = pixel(editor, [-27, -18])
    assert editor.hit([-27, -18]) is None
    drag(view, start, QPoint(50, -18), modifier=ALT)
    assert editor.selection and not np.allclose(camera(view)[0], original)
    QTest.mouseClick(view, LEFT, pos=start)
    assert not editor.selection


def test_window_selection_preview_cancel_toggle_delete_and_undo(window):
    window.new_part()
    ready(window)
    window._open_sketch({"plane": "XY"})
    ready(window)
    view, editor = window.viewport, window.panel
    data = sk.normalize(editor.sketch)
    line = sk.add_line(data, [-26, 8], [-10, 8], auto=False)
    horizontal = sk.add_constraint(data, "horizontal", [line], label=[-18, 16])
    length = sk.add_constraint(data, "length", [line], 16, label=[-18, -6])
    circle = sk.add_circle(data, [20, 12], 4)
    editor.session.commit(data)
    before = editor.sketch
    editor.selection[:] = [circle]
    editor.show_constraints = editor.show_dimensions = True
    editor.draw()
    ready(window)
    initial = camera(view)[0]
    start, end = pixel(editor, [-33, 23]), pixel(editor, [-4, -12])
    enclosed = {line, ("c", horizontal["id"]), ("c", length["id"])}
    QTest.mousePress(view, LEFT, pos=start)
    move(view, end, LEFT)
    assert set(editor.displayed_selection) == enclosed
    assert window.selection_label.text() == "3 selected"
    assert camera(view)[0] == pytest.approx(initial)
    QTest.keyClick(view, Qt.Key.Key_Escape)
    QTest.mouseRelease(view, LEFT, pos=end)
    assert editor.selection == [circle] and editor.selection_box is None
    for expected in (enclosed | {circle}, {circle}):
        drag(view, end, start - end, modifier=Qt.KeyboardModifier.ControlModifier)
        assert set(editor.selection) == expected
    editor.show_constraints = editor.show_dimensions = False
    editor.draw()
    ready(window)
    drag(view, start, end - start)
    assert editor.selection == [line]
    editor.show_constraints = editor.show_dimensions = True
    editor.draw()
    ready(window)
    drag(view, end, start - end)
    assert set(editor.selection) == enclosed and editor.sketch == before
    assert editor.enclosed_labels == enclosed - {line}
    QTest.keyClick(view, Qt.Key.Key_Delete)
    ready(window)
    assert [e["id"] for e in editor.sketch["entities"]] == [circle[1]]
    assert not editor.sketch["constraints"]
    editor.undo()
    assert editor.sketch == before
    assert camera(view)[0] == pytest.approx(initial)


def test_normal_view_after_fit_on_an_end_on_line(window):
    window._open_sketch({"plane": "XY"})
    ready(window)
    view, editor = window.viewport, window.panel
    window.set_sketch_tool("line")
    endpoints = ([25, 8], [25, 54])
    for p in endpoints:
        QTest.mouseClick(view, LEFT, pos=pixel(editor, p))
    ready(window)
    view.set_view("front")
    assert editor.projection.edge_on
    window.normal_action.trigger()
    assert all(view.rect().contains(pixel(editor, p)) for p in endpoints)


def test_tilted_circle_trim_and_finite_axis_selection(window):
    window._open_sketch({"plane": "XY"})
    ready(window)
    view, editor = window.viewport, window.panel
    view.rotate(-80, 55)
    view.rotate(24, 18)
    window.set_sketch_tool("constraints")
    for i, ref in enumerate((sk.H_AXIS, sk.V_AXIS)):
        tip, label = editor.projection.axis(i)
        assert editor.hit(editor.unproject(label)) == ref
        beyond = tip + (tip - editor.projection.origin)
        assert editor.hit(editor.unproject(beyond)) is None

    def click(xy):
        QTest.mouseClick(view, LEFT, pos=pixel(editor, xy))
        ready(window)

    window.set_sketch_tool("circle")
    click([45, 27])
    click([45, 43])
    # While a curve is selected, orbiting over that curve must not drag it.
    before = editor.sketch
    start = pixel(editor, [45, 43])
    end = start + QPoint(-33, -24)
    QTest.mousePress(view, LEFT, ALT, start)
    move(view, end, LEFT, ALT)
    assert view.navigation.mode == "rotate"
    capture(window, "rotating")
    QTest.mouseRelease(view, LEFT, ALT, end)
    assert editor.sketch is before
    window.set_sketch_tool("axis")
    click([21, 27])
    click([69, 27])
    window.set_sketch_tool("trim")
    move(view, pixel(editor, [45, 43]))
    assert editor.preview["kind"] == "arc" and not editor.trim_warning
    capture(window, "tilted-trim")
    click([45, 43])
    arc = next(e for e in editor.annotations.curves.values() if e["kind"] == "arc")
    assert arc["radius"] == pytest.approx(16)
    assert editor.hit([45, 11]) == ("e", arc["id"])
    assert editor.hit([45, 43]) is None
    editor.undo()
    assert any(e["kind"] == "circle" for e in editor.sketch["entities"])


def test_live_rectangle_on_tilted_sketch_dimension_and_pad(window):
    window.new_part()
    ready(window)
    view = window.viewport
    original, scale = camera(view)
    window._open_sketch({"plane": "XY"})
    ready(window)
    editor = window.panel
    window.set_sketch_tool("rectangle")
    QTest.mouseClick(view, LEFT, pos=pixel(editor, [-10, -5]))
    move(view, pixel(editor, [10, 5]))
    capture(window, "normal")
    a, b = QPoint(540, 335), QPoint(640, 409)
    QTest.mousePress(view, LEFT, ALT, a)
    move(view, b, LEFT, ALT)
    assert view.navigation.mode == "rotate"
    QTest.mouseRelease(view, LEFT, ALT, b)
    assert editor.tool == "rectangle" and editor.pending == [[-10, -5]]
    move(view, pixel(editor, [10, 5]))
    assert editor.hover == [10, 5]
    capture(window, "tilted")
    editor.numeric()
    editor.input.fields["Width (mm)"].setValue(20)
    editor.input.fields["Height (mm)"].setValue(10)
    editor.input.accept()
    ready(window)
    assert len(editor.sketch["entities"]) == 4
    direction = np.array(view.camera.direction)
    view.fit()
    ready(window)
    assert view.camera.direction == pytest.approx(direction)
    capture(window, "angled-dimensions")
    dx = next(c for c in editor.sketch["constraints"] if c["kind"] == "length" and c["value"] == 20)
    label = next(rect.center() for rect, i in editor.label_hits if i == dx["id"])
    end = label.toPoint() + QPoint(42, -26)
    drag(view, label.toPoint(), end-label.toPoint())
    ready(window)
    changed = next(c for c in editor.sketch["constraints"] if c["id"] == dx["id"])
    assert editor.screen(changed["label"]) == pytest.approx([end.x(), end.y()])
    editor.undo()
    window.finish_sketch()
    ready(window)
    assert window.panel is None
    assert camera(view)[0] == pytest.approx(original)
    assert view.camera.parallel_scale == pytest.approx(scale)
    window.start_feature("Pad")
    window.evaluate_feature(True)
    ready(window)
    assert window.history.snapshot["metrics"]["volume"] == pytest.approx(2000)



def test_small_circle_on_tilted_plane_picks_the_rim_and_uses_sketch_distances(window):
    window._open_sketch({"plane": "XY"})
    ready(window)
    view, editor = window.viewport, window.panel
    drag(view, QPoint(420, 260), QPoint(95, 54), modifier=ALT)
    before = camera(view)[0]
    data = sk.normalize(editor.sketch)
    center = [14., 13.]
    radius = 6 / editor.scale  # The whole circle lies inside the center's 8 px tolerance.
    circle = sk.add_circle(data, center, radius)
    editor.session.commit(data)
    editor.draw()
    start = pixel(editor, [center[0]+radius, center[1]])
    end = pixel(editor, [center[0]+8, center[1]+13])
    assert editor.hit(center) == sk.endpoints(editor.sketch, circle)[0]
    assert editor.hit(editor.unproject((start.x(), start.y()))) == circle
    drag(view, start, end-start)
    ready(window)
    result = sk.curve(editor.sketch, circle)
    assert result["center"] == pytest.approx(center)
    expected = np.linalg.norm(editor.unproject((end.x(), end.y())) - center)
    assert result["radius"] == pytest.approx(expected)
    assert camera(view)[0] == pytest.approx(before)
