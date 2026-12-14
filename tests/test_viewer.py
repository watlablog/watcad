"""Real Qt/VTK integration tests; run on a macOS desktop, not a mock renderer."""

import os
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("PySide6", reason="Install the gui extra for desktop tests")
pytest.importorskip("pyvistaqt", reason="Install the gui extra for desktop tests")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QNativeGestureEvent, QPointingDevice, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad.ui import ViewerWindow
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
    window = ViewerWindow(cases)
    window.show()
    QTest.qWait(150)
    app.processEvents()
    window.viewport.redraw()
    yield window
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
    assert window.tree.currentItem().data(0, Qt.ItemDataRole.UserRole) == selected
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
    hit = viewport.pick(*viewport.qt_position(point))
    assert hit and hit.kind == "face"
    normals = viewport.data.normals[viewport.data.face_ids == hit.index]
    assert np.allclose(normals[:, 2], 0, atol=1e-6)
    viewport.set_view("top")
    window.mode_combo.setCurrentIndex(1)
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


def test_switch_tree_selection_and_stale_reference(window):
    viewport = window.viewport
    viewport.select(Selection(viewport.generation, "face", 0))
    stale = viewport.selection
    camera = tuple(viewport.camera_position)
    window.case_combo.setCurrentIndex(1)
    assert window.holes == 1
    assert viewport.selection is None
    assert window.tree.currentItem() is None
    assert not viewport.select(stale)
    assert tuple(viewport.camera_position) == camera
    assert window.properties["volume"].text() == f"{window.cases[1]['snapshot']['metrics']['volume']:,.6f}"
    item = window.items[("edge", 0)]
    window.tree.setCurrentItem(item)
    assert viewport.selection == Selection(viewport.generation, "edge", 0)
    assert viewport.mode == "edge"
    window.case_combo.setCurrentIndex(0)
    assert window.holes == 0
    assert viewport.selection is None
    assert len(set(viewport.data.face_ids)) == 6
    assert len(viewport.renderer.lights) > 0
    window.tree.setCurrentItem(window.items[("face", 0)])
    QTest.keyClick(window.tree, Qt.Key.Key_Escape)
    assert viewport.selection is None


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


def test_trackpad_mouse_wheel_escape_and_f3(window):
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
    QTest.keyClick(viewport.interactor, Qt.Key.Key_F3)
    assert not window.tree_dock.isVisible()
