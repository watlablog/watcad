"""P1 and curved P2 must share element fields and show actual analysis nodes."""
from types import SimpleNamespace

import numpy as np
import pytest

from watcad.sim.facets import boundary, connectivity
from watcad.sim.report import _render

pytest.importorskip("pyvistaqt")
from watcad.sim.conditions_display import _ResultBoundary
from watcad.sim.section_geometry import MeshSection, cut_result
from watcad.sim.viewer import _surface


def _result(order):
    vertices = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., 0., 1.]])
    triangles = np.array([[1, 2, 3], [0, 3, 2], [0, 1, 3], [0, 2, 1]])
    mesh = dict(points=vertices, tets=np.arange(4)[None], triangles=triangles,
                face_ids=np.arange(4), quality=dict(order=order))
    if order == 2:
        mids = vertices[[[0, 1], [1, 2], [2, 0], [0, 3], [1, 3], [2, 3]]].mean(axis=1)
        mids[0, 2] -= .1
        nodes = np.vstack((vertices, mids))
        mesh.update(nodes=nodes, tetra10=np.arange(10)[None])
        arrays = dict(nodes=nodes, tetra10=mesh["tetra10"])
    else:
        nodes = vertices
        arrays = dict(nodes=nodes, tetra4=mesh["tets"])
    arrays.update(displacement_mm=np.tile([.01, 0., 0.], (len(nodes), 1)), von_mises_MPa=np.array([3.]))
    return SimpleNamespace(mesh=mesh, arrays=arrays, max_displacement_mm=.01, max_von_mises_mpa=3.)


@pytest.mark.parametrize("order", (1, 2))
def test_section_result_and_conditions_share_boundary(order, tmp_path):
    result = _result(order)
    arrays = result.arrays
    section = MeshSection(result.mesh)
    front = section.surface(None)
    surface, wire = _surface(arrays)
    assert surface.n_cells == front.n_cells == 4 * order**2
    assert wire.n_lines == 6 * order
    if order == 2:
        assert section.wire.n_lines == 12
        assert front.bounds.z_min == pytest.approx(-.1)
    np.testing.assert_allclose(surface.points, arrays["nodes"][surface["node"]])
    np.testing.assert_allclose(front.points, arrays["nodes"][front["node"]])
    labels = _ResultBoundary(result).surface(2., None)
    np.testing.assert_allclose(labels.points, arrays["nodes"] + .02 * np.array([1., 0., 0.]))
    np.testing.assert_array_equal(labels.face_ids, front["boundary"])
    plane = (np.array([.2, 0., 0.]), np.array([1., 0., 0.]))
    cut, _ = cut_result(arrays, 2., plane, (arrays["von_mises_MPa"], "element"))
    assert cut.n_cells
    np.testing.assert_allclose(cut.points[:, 0], .2, atol=1.e-7)
    np.testing.assert_allclose(cut["field"], 3.)
    _, outlines, tris = boundary(result.mesh, connectivity(arrays))
    assert outlines.shape == (4, 3 * order)
    assert len(tris) == surface.n_cells
    _render(result, tmp_path)
    assert (tmp_path / "mesh.png").is_file()


def test_unordered_boundary_preserves_parent_stress_indices():
    cells = np.array([[0, 1, 2, 3], [0, 4, 3, 2]])
    triangles = np.array([[0, 3, 4], [0, 1, 2], [4, 2, 3], [1, 2, 3], [0, 2, 4], [0, 1, 3]])
    parents, _, _ = boundary(dict(triangles=triangles), cells)
    np.testing.assert_array_equal(parents, [1, 0, 1, 0, 1, 0])
