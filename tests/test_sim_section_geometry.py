"""Section geometry without a GUI or a fresh solve."""

import numpy as np
import pytest

pv = pytest.importorskip("pyvista")

from watcad.sim.section_geometry import MeshSection, cad_cap, clip, cut_result


def _plane(x, direction=1):
    return np.array([x, 0., 0.]), np.array([direction, 0., 0.])


def test_clip_preserves_source_faces_normals_fields_and_lines():
    surface = pv.Cube().triangulate()
    surface.cell_data["face"] = np.arange(surface.n_cells)
    surface.cell_data["Normals"] = surface.cell_normals.copy()
    surface.GetCellData().SetActiveNormals("Normals")
    surface.point_data["field"] = surface.points[:, 0].copy()
    assert clip(surface, None) is surface
    assert clip(surface, _plane(1)) is surface
    assert not clip(surface, _plane(-1)).n_cells
    clipped = clip(surface, _plane(0))
    assert clipped.area == pytest.approx(3.)
    assert clipped.bounds.x_max == 0.
    np.testing.assert_allclose(clipped["field"], clipped.points[:, 0])
    np.testing.assert_allclose(clipped.cell_data.active_normals, surface.cell_normals[clipped["face"]])
    assert surface.bounds.x_max == .5

    edge = pv.Line((-1., 0., 0.), (1., 0., 0.))
    truncated = clip(edge, _plane(.25, -1))
    assert truncated.n_lines == 1
    assert truncated.bounds.x_min == pytest.approx(.25)
    assert truncated.bounds.x_max == pytest.approx(1.)


def test_setup_cap_leaves_through_holes_open():
    from watcad.samples import PARTS
    from watcad.sim.part import Part

    part = Part(next(s.path for s in PARTS if s.title == "Four-Hole Plate"))
    mesh = part.snapshot["bodies"][0]["mesh"]
    surface = pv.PolyData.from_regular_faces(np.array(mesh["points"]), np.array(mesh["triangles"]))
    assert not cad_cap(surface, None).n_cells
    assert not cad_cap(surface, _plane(110)).n_cells
    for direction in [1., -1.]:
        section = cad_cap(surface, (np.array([0., 0., 5.]), np.array([0., 0., direction])))
        # CAD display circles are polygonal.
        assert section.area == pytest.approx(100 * 60 - 4 * np.pi * 3**2, abs=.3)
        np.testing.assert_allclose(section.points[:, 2], 5.)
        assert np.all(section.cell_normals[:, 2] * direction > .99)


def test_setup_cap_preserves_enclosed_cavity_and_separate_solid():
    outer = pv.Cube(x_length=4, y_length=4, z_length=4).triangulate()
    inner = pv.Cube(x_length=2, y_length=2, z_length=2).triangulate().flip_faces()
    surface = outer + inner + pv.Cube(center=(0, 5, 0)).triangulate()
    for direction in (1., -1.):
        section = cad_cap(surface, _plane(0., direction))
        assert section.area == pytest.approx(4**2 - 2**2 + 1)
        assert np.all(section.cell_normals[:, 0] * direction > .99)


def _mesh():
    # Two tetrahedra with a shared triangular facet on X=0.
    points = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., 0., 1.], [-1., 0., 0.]])
    tets = np.array([[0, 1, 2, 3], [0, 4, 3, 2]])
    # Mix winding and ordering. The index into triangles must remain exact.
    triangles = np.array([[0, 3, 4], [0, 1, 2], [4, 2, 3], [1, 2, 3], [0, 2, 4], [0, 1, 3]])
    return dict(points=points, tets=tets, triangles=triangles)


@pytest.mark.parametrize("direction", [1, -1])
def test_mesh_section_keeps_whole_elements_and_marks_new_faces(direction):
    mesh = _mesh()
    section = MeshSection(mesh)
    whole = section.surface(None)
    np.testing.assert_array_equal(whole["boundary"], np.arange(6))
    np.testing.assert_array_equal(whole["element"], [1, 0, 1, 0, 1, 0])
    # Plane intersects the right/left tetrahedron, but its centroid is removed.
    half = section.surface(_plane(.1 * direction, direction))
    assert half.n_cells == 4 and half.n_points == 4
    assert np.all(half["element"] == (1 if direction == 1 else 0))
    assert not np.any(half.points[:, 0] * direction > 0)
    outside = half["boundary"] >= 0
    assert outside.sum() == 3
    np.testing.assert_array_equal(np.sort(half["node"][half.regular_faces[outside]]),
                                  np.sort(mesh["triangles"][half["boundary"][outside]]))
    assert half["boundary"][~outside].item() == -1
    assert half.cell_normals[~outside, 0].item() == pytest.approx(direction)
    assert section.surface(_plane(.25 * direction, direction)).n_cells == 6
    assert not section.surface(_plane(-.5 * direction, direction)).n_cells


def _quadratic():
    mesh = _mesh()
    vertices = mesh["points"][mesh["tets"]]
    mids = vertices[:, [[0, 1], [1, 2], [2, 0], [0, 3], [1, 3], [2, 3]]].mean(axis=2)
    xyz = np.concatenate([vertices, mids], axis=1).reshape(-1, 3)
    nodes, ids = np.unique(xyz, return_inverse=True, axis=0)
    return dict(nodes=nodes, tetra10=ids.reshape(-1, 10),
                displacement_mm=np.tile((.1, 0., 0.), (len(nodes), 1)))


def test_result_cut_uses_midside_nodes_and_only_real_element_edges():
    arrays = _quadratic()
    nodes = arrays["nodes"]
    field = np.zeros(len(nodes))
    field[nodes[:, 0] == .5] = 1.
    # The displaced model is translated by .2, so X=.45 cuts at original X=.25.
    surface, wire = cut_result(arrays, 2., _plane(.45), (field, "node"))
    assert surface.area == pytest.approx(.75**2 / 2)
    np.testing.assert_allclose(surface.points[:, 0], .45)
    np.testing.assert_allclose(surface.point_data["field"], .5)
    segments = wire.points[wire.lines.reshape(-1, 3)[:, 1:]]
    lengths = np.linalg.norm(segments[:, 1] - segments[:, 0], axis=1)
    assert lengths.sum() == pytest.approx(.75 * (2 + np.sqrt(2)))
    assert not cut_result(arrays, 2., _plane(2.), (field, "node"))[0].n_cells


def test_result_cut_keeps_stress_discontinuous_at_parent_boundary():
    arrays = _quadratic()
    stress = np.array([10., 80.])
    plane = (np.array([0., .25, 0.]), np.array([0., 1., 0.]))
    surface, wire = cut_result(arrays, 0., plane, (stress, "element"))
    assert surface.area == pytest.approx(.75**2)
    x = surface.cell_centers().points[:, 0]
    assert np.any(x < 0) and np.any(x > 0)
    np.testing.assert_allclose(surface.cell_data["field"], np.where(x > 0, 10., 80.))
    segments = wire.points[wire.lines.reshape(-1, 3)[:, 1:]]
    common = segments[np.all(np.isclose(segments[:, :, 0], 0), axis=1)]
    assert np.abs(common[:, 0, 2] - common[:, 1, 2]).sum() == pytest.approx(.75)
    # Cutting exactly on a shared facet must pick the retained side only.
    surface, _ = cut_result(arrays, 0., _plane(0.), (stress, "element"))
    assert surface.area == pytest.approx(.5)
    assert np.all(surface.cell_data["field"] == 80.)
