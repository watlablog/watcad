"""PyVista surface transfer and desktop interactions for the simulation tools."""

from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad.samples import PARTS
from watcad.sim import load_part
from watcad.sim.viewer import FacePicker, ResultViewer, _surface


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["watcad-sim-viewer-test"])


@pytest.fixture
def result():
    corners = np.array([[0., 0., 0.], [10., 0., 0.], [0., 10., 0.], [0., 0., 10.]])
    mid = corners[[[0, 1], [1, 2], [2, 0], [0, 3], [1, 3], [2, 3]]].mean(axis=1)
    displacement = np.zeros((10, 3))
    displacement[5, 2] = .5
    return SimpleNamespace(arrays={
        "nodes": np.vstack((corners, mid)), "tetra10": np.arange(10).reshape(1, 10),
        "displacement_mm": displacement, "reaction_N": np.zeros((10, 3)),
        "stress_MPa": np.array([[-3., 1., 2., 0., 0., 0.]]), "von_mises_MPa": np.array([np.sqrt(21.)]),
    })


def test_quadratic_surface_retains_original_indices(result):
    surface, edges = _surface(result.arrays)
    assert surface.n_cells == 16 and surface.n_points == 10
    assert edges.n_lines == 12  # Six real edges with midpoint nodes.
    np.testing.assert_allclose(surface.points, result.arrays["nodes"][surface["node"]])
    assert (surface["element"] == 0).all()
    result.arrays["tetra10"][0, 0] = -1
    with pytest.raises(ValueError, match="tetrahedra"):
        _surface(result.arrays)


def _show(window):
    window.show()
    QTest.qWait(150)
    window.view.redraw()
    assert window.view.isValid()


def test_viewer_fields_scale_and_navigation(app, result):
    viewer = ResultViewer(result)
    try:
        _show(viewer)
        direction = viewer.view.camera.direction
        viewer.view.rotate(40, 10)
        assert not np.allclose(direction, viewer.view.camera.direction)
        viewer.scale.setValue(2)
        mid = viewer.surface["node"] == 5
        np.testing.assert_allclose(viewer.surface.points[mid], [[5., 5., 1.]])
        assert result.arrays["nodes"][5, 2] == 0
        viewer.reference.setChecked(True)
        assert viewer.original.visibility
        viewer.field.setCurrentText("σxx [MPa]")
        assert np.all(viewer.surface.active_scalars == -3)
        assert len(viewer.view.scalar_bars) == 1
        viewer.field.setCurrentText("Mesh")
        assert viewer.edges.visibility
        assert len(viewer.view.scalar_bars) == 0
        viewer.field.setCurrentText("Uz [mm]")
        assert viewer.surface.active_scalars[mid].item() == .5
        assert not viewer.edges.visibility
        for name in viewer.fields:
            viewer.field.setCurrentText(name)
            legend, = viewer.view.scalar_bars.keys()
            assert legend.endswith(name[-3:])
        assert viewer.view.pick_surface(*viewer.view.qt_position((3., 3., 3.))) is not None
    finally:
        viewer.reject()


def test_picker_toggles_multiple_faces_and_switches_groups(app):
    part = load_part(next(s.path for s in PARTS if s.title == "Cantilever Beam"))
    part.history.hidden_bodies.add(0)
    picker = FacePicker(part)
    try:
        _show(picker)
        assert not picker.save.isEnabled()
        picker.view.set_view("top")
        top = next(f.index for f in part.faces if f.center_mm[2] == 10.)
        x, y = picker.view.qt_position((100., 10., 10.))
        QTest.mouseClick(picker.view.interactor, Qt.MouseButton.LeftButton, pos=QPoint(round(x), round(y)))
        assert picker.groups["FixedEnd"] == [top]
        assert picker.save.isEnabled()
        other = next(i for i in picker.by_id if i != top)
        picker._toggle(other)
        assert set(picker.groups["FixedEnd"]) == {top, other}
        picker._toggle(other)
        picker.group.setCurrentText("LoadedEnd")
        assert not picker.faces.selectedItems()
        picker._toggle(other)
        picker.group.setCurrentText("FixedEnd")
        assert picker.groups == {"FixedEnd": [top], "LoadedEnd": [other]}
        assert picker.faces.selectedItems() == [picker.by_id[top]]
        QTest.keyClick(picker.view.interactor, Qt.Key.Key_Escape)
        assert picker.groups == {"FixedEnd": [], "LoadedEnd": [other]}
        assert not picker.view.selected_cells.any()
    finally:
        picker.reject()
