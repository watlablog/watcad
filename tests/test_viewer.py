"""Real Qt/VTK integration tests; run on a macOS desktop, not a mock renderer."""

import os
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("PySide6", reason="Install the gui extra for desktop tests")
pytest.importorskip("pyvistaqt", reason="Install the gui extra for desktop tests")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QNativeGestureEvent, QPointingDevice, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMainWindow

from watcad.viewport import Viewport
from watcad.viewdata import Selection, prepare_cases
from watcad.viewport import SELECTED_COLOR


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["watcad-test"])


@pytest.fixture(scope="module")
def cases():
    return prepare_cases()


@pytest.fixture
def window(app, cases):
    window = QMainWindow()
    window.resize(1000, 720)
    window.viewport = Viewport(window)
    window.setCentralWidget(window.viewport)
    window.viewport.set_data(cases[4]["display"])
    window.viewport.set_view("iso")
    window.show()
    QTest.qWait(150)
    app.processEvents()
    window.viewport.redraw()
    yield window
    window.viewport.dispose()
    window.close()
    app.processEvents()


def click_world(viewport, point):
    x, y = viewport.qt_position(point)
    QTest.mouseClick(viewport.interactor, Qt.MouseButton.LeftButton, pos=QPoint(round(x), round(y)))


def test_real_render_top_face_and_holes(window):
    viewport = window.viewport
    # Qt owns this OpenGL context; vtkGenericOpenGLRenderWindow's standalone
    # SupportsOpenGL probe does not create/test a Qt context.
    assert viewport.isValid()
    assert not viewport.grabFramebuffer().isNull()
    assert len(viewport.renderer.lights) > 0
    viewport.set_view("top")
    click_world(viewport, (50, 30, 10))
    selected = viewport.selection
    assert selected.kind == "face"
    mask = viewport.data.face_ids == selected.index
    assert mask.sum() > 1
    assert np.all(viewport.surface.cell_data["colors"][mask] == SELECTED_COLOR)
    top_triangles = viewport.data.points[viewport.data.triangles[mask]]
    assert np.allclose(top_triangles[:, :, 2], 10)
    for x, y in ((10, 10), (10, 50), (90, 10), (90, 50)):
        assert viewport.pick_surface(*viewport.qt_position((x, y, 10))) is None
    click_world(viewport, (10, 10, 10))
    assert viewport.selection is None
    artifacts = os.environ.get("WATCAD_GUI_ARTIFACTS")
    if artifacts:
        directory = Path(artifacts)
        directory.mkdir(parents=True, exist_ok=True)
        window.grab().save(str(directory / "viewer-top.png"))
        click_world(viewport, (50, 30, 10))
        window.grab().save(str(directory / "viewer-top-selected.png"))
        viewport.set_view("iso")
        viewport.select(None)
        window.grab().save(str(directory / "viewer-isometric.png"))
        viewport.camera.position = (150, 130, 305)
        viewport.camera.focal_point = (50, 30, 5)
        viewport.camera.up = (0, 1, 0)
        viewport.fit()
        window.grab().save(str(directory / "viewer-through-holes.png"))
        (directory / "opengl.txt").write_text(viewport.render_window.ReportCapabilities())


def test_cylinder_edge_selection_and_hidden_edge(window):
    viewport = window.viewport
    # Visible portion of the far wall through the top opening, viewed from +XYZ.
    point = (10 - 3 / np.sqrt(2), 10 - 3 / np.sqrt(2), 9.5)
    hit = viewport.pick(*viewport.qt_position(point), "face")
    assert hit and hit.kind == "face"
    normals = viewport.data.normals[viewport.data.face_ids == hit.index]
    assert np.allclose(normals[:, 2], 0, atol=1e-6)
    viewport.set_view("top")
    viewport.mode = "edge"
    hit = viewport.pick(*viewport.qt_position((13, 10, 10)))
    assert hit and hit.kind == "edge"
    viewport.select(hit)
    assert np.allclose(viewport.data.edges[hit.index][:, 2], 10)
    assert viewport.highlight_actor is not None
    # A bottom boundary under solid material must not be picked from above.
    bottom = next(i for i, edge in enumerate(viewport.data.edges)
                  if np.allclose(edge[:, 2], 0) and np.ptp(edge[:, 0]) > 50)
    viewport.boundary_picker.InitializePickList()
    # Restrict to the actual bottom line for this occlusion assertion.
    import pyvista as pv
    edge = viewport.data.edges[bottom]
    actor = viewport.add_mesh(pv.PolyData(edge.copy(), lines=np.r_[len(edge), np.arange(len(edge))]),
                              reset_camera=False)
    viewport.boundary_picker.AddPickList(actor)
    px, py = viewport._display_xy(*viewport.qt_position(edge.mean(axis=0)))
    assert viewport.boundary_picker.Pick(px, py, 0, viewport.renderer)
    assert np.allclose(viewport.boundary_picker.GetPickPosition()[2], 0)
    assert viewport.pick(*viewport.qt_position(edge.mean(axis=0))) is None


def test_switch_invalidates_selection_and_keeps_camera(window, cases):
    viewport = window.viewport
    viewport.select(Selection(viewport.generation, "face", 0))
    stale = viewport.selection
    camera = tuple(viewport.camera_position)
    viewport.set_data(cases[1]["display"])
    assert viewport.selection is None
    assert not viewport.select(stale)
    assert tuple(viewport.camera_position) == camera
    viewport.set_data(cases[0]["display"])
    assert len(set(viewport.data.face_ids)) == 6
    assert len(viewport.renderer.lights) > 0


def mouse(viewport, kind, point, button, buttons, modifiers=Qt.KeyboardModifier.NoModifier):
    event = QMouseEvent(kind, QPointF(*point), QPointF(*point), button, buttons, modifiers)
    QApplication.sendEvent(viewport.interactor, event)


def test_mouse_chords_camera_and_focus_reset(window):
    viewport = window.viewport
    middle, left, none = Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    press, move, release = QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease
    original = np.array(viewport.camera.position)
    mouse(viewport, press, (100, 100), middle, middle)
    mouse(viewport, move, (140, 120), none, middle)
    assert not np.allclose(viewport.camera.position, original)
    direction = np.array(viewport.camera.direction)
    mouse(viewport, press, (140, 120), left, left | middle)
    mouse(viewport, move, (180, 140), none, left | middle)
    assert not np.allclose(viewport.camera.direction, direction)
    mouse(viewport, release, (180, 140), left, middle)
    mouse(viewport, release, (180, 140), middle, none)
    assert viewport.selection is None
    scale = viewport.camera.parallel_scale
    mouse(viewport, press, (100, 100), middle, middle)
    mouse(viewport, press, (100, 100), left, middle | left)
    mouse(viewport, release, (100, 100), left, middle)
    mouse(viewport, move, (100, 150), none, middle)
    assert viewport.camera.parallel_scale > scale
    QApplication.sendEvent(viewport.interactor, QEvent(QEvent.Type.FocusOut))
    assert not viewport.pointer.buttons
    viewport.fit()
    assert viewport.camera.parallel_projection


def test_trackpad_mouse_wheel_and_escape(window):
    viewport = window.viewport
    direction = np.array(viewport.camera.direction)
    alt, left, none = Qt.KeyboardModifier.AltModifier, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    mouse(viewport, QEvent.Type.MouseButtonPress, (100, 100), left, left, alt)
    mouse(viewport, QEvent.Type.MouseMove, (130, 110), none, left, alt)
    mouse(viewport, QEvent.Type.MouseButtonRelease, (130, 110), left, none, alt)
    assert not np.allclose(direction, viewport.camera.direction)
    scale = viewport.camera.parallel_scale
    wheel = QWheelEvent(QPointF(100, 100), QPointF(100, 100), QPoint(), QPoint(0, 120), none,
                        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(viewport.interactor, wheel)
    assert viewport.camera.parallel_scale < scale
    original = np.array(viewport.camera.position)
    scroll = QWheelEvent(QPointF(100, 100), QPointF(100, 100), QPoint(20, 30), QPoint(), none,
                         Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False)
    QApplication.sendEvent(viewport.interactor, scroll)
    assert not np.allclose(original, viewport.camera.position)
    scale = viewport.camera.parallel_scale
    pinch = QNativeGestureEvent(Qt.NativeGestureType.ZoomNativeGesture, QPointingDevice.primaryPointingDevice(),
                                2, QPointF(100, 100), QPointF(100, 100), QPointF(100, 100), .2, QPointF())
    QApplication.sendEvent(viewport.interactor, pinch)
    assert viewport.camera.parallel_scale == pytest.approx(scale / 1.2)
    viewport.select(Selection(viewport.generation, "face", 0))
    QTest.keyClick(viewport.interactor, Qt.Key.Key_Escape)
    assert viewport.selection is None


@pytest.mark.parametrize("button", [Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton])
def test_catia_rotate_click_zoom_and_resume_pan(window, button):
    viewport = window.viewport
    middle, none = Qt.MouseButton.MiddleButton, Qt.MouseButton.NoButton
    press, move, release = QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease
    mouse(viewport, press, (100, 100), middle, middle)
    direction = np.array(viewport.camera.direction)
    mouse(viewport, press, (100, 100), button, middle | button)
    mouse(viewport, move, (120, 130), none, middle | button)
    assert not np.allclose(viewport.camera.direction, direction)
    mouse(viewport, release, (120, 130), button, middle)
    direction = np.array(viewport.camera.direction)
    position = np.array(viewport.camera.position)
    mouse(viewport, move, (140, 150), none, middle)
    assert np.allclose(viewport.camera.direction, direction)
    assert not np.allclose(viewport.camera.position, position)
    # Click secondary button while continuing to hold middle: switch to zoom.
    mouse(viewport, press, (140, 150), button, middle | button)
    mouse(viewport, release, (140, 150), button, middle)
    scale = viewport.camera.parallel_scale
    position = np.array(viewport.camera.position)
    mouse(viewport, move, (140, 120), none, middle)
    assert viewport.camera.parallel_scale < scale
    assert np.allclose(viewport.camera.position, position)
    mouse(viewport, release, (140, 120), middle, none)
    assert viewport.selection is None
    assert not viewport.pointer.buttons


def test_physical_control_middle_zoom(window):
    viewport = window.viewport
    middle, none = Qt.MouseButton.MiddleButton, Qt.MouseButton.NoButton
    control = Qt.KeyboardModifier.MetaModifier if sys.platform == "darwin" else Qt.KeyboardModifier.ControlModifier
    scale = viewport.camera.parallel_scale
    position = np.array(viewport.camera.position)
    mouse(viewport, QEvent.Type.MouseButtonPress, (100, 100), middle, middle, control)
    mouse(viewport, QEvent.Type.MouseMove, (100, 130), none, middle, control)
    assert viewport.camera.parallel_scale > scale
    assert np.allclose(viewport.camera.position, position)
    mouse(viewport, QEvent.Type.MouseButtonRelease, (100, 130), middle, none, control)
    assert viewport.selection is None


def test_middle_click_centers_surface_and_background_rotation_pivot(window):
    viewport = window.viewport
    viewport.set_view("top")
    viewport.select(Selection(viewport.generation, "face", 0))
    selection = viewport.selection
    direction = np.array(viewport.camera.direction)
    distance = viewport.camera.distance
    scale = viewport.camera.parallel_scale
    x, y = viewport.qt_position((35, 25, 10))
    cursor = QPoint(round(x), round(y))
    picked = viewport.pick_surface(cursor.x(), cursor.y())[1]
    QTest.mouseClick(viewport.interactor, Qt.MouseButton.MiddleButton, pos=cursor)
    pivot = viewport.rotation_center.copy()
    center = (viewport.interactor.width() / 2, viewport.interactor.height() / 2)
    assert np.allclose(pivot, picked)
    assert pivot[2] == pytest.approx(10)
    assert np.allclose(viewport.qt_position(pivot), center)
    assert np.allclose(viewport.camera.focal_point, pivot)
    assert np.allclose(viewport.camera.direction, direction)
    assert viewport.camera.distance == pytest.approx(distance)
    assert viewport.camera.parallel_scale == scale
    viewport.rotate(30, 20)
    assert np.allclose(viewport.qt_position(pivot), center)
    cursor = QPoint(10, 10)
    assert viewport.pick_surface(cursor.x(), cursor.y()) is None
    previous_pivot = pivot
    direction = np.array(viewport.camera.direction)
    QTest.mouseClick(viewport.interactor, Qt.MouseButton.MiddleButton, pos=cursor)
    pivot = viewport.rotation_center.copy()
    assert not np.allclose(pivot, previous_pivot)
    assert np.dot(pivot - previous_pivot, direction) == pytest.approx(0, abs=1e-10)
    assert np.allclose(viewport.qt_position(pivot), center)
    assert np.allclose(viewport.camera.direction, direction)
    assert viewport.camera.distance == pytest.approx(distance)
    assert viewport.camera.parallel_scale == scale
    viewport.rotate(20, 10)
    assert np.allclose(viewport.qt_position(pivot), center)
    assert viewport.selection == selection


@pytest.mark.parametrize("on_shape", [True, False])
def test_plain_left_drag_rotates_and_click_still_selects(window, on_shape):
    viewport = window.viewport
    viewport.set_view("top")
    viewport.select(Selection(viewport.generation, "face", 0))
    selected = viewport.selection
    start = viewport.qt_position((50, 30, 10)) if on_shape else (10, 10)
    end = (start[0] + 30, start[1] + 20)
    direction = np.array(viewport.camera.direction)
    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    mouse(viewport, QEvent.Type.MouseButtonPress, start, left, left)
    mouse(viewport, QEvent.Type.MouseMove, end, none, left)
    mouse(viewport, QEvent.Type.MouseButtonRelease, end, left, none)
    assert not np.allclose(viewport.camera.direction, direction)
    assert viewport.selection == selected
    assert not viewport.pointer.buttons
    viewport.set_view("top")
    viewport.select(None)
    click_world(viewport, (50, 30, 10))
    assert viewport.selection and viewport.selection.kind == "face"


def test_global_axes_stay_top_right_and_follow_camera(window, cases):
    viewport = window.viewport

    def check_axes():
        image = viewport.grabFramebuffer()  # flush Qt's deferred VTK render
        widget = viewport.renderer.axes_widget
        assert widget.GetEnabled()
        assert not widget.GetInteractive()
        left, bottom, right, top = widget.GetViewport()
        assert .7 <= left < right <= 1
        assert .7 <= bottom < top <= 1
        axes_camera = widget.GetRenderer().GetActiveCamera()
        assert np.allclose(axes_camera.GetDirectionOfProjection(), viewport.camera.direction)
        assert np.allclose(axes_camera.GetViewUp(), viewport.camera.up)
        return image.copy(int(image.width() * .75), 0, int(image.width() * .25), int(image.height() * .25))

    viewport.set_view("top")
    before = check_axes()
    viewport.rotate(70, 40)
    after = check_axes()
    assert before != after
    renderers = viewport.render_window.GetRenderers().GetNumberOfItems()
    for index in (0, 1, 2):
        old_widget = viewport.renderer.axes_widget
        viewport.set_data(cases[(0, 1, 4)[index]]["display"])
        assert not old_widget.GetEnabled()
        assert viewport.render_window.GetRenderers().GetNumberOfItems() == renderers
        check_axes()
    viewport.pan(30, 20)
    viewport.zoom(.3)
    check_axes()
    window.resize(1000, 680)
    QTest.qWait(100)
    check_axes()
    artifacts = os.environ.get("WATCAD_GUI_ARTIFACTS")
    if artifacts:
        window.grab().save(str(Path(artifacts) / "viewer-global-axes.png"))


def test_navigation_overlay_center_size_and_cursor_transitions(window):
    v = window.viewport
    middle, left, none = Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    press, move, release = QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease
    v.set_tool_cursor(Qt.CursorShape.CrossCursor)
    active = []
    v.navigation_changed.connect(active.append)
    guide = v.navigation
    assert guide.isHidden() and guide.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    mouse(v, press, (312, 120), middle, middle)
    assert guide.isVisible() and guide.mode == "pan"
    assert v.cursor().shape() == Qt.CursorShape.SizeAllCursor
    axes = guide.axes()
    mouse(v, move, (373, 138), none, middle)
    assert np.allclose(guide.axes(), axes)
    assert np.allclose(v.qt_position(v.rotation_center), [v.width()/2, v.height()/2])
    mouse(v, press, (373, 138), left, middle | left)
    assert guide.mode == "rotate" and not v.cursor().pixmap().isNull()
    axes = guide.axes()
    mouse(v, move, (398, 163), none, middle | left)
    assert not np.allclose(guide.axes(), axes)
    window.resize(910, 625)
    QApplication.processEvents()
    assert guide.geometry() == v.rect()
    assert not guide.grab().isNull()
    mouse(v, release, (398, 163), left, middle)
    assert guide.mode == "pan"
    mouse(v, press, (398, 163), left, middle | left)
    mouse(v, release, (398, 163), left, middle)
    assert guide.mode == "zoom" and not v.cursor().pixmap().isNull()
    mouse(v, release, (398, 163), middle, none)
    assert guide.isHidden() and v.cursor().shape() == Qt.CursorShape.CrossCursor
    assert active == [True, False]
    mouse(v, press, (390, 155), left, left)
    mouse(v, move, (392, 155), none, left)
    assert guide.isHidden()
    mouse(v, move, (394, 155), none, left)
    assert guide.mode == "rotate"
    QApplication.sendEvent(v, QEvent(QEvent.Type.FocusOut))
    assert guide.isHidden() and not v.pointer.buttons


def test_scroll_pinch_pivot_and_expiry_do_not_interrupt_new_gesture(window):
    v = window.viewport
    center = QPointF(220, 210)
    none, middle = Qt.MouseButton.NoButton, Qt.MouseButton.MiddleButton
    modifiers = Qt.KeyboardModifier.NoModifier

    def wheel(px, angle, phase):
        QApplication.sendEvent(v, QWheelEvent(center, center, QPoint(*px), QPoint(0, angle),
                                              none, modifiers, phase, False))

    wheel((8, -10), 0, Qt.ScrollPhase.ScrollUpdate)
    assert v.navigation.mode == "pan"
    wheel((0, 0), 0, Qt.ScrollPhase.ScrollEnd)
    assert v.navigation.isHidden()
    gesture = QNativeGestureEvent(Qt.NativeGestureType.ZoomNativeGesture, QPointingDevice.primaryPointingDevice(),
                                  2, center, center, center, .1, QPointF())
    QApplication.sendEvent(v, gesture)
    assert v.navigation.mode == "zoom"
    QTest.qWait(320)
    assert v.navigation.isHidden()
    wheel((0, 0), 120, Qt.ScrollPhase.NoScrollPhase)
    assert v.navigation.mode == "zoom"
    mouse(v, QEvent.Type.MouseButtonPress, (220, 210), middle, middle)
    QTest.qWait(320)
    assert v.navigation.mode == "pan"
    mouse(v, QEvent.Type.MouseButtonRelease, (220, 210), middle, none)
    assert v.navigation.mode == "pivot" and not v.navigating
    QTest.qWait(480)
    assert v.navigation.isHidden()
