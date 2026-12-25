"""Interaction tests for transient Simulation sections in real Part viewports."""

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from test_documents_gui import window
from test_sim_scene import app, viewport
from test_sim_workbench import _start
from watcad.sim.scene import SimulationScene


def test_section_is_display_only_and_selects_uncut_face(viewport):
    view, doc = viewport
    selections = []
    scene = SimulationScene(view, doc, selections.append, lambda *_: None)
    scene.setup()
    section = scene.section
    before = doc.to_dict()
    section.toggle()
    QTest.qWait(80)
    assert section.active and section.panel.isVisible()
    assert not section.panel.geometry().intersects(scene.controls.geometry())
    np.testing.assert_allclose(scene.plane, [[100, 10, 5], [1, 0, 0]])
    section.panel.slider.setValue(750)
    assert scene.plane[0][0] == pytest.approx(150.)
    section.panel.reverse.click()
    np.testing.assert_allclose(scene.plane, [[150, 10, 5], [-1, 0, 0]])
    section.panel.presets["XY"].click()
    np.testing.assert_allclose(scene.plane, [[100, 10, 5], [0, 0, 1]])
    section.panel.offset.setValue(-6.)
    assert scene.actor is None
    section.panel.face.click()
    assert scene.plane is None and scene.actor is not None
    point = QPoint(*map(round, view.qt_position((100., 10., 10.))))
    QTest.mouseClick(view.interactor, Qt.MouseButton.LeftButton, pos=point)
    np.testing.assert_allclose(scene.plane, [[100, 10, 10], [0, 0, 1]])
    assert not selections
    QTest.keyClick(view.interactor, Qt.Key.Key_Escape)
    assert not section.active and not section.panel.isVisible()
    assert scene.plane is None
    assert doc.to_dict() == before
    scene.clear()


def test_section_handles_mouse_drag(viewport):
    view, doc = viewport
    view.set_view("iso")
    scene = SimulationScene(view, doc, pytest.fail, pytest.fail)
    scene.setup()
    section = scene.section
    section.toggle()
    QTest.qWait(80)
    camera = view.camera_position
    for name in ("move", "u", "v"):
        track = next(points for which, points, _ in section._handles() if which == name)
        start = QPoint(*map(round, track[-1]))
        end = QPoint(*map(round, track[-16]))
        old = np.array(scene.plane)
        QTest.mousePress(view.interactor, Qt.MouseButton.LeftButton, pos=start)
        assert section.drag and section.drag[0] == name
        QTest.mouseMove(view.interactor, end, 15)
        QTest.mouseRelease(view.interactor, Qt.MouseButton.LeftButton, pos=end)
        assert section.drag is None
        assert np.isclose(np.linalg.norm(scene.plane[1]), 1.)
        if name == "move":
            assert not np.allclose(old[0], scene.plane[0])
        else:
            np.testing.assert_allclose(scene.plane[0], old[0])
            assert not np.allclose(old[1], scene.plane[1])
    np.testing.assert_allclose(np.asarray(list(view.camera_position)), np.asarray(list(camera)))
    scene.clear()


def test_section_toolbar_tracks_workbench_and_close(window):
    tab = _start(window)
    action = window.simulation_tools.actions["section"]
    assert window.view_toolbar.widgetForAction(action).isVisible()
    action.trigger()
    assert action.isChecked() and tab.scene.section.active
    tab.scene.section.close()
    assert not action.isChecked() and tab.scene.plane is None
    action.trigger()
    window.benches.switch("Part Design")
    assert not action.isVisible()
    window.benches.switch("Simulation")
    assert not action.isChecked() and not window.active_simulation.scene.section.active


def test_section_face_picking_preserves_ab_and_mesh(window):
    from test_samples_gui import open_sample
    from watcad.samples import SIMULATIONS

    window.resize(1250, 780)
    open_sample(window, SIMULATIONS[0])
    view = window.viewport
    tab = window.active_simulation
    scene = tab.scene
    scene.compare(*(tab.doc.results[c["id"]] for c in tab.doc.cases))
    scene.choose(1)
    section = scene.section
    section.toggle()
    QTest.qWait(120)
    assert section.panel.y() > scene.controls.geometry().bottom()
    assert len(scene.results) == 2 and scene.plot.cap is not None
    view.set_view("top")
    for expected in ("results", "mesh"):
        section.panel.face.click()
        assert scene.mode == "setup" and scene.plane is None
        assert tab.doc.view["mode"] == expected
        point = QPoint(*map(round, view.qt_position((100., 10., 10.))))
        QTest.mouseClick(view.interactor, Qt.MouseButton.LeftButton, pos=point)
        assert scene.mode == expected
        np.testing.assert_allclose(scene.plane, [[100, 10, 10], [0, 0, 1]])
        if expected == "results":
            assert len(scene.results) == 2 and scene.result_index == 1
            scene.switch("mesh")
        section.panel.offset.setValue(-3)
        assert scene.actor is not None
    window.simulation_tools.actions["section"].trigger()
    assert not section.active


def test_section_drag_coalesces_and_flushes_on_release(viewport, monkeypatch):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent

    view, doc = viewport
    scene = SimulationScene(view, doc, pytest.fail, pytest.fail)
    scene.setup()
    section = scene.section
    section.toggle()
    updates = []
    monkeypatch.setattr(scene, "set_plane", updates.append)
    slider = section.panel.slider
    slider.setSliderDown(True)
    for t in range(510, 751):
        slider.setValue(t)
    assert not updates
    QTest.qWait(90)
    assert len(updates) == 1 and updates[0][0][0] == pytest.approx(150.)
    slider.setValue(600)
    slider.setSliderDown(False)
    assert len(updates) == 2 and updates[-1][0][0] == pytest.approx(120.)
    assert not section._frame.isActive()
    section.panel.offset.setValue(0)
    assert updates[-1][0][0] == pytest.approx(100.)
    updates.clear()
    left = Qt.MouseButton.LeftButton
    track = next(section._handles())[1]
    # Send a synchronous burst without QTest's inter-event delay.
    event = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(*track[-1]), QPointF(*track[-1]),
                        left, left, Qt.KeyboardModifier.NoModifier)
    assert section.eventFilter(view.interactor, event)
    for point in track[-2:0:-1]:
        event = QMouseEvent(QEvent.Type.MouseMove, QPointF(*point), QPointF(*point),
                            Qt.MouseButton.NoButton, left, Qt.KeyboardModifier.NoModifier)
        assert section.eventFilter(view.interactor, event)
    assert not updates and section._frame.isActive()
    event = QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(*track[0]), QPointF(*track[0]),
                        left, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    assert section.eventFilter(view.interactor, event)
    assert len(updates) == 1
    np.testing.assert_allclose(updates[0][0], section.origin)
    QTest.qWait(80)
    assert len(updates) == 1
    scene.clear()


def test_pending_section_discarded_on_close_and_dispose(viewport, monkeypatch):
    view, doc = viewport
    scene = SimulationScene(view, doc, pytest.fail, pytest.fail)
    scene.setup()
    section = scene.section
    section.toggle()
    updates = []
    monkeypatch.setattr(scene, "set_plane", updates.append)
    section.panel.slider.setSliderDown(True)
    section.panel.slider.setValue(620)
    section.close()
    section.panel.slider.setSliderDown(False)
    QTest.qWait(80)
    assert updates == [None]
    section.toggle()
    updates.clear()
    section.panel.slider.setSliderDown(True)
    section.panel.slider.setValue(420)
    assert section._frame.isActive()
    scene.clear()
    assert not section._frame.isActive()
    QTest.qWait(80)
    assert not updates


def test_progress_avoids_view_and_section_controls(viewport):
    from types import SimpleNamespace
    from watcad.sim.compute import ComputeQueue
    from watcad.sim.controls import Progress

    view, doc = viewport
    scene = SimulationScene(view, doc, pytest.fail, pytest.fail)
    scene.setup()
    scene.section.toggle()
    scene.set_busy(True)
    tab = SimpleNamespace(ws=SimpleNamespace(viewport=view), queue=ComputeQueue(view))
    progress = Progress(tab, ["A study name " * 10])
    tab.queue.progress.emit(1, 1, "Solving")
    for width, height in [(1120, 720), (560, 360), (440, 360), (850, 590)]:
        view.resize(width, height)
        QTest.qWait(50)
        progress.place()
        QTest.qWait(30)
        assert not progress.geometry().intersects(scene.controls.geometry())
        assert not progress.geometry().intersects(scene.section.panel.geometry())
        left, bottom, _, _ = view.renderer.axes_widget.GetViewport()
        assert progress.geometry().right() < left * width or progress.y() >= (1 - bottom) * height
        assert progress.bar.isVisible() and progress.stop.isVisible()
        assert progress.rect().contains(progress.stop.geometry())
    progress.hide()
    scene.clear()
