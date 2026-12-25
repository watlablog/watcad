"""Render the bundled FE results with both CAD and offline geometry."""

import numpy as np
import pytest

pv = pytest.importorskip("pyvista")
pytest.importorskip("pyvistaqt")
from vtkmodules.vtkRenderingCore import vtkCellPicker

from watcad.partfile import load_history
from watcad.samples import SIMULATIONS
from watcad.sim.scene_plot import CADShape, WorkbenchPlot
from watcad.sim.storage import read_sim
from watcad.sim.viewer import result_fields


class _View(pv.Plotter):
    surface_picker = None

    def redraw(self):
        pass


def test_saved_results_cut_and_overlay():
    doc, part = read_sim(SIMULATIONS[0].path)
    doc.bind(load_history(part)[0])
    result = doc.results[doc.active_id]
    # Neither editing the load nor changing the target mesh size replaces the CAD.
    doc.active["mesh"]["size_mm"] += 1
    doc.active["loads"][0]["vector_N"][2] = -1.
    assert doc.status(doc.active) == "Out of date" and doc.matches_shape(result)
    cad = CADShape(doc.part)
    doc.bind(None)
    assert not doc.matches_shape(result)
    view = _View(off_screen=True)
    view.surface_picker = vtkCellPicker()
    view.surface_picker.PickFromListOn()
    plane = (np.array([100., 0., 0.]), np.array([1., 0., 0.]))
    try:
        for shape in (cad, None):
            plot = WorkbenchPlot(view, result, result_fields(result), shape)
            for field in ("Displacement [mm]", "Von Mises [MPa]", "σxx [MPa]"):
                plot.plot(field)
                whole = plot.surface.n_cells
                for mesh in (True, False):
                    plot.redraw(12, True, mesh, plane=plane)
                    cap = plot.cap.mapper.dataset
                    np.testing.assert_allclose(cap.points[:, 0], 100, atol=1.e-5)
                    assert plot.cap.mapper.scalar_range == plot.contour.mapper.scalar_range
                    assert plot.contour.mapper.dataset.bounds.x_max == pytest.approx(100)
                    assert plot.cap_edges.visibility == plot.edges.visibility == plot.original.visibility == mesh
                    assert all(a.mapper.dataset.bounds.x_max <= 100.0001 for a in plot.reference_actors)
                    assert len(view.scalar_bars) == 1
                    if field != "Displacement [mm]":
                        np.testing.assert_allclose(cap["field"], plot.fields[field][0][cap["element"]])
                plot.redraw(20, True, False, transparency=60)
                assert plot.reference_actors[0].prop.opacity == pytest.approx(.4)
                assert plot.contour.mapper.dataset.n_cells == whole and plot.cap is None
                if shape is not None:
                    assert plot.reference_actors[0].mapper.dataset.n_cells == len(shape.data.triangles)
                plot.redraw(1, False, True, plane=(np.array([-1., 0., 0.]), plane[1]))
                assert not plot.contour.mapper.dataset.n_cells and not plot.cap
                assert not any(a.visibility for a in plot.reference_actors)
            plot.clear()
            assert not view.scalar_bars
    finally:
        view.close()
