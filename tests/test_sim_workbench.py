"""Run the in-place Simulation workbench on a fresh, editable sample Part."""

import os
from pathlib import Path
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from test_documents_gui import window
from test_samples_gui import open_sample
from watcad.samples import PARTS
from watcad.sim.controls import Progress


def _capture(window, name):
    if folder := os.getenv("WATCAD_GUI_ARTIFACTS"):
        Path(folder).mkdir(exist_ok=True, parents=True)
        QTest.qWait(180)
        image = window.grab().scaledToWidth(1440, Qt.TransformationMode.SmoothTransformation)
        assert image.save(str(Path(folder) / f"workbench-{name}.png"))


def _start(window):
    window.resize(1260, 790)
    open_sample(window, next(s for s in PARTS if s.title == "Cantilever Beam"))
    view = window.viewport
    view.set_view("iso")
    view.zoom(-.11)
    view.pan(-12., -8.)
    pivot = view.rotation_center.copy()
    scale = view.camera.parallel_scale
    direction = view.camera.direction
    key = window.active_key
    window.benches.switch("Simulation")
    QApplication.processEvents()
    tab = window.active_simulation
    assert tab and window.viewport is view and key == window.active_key
    assert not tab.doc.cases and tab.scene.mode == "setup"
    np.testing.assert_allclose(view.rotation_center, pivot)
    np.testing.assert_allclose(view.camera.direction, direction)
    assert view.camera.parallel_scale == pytest.approx(scale)
    assert not window.part_toolbar.isVisible() and window.simulation_tools.toolbar.isVisible()
    window.simulation_tools.actions["case"].trigger()
    assert len(tab.doc.cases) == 1
    return tab


def _beam(window):
    tab = _start(window)
    faces = tab.doc.part.faces
    tab.pick([f.index for f in faces if f.center_mm[0] == 0])
    tab.command("clamp")
    assert tab.editor.ok.isEnabled()
    tab.editor.ok.click()
    QApplication.processEvents()
    tab.command("force")
    tab.pick([f.index for f in faces if f.center_mm[0] == 200])
    tab.editor.numbers[2].setValue(-100.)
    tab.editor.ok.click()
    QApplication.processEvents()
    assert tab.doc.status(tab.doc.active) == "Ready"
    assert len(tab.scene.overlay.guides) == 2
    assert not window.history.dirty
    return tab


def _wait(tab):
    end = time.monotonic() + 60
    while tab.queue is not None:
        assert time.monotonic() < end, tab.w.statusBar().currentMessage()
        QTest.qWait(20)
    QApplication.processEvents()
    assert not tab.doc.errors


def test_switch_workbench_undo_and_cancel_condition(window):
    w = window
    tab = _beam(w)
    QTest.qWait(80)
    load = tab.doc.active["loads"][0]
    rect = next(box for box, uid in reversed(tab.scene.overlay.hits) if uid == load["id"])
    QTest.mouseDClick(w.viewport.interactor, Qt.MouseButton.LeftButton, pos=rect.center().toPoint())
    assert tab.editor.item is load
    tab.editor.numbers[2].setValue(-120.)
    tab.editor.ok.click()
    assert tab.doc.active["loads"][0]["vector_N"][2] == -120.
    w.undo_action.trigger()
    assert tab.doc.active["loads"][0]["vector_N"][2] == -100.
    w.undo_action.trigger()
    assert not tab.doc.active["loads"]
    w.redo_action.trigger()
    assert len(tab.doc.active["loads"]) == 1
    tab.command("gravity")
    tab.editor.numbers[2].setValue(-2.)
    w.benches.switch("Part Design")
    assert w.active_simulation is tab
    tab.editor.reject()
    QApplication.processEvents()
    assert len(tab.doc.active["loads"]) == 1
    tab.command("case")
    assert len(tab.doc.cases) == 2 and not tab.doc.active["loads"]
    view = w.viewport
    view.rotate(5., 30.)
    view.pan(6., 22.)
    direction, pivot = view.camera.direction, view.rotation_center.copy()
    w.benches.switch("Part Design")
    assert not w.active_simulation and w.viewport is view and w.part_toolbar.isVisible()
    assert view.sim_scene is None and view.data is not None
    np.testing.assert_allclose(view.camera.direction, direction)
    np.testing.assert_allclose(view.rotation_center, pivot)
    w.benches.switch("Simulation")
    assert w.active_simulation.doc is tab.doc and len(tab.doc.cases) == 2
    assert w.viewport is view and len(w.documents) == 1
    view.set_view("top")
    point = QPoint(*map(round, view.qt_position((100., 10., 10.))))
    QTest.mouseClick(view.interactor, Qt.MouseButton.LeftButton, pos=point)
    assert tab.selected == [next(f.index for f in tab.doc.part.faces if f.center_mm[2] == 10.)]


def test_desktop_mesh_solve_and_stop(window):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    w = window
    tab = _beam(w)
    doc = tab.doc
    uid = doc.active_id
    _capture(w, "setup")
    tab.compute([uid], True)
    assert tab.queue and not w.can_switch()
    _wait(tab)
    assert doc.meshes and not doc.results
    assert tab.scene.mode == "mesh"
    tab.compute([uid], False)
    _wait(tab)
    assert doc.status(doc.active) == "Up to date"
    result = doc.results[uid]
    assert result.max_displacement_mm == pytest.approx(.78049, rel=.02)
    assert tab.scene.mode == "results"
    tab.scene.controls.reference.setChecked(True)
    _capture(w, "results")
    tab.compute([uid], False)
    progress = next(p for p in w.viewport.findChildren(Progress) if p.isVisible())
    progress.stop.click()
    _wait(tab)
    assert doc.results[uid] is result
    assert w.can_switch()
    assert not w.history.dirty and doc.dirty
    tab.add_case(uid)
    second = doc.active_id
    load = doc.active["loads"][0]
    tab.command("force", load)
    tab.editor.numbers[2].setValue(-50.)
    tab.editor.ok.click()
    tab.compute([second], False)
    _wait(tab)
    assert len(doc.meshes) == 1 and len(doc.results) == 2
    tab.compare_pair(uid, second)
    controls = tab.scene.controls
    assert "B − A" in controls.summary.text() and "SS400" in controls.summary.text()
    assert "-100" in controls.summary.text() and "-50" in controls.summary.text()
    assert len(tab.scene.results) == 2
    assert doc.results[second].max_displacement_mm == pytest.approx(result.max_displacement_mm / 2)
    controls.ab[1].click()
    assert controls.note.text() == doc.active["name"]
    _capture(w, "compare")
