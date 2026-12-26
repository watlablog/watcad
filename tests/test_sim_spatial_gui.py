"""Vertex restraints and read-only traction distributions in a real Simulation tab."""
import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QPlainTextEdit

from test_documents_gui import window
from test_samples_gui import open_sample
from test_sim_workbench import _start
from watcad.samples import SIMULATIONS


def test_prescribe_xyz_at_a_vertex(window):
    tab = _start(window)
    view = window.viewport
    view.set_view("top")
    window.simulation_tools.actions["vertex_displacement"].trigger()
    QTest.qWait(60)
    editor = tab.editor
    try:
        assert editor and not editor.ok.isEnabled()
        tab.scene.click(*view.qt_position((0., 0., 10.)))
        assert editor.ok.isEnabled()
        editor.axes[0].setChecked(False)
        editor.axes[1].setChecked(False)
        editor.numbers[2].setValue(0.05)
        editor.ok.click()
        QApplication.processEvents()
        vertex, = tab.doc.active["restraints"]
        assert vertex["vector_mm"] == [None, None, .05]
        assert len(tab.scene.overlay.guides) == 1
        np.testing.assert_allclose(tab.scene.overlay.guides[0][1][0][0], [0., 0., 10.])
        key = ("vertex_displacement", vertex["id"], tab.doc.active_id)
        tab.edit(key)
        assert tab.editor.ok.isEnabled()
        tab.editor.axes[2].setChecked(False)
        assert not tab.editor.ok.isEnabled()
        tab.editor.reject()
        tab.delete(key)
        assert not tab.doc.active["restraints"]
        tab.history_step(False)
        assert tab.doc.active["restraints"] == [vertex]
    finally:
        if tab.editor:
            tab.editor.reject()


def test_kirsch_traction_and_vertex_overlays_and_readout(window, monkeypatch):
    open_sample(window, next(s for s in SIMULATIONS if s.title == "Kirsch Plate Quarter"))
    tab = window.active_simulation
    doc, scene = tab.doc, tab.scene
    tab.activate(doc.cases[-1]["id"])
    tab.show_results()
    if not scene.controls.show_setup.isChecked():
        scene.controls.show_setup.click()
    data = {c["type"]: g for c, g in scene.overlay.guides}
    assert data["traction"] and len(data["vertex_displacement"]) == 1
    tab.show_mesh(doc.generated_mesh(doc.active["mesh_id"]))
    assert any(c["type"] == "traction" and g for c, g in scene.overlay.guides)
    scene.switch("setup")
    panel = []
    monkeypatch.setattr(QDialog, "exec", lambda self: panel.append(self.findChild(QPlainTextEdit).toPlainText()))
    load = doc.active["loads"][0]
    tab.edit(("traction", load["id"], doc.active_id))
    assert "Force [N]" in panel[0] and "CAD surface samples" in panel[0]
    assert doc.status(doc.active) == "Up to date"
