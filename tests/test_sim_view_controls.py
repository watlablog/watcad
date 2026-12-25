"""Exercise display settings and section views on the packaged, solved beam."""

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog

from test_documents_gui import window
from test_file_gui import ready
from test_samples_gui import open_sample
from test_sim_workbench import _capture
from watcad.samples import SIMULATIONS
from watcad.sim.storage import read_sim
from watcad.sim.conditions_display import CONDITION_COLORS


def _pinned(scene):
    QTest.qWait(70)
    view, controls = scene.view, scene.controls
    assert controls.y() == 12
    assert controls.x() + controls.width() == view.width() - 12
    x, y, right, top = view.renderer.axes_widget.GetViewport()
    assert 0 <= x < right <= 1 and 0 <= y < top <= 1
    assert controls.x() - right * view.width() == pytest.approx(8, abs=1)
    assert (1 - top) * view.height() == pytest.approx(12, abs=1)


def test_pinned_header_and_axes_restore(window):
    w = window
    open_sample(w, SIMULATIONS[0])
    tab, view = w.active_simulation, w.viewport
    scene = tab.scene
    axes = scene.axes_viewport
    controls = scene.controls
    for mode in ("mesh", "setup", "results"):
        controls.modes[mode].click()
        _pinned(scene)
        assert controls.show_setup.isChecked() == (mode != "results")
        assert controls.labels.isChecked() == (mode == "setup")
    tab.compare_pair(*(c["id"] for c in tab.doc.cases))
    _pinned(scene)
    w.resize(760, 460)
    _pinned(scene)
    before = controls.modes["setup"].pos()
    controls.scroll.verticalScrollBar().setValue(300)
    assert controls.modes["setup"].pos() == before
    controls.fold.click()
    _pinned(scene)
    assert not controls.scroll.isVisible() and controls.modes["setup"].isVisible()
    controls.fold.click()
    w.benches.switch("Part Design")
    np.testing.assert_allclose(view.renderer.axes_widget.GetViewport(), axes)


def test_section_across_views_and_cases(window):
    w = window
    w.resize(1260, 810)
    open_sample(w, SIMULATIONS[0])
    tab, view = w.active_simulation, w.viewport
    scene = tab.scene
    controls = scene.controls
    controls.modes["setup"].click()
    view.set_view("top")
    plane = np.array([100., 10., 5.]), np.array([0., 0., 1.])
    scene.set_plane(plane)
    # The cap is opaque for picking, but has no support or load face ID.
    point = view.qt_position((110., 10., 5.))
    assert scene._pick(*point) is None
    np.testing.assert_allclose(view.pivot_at(*point), (110., 10., 5.), atol=.001)
    scene.set_plane(None)
    assert scene._pick(*point) is not None
    view.camera_position = ((315., 150., 135.), (100., 10., 5.), (0., 0., 1.))
    view.camera.parallel_scale = 68.
    view.pan(-100, 0)
    w.simulation_tools.actions["section"].trigger()
    np.testing.assert_allclose(scene.plane, ([100., 10., 5.], [1., 0., 0.]))
    _capture(w, "section-setup")
    controls.modes["mesh"].click()
    assert scene.mode == "mesh"
    assert (scene.mesh_section.centers[:, 0] <= 100).sum() == 998
    assert (scene.actor.mapper.dataset["boundary"] == -1).sum() == 28
    assert not scene.controls.labels.isChecked()
    _capture(w, "section-mesh")
    controls.modes["results"].click()
    assert scene.plot.cad is not None and not controls.fallback.isVisible()
    scene.section.panel.presets["ZX"].click()
    controls.reference.setChecked(False)
    controls.edges.setChecked(True)
    controls.field.setCurrentText("Von Mises [MPa]")
    _capture(w, "section-results")
    scene.section.reset()
    controls.reference.setChecked(True)
    tab.compare_pair(*(c["id"] for c in tab.doc.cases))
    limits = scene.plot.contour.mapper.scalar_range
    for button in controls.ab:
        button.click()
        controls.set_scale(15.)
        assert scene.plot.original.visibility and scene.plot.edges.visibility
        assert scene.plot.cap.mapper.scalar_range == limits
        np.testing.assert_allclose(scene.plot.cap.mapper.dataset.points[:, 0], 100., atol=1.e-5)
    scene.section.close()
    assert scene.plane is None and scene.plot.cap is None
    assert not tab.doc.dirty


def test_packaged_beam_supports(window):
    w = window
    w.resize(1260, 810)
    open_sample(w, SIMULATIONS[0])
    scene, view = w.active_simulation.scene, w.viewport
    scene.controls.modes["mesh"].click()
    support, = scene.condition_display.actors
    surface = scene.actor.mapper.dataset
    assert len(scene.current_mesh["tets"]) == 2014
    assert len(scene.doc.results[scene.doc.active_id].arrays["nodes"]) == 4168
    assert support.mapper.dataset.n_points == 95
    loaded = np.all(surface.cell_data["colors"] == CONDITION_COLORS["force"], axis=1)
    assert loaded.sum() == 33
    assert np.allclose(surface.points[surface.regular_faces[loaded], 0], 200.)
    # Look at the fixed end to see the P2 nodes, including the edge midpoints.
    view.camera_position = ((-145., -115., 90.), (100., 10., 5.), (0., 0., 1.))
    view.camera.parallel_scale = 61.
    view.pan(-58, 0)
    _capture(w, "mesh-support")
    view.camera_position = ((345., 135., 90.), (100., 10., 5.), (0., 0., 1.))
    view.camera.parallel_scale = 61.
    view.pan(-58, 0)
    _capture(w, "mesh-force")


def test_display_settings_survive_save_but_section_does_not(window, tmp_path, monkeypatch):
    w = window
    open_sample(w, SIMULATIONS[0])
    scene = w.active_simulation.scene
    c = scene.controls
    c.edges.setChecked(True)
    c.transparency.setValue(56)
    c.show_setup.setChecked(True)
    c.labels.setChecked(True)
    scene.section.toggle()
    paths = iter((tmp_path / "Beam.watPart", tmp_path / "Beam.watSim"))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(next(paths)), ""))
    w.save_action.trigger()
    ready(w)
    doc, _ = read_sim(tmp_path / "Beam.watSim")
    assert doc.view["transparency"] == 56 and doc.view["edges"]
    assert doc.view["results_setup"] and doc.view["results_labels"]
    assert not any("section" in key or "plane" in key for key in doc.view)
    w.close_action.trigger()
    ready(w)
    w.files.open_paths([tmp_path / "Beam.watSim"])
    ready(w)
    restored = w.active_simulation.scene
    assert restored.mode == "results" and restored.plane is None
    assert restored.controls.transparency.value() == 56
    assert restored.controls.show_setup.isChecked() and restored.controls.labels.isChecked()
    assert restored.plot.edges.visibility and restored.plot.original.visibility
