"""Interact with Results through the in-place Simulation viewport."""
import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from test_documents_gui import window
from test_samples_gui import open_sample
from watcad.samples import BEAM_SIMULATION, SIMULATIONS


def test_result_picks_and_history(window):
    window.resize(1340, 850)
    open_sample(window, BEAM_SIMULATION)
    tab = window.active_simulation
    scene, doc = tab.scene, tab.doc
    saved = doc.active["evaluations"].copy()
    tab.show_results()
    controls = scene.controls
    window.viewport.set_view("top")
    controls.set_scale(0.)
    QTest.qWait(60)
    try:
        controls.inspection["probe"].click()
        editor = tab.editor
        assert editor and not editor.ok.isEnabled()
        scene.click(*window.viewport.qt_position((100., 10., 10.)))
        assert editor.ok.isEnabled(), editor.value.text()
        np.testing.assert_allclose(editor.record["point"], [100, 10, 10], atol=.01)
        editor.ok.click()
        QApplication.processEvents()
        assert scene.mode == "results" and not tab.editor
        probe, = doc.active["evaluations"][len(saved):]
        assert doc.status(doc.active) == "Up to date"
        # Display magnification changes only the marker. It never changes
        # the evaluation coordinate or returns the corresponding mirrored face.
        values = scene.evaluations.rows[probe["id"]][1]
        reference = values["xyz_mm"][0].copy()
        controls.set_scale(5.)
        actual = reference + 5. * values["displacement"][0]
        from watcad.sim.evaluation_display import pick_point
        hit = pick_point(scene, *window.viewport.qt_position(actual))
        np.testing.assert_allclose(hit, reference, atol=.002)
        controls.set_scale(0.)
        key = "probe", probe["id"], doc.active_id
        tab.edit(key)
        tab.editor.name.setText("Tip")
        tab.editor.coords["point"].setText("200, 10, 5")
        tab.editor.accept()
        probe, = doc.active["evaluations"][len(saved):]
        assert probe["name"] == "Tip"
        scene.set_plane((np.array([100., 10., 5.]), np.array([0., 0., 1.])))
        controls.inspection["path"].click()
        editor = tab.editor
        for x in (25., 175.):
            scene.click(*window.viewport.qt_position((x, 10., 5.)))
        assert editor.ok.isEnabled(), editor.value.text()
        assert editor.table["valid"].all()
        np.testing.assert_allclose(editor.table["xyz_mm"][[0, -1]], [[25, 10, 5], [175, 10, 5]], atol=.01)
        editor.cursor.setValue(30)
        assert scene.evaluations.index == 30
        editor.ok.click()
        QApplication.processEvents()
        tab.delete(key)
        line, = doc.active["evaluations"][len(saved):]
        assert line["type"] == "path"
        tab.history_step(False)
        assert doc.active["evaluations"] == [*saved, probe, line]
        tab.history_step(True)
        assert doc.active["evaluations"] == [*saved, line]
    finally:
        if tab.editor:
            tab.editor.reject()


def _capture(widget, name):
    from pathlib import Path
    import os

    if folder := os.getenv("WATCAD_GUI_ARTIFACTS"):
        Path(folder).mkdir(exist_ok=True, parents=True)
        QTest.qWait(140)
        assert widget.grab().save(str(Path(folder) / (name + ".png")))


def test_result_saved_path_and_rim(window):
    from PySide6.QtCore import QPoint, Qt

    window.resize(1300, 830)
    open_sample(window, next(s for s in SIMULATIONS if s.title == "Kirsch Plate"))
    tab, view = window.active_simulation, window.viewport
    scene, doc = tab.scene, tab.doc
    view.set_view("top")
    scene.controls.set_scale(0.)
    view.camera.parallel_scale = 20.
    view.redraw()
    QTest.qWait(100)
    hole = doc.active["evaluations"][1]
    key = "path", hole["id"], doc.active_id
    try:
        tab.edit(key)
        panel = tab.editor
        assert panel.ok.isEnabled(), panel.value.text()
        panel.cursor.setValue(90)
        assert panel.table["hoop_stress"][90] > 25
        assert scene.evaluations.index == 90
        _capture(panel, "results-path")
        panel.reject()
        tab.toggle(hole["id"])
        tab.tree.setCurrentItem(tab.tree.rows[key])
        scene.controls.inspection["path"].click()
        panel = tab.editor
        panel.shape.setCurrentText("Circle")
        pixel = QPoint(*map(round, view.qt_position((5.06, 0., .5))))
        QTest.mouseClick(view.interactor, Qt.MouseButton.LeftButton, pos=pixel)
        assert panel.record and panel.record["surface"], panel.value.text()
        assert panel.record["radius"] == pytest.approx(5.)
        assert panel.record["center"][2] == pytest.approx(.5)
        panel.reject()
        scene.controls.inspection["probe"].click()
        panel = tab.editor
        panel.coords["point"].setText("0, 0, 0")
        panel.preview()
        assert "Out of Domain" in panel.value.text() and not panel.ok.isEnabled()
        panel.coords["point"].setText("0, 10, 0")
        panel.field.setCurrentIndex(panel.field.findData("stress_xx"))
        panel.preview()
        assert panel.ok.isEnabled()
        _capture(panel, "results-probe")
        panel.accept()
        assert not tab.editor
        tab.tree.rows["restraints", None, doc.active_id].setExpanded(False)
        tab.tree.rows["loads", None, doc.active_id].setExpanded(False)
        view.camera.parallel_scale = 26.
        view.redraw()
        _capture(window, "results-inspection")
        # The same global coordinates outside the recalculated shape must be
        # flagged in the Results tree, not moved to the nearest node.
        new = doc.active["evaluations"][-1]
        new["point"] = [0, 0, 0]
        doc.commit()
        tab.show_results()
        row = tab.tree.rows["probe", new["id"], doc.active_id]
        assert "Out of Domain" in row.text(0)
    finally:
        if tab.editor:
            tab.editor.reject()


def test_cad_rim_respects_trimmed_arcs_without_viewer(monkeypatch):
    from types import SimpleNamespace
    from watcad.sim import evaluation_display

    # Two rims on the same tilted circle share both ends. The short one
    # crosses angle zero. Reversing the sweep must not change its support.
    center = np.array([4., 3., 2.])
    def point(angle):
        t = np.deg2rad(angle)
        return center + [np.cos(t), 0., np.sin(t)]

    def arc(angles):
        return dict(kind="arc", center=center.tolist(), normal=[0, -1, 0], radius=1.,
                    points=[point(a).tolist() for a in angles])

    short, long = arc([45, 0, -45]), arc([-45, -180, -315])
    edges = [short, long]
    part = SimpleNamespace(snapshot={"bodies": [{"measure_items": {"edge": edges}}]})
    view = SimpleNamespace(camera=SimpleNamespace(parallel_scale=1.), height=lambda: 1200)
    scene = SimpleNamespace(plot=SimpleNamespace(cad=True), view=view, doc=SimpleNamespace(part=part))
    monkeypatch.setattr(evaluation_display, "pick_point", lambda *_: point(angle))
    angle = 90
    assert evaluation_display.rim(scene, 0, 0) is long
    edges.reverse()
    angle = 5
    assert evaluation_display.rim(scene, 0, 0) is short
    edges.remove(long)
    angle = 90
    with pytest.raises(ValueError, match="circular CAD rim"):
        evaluation_display.rim(scene, 0, 0)
    angle = 45.1  # Just beyond the trimmed arc, within tolerance of its endpoint.
    assert evaluation_display.rim(scene, 0, 0) is short
