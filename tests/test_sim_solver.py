"""Check the FEM kernel with meshes independent of Gmsh and the CAD kernel."""

import json

import numpy as np
import pytest

from watcad.materials import preset
from watcad.sim.solver import beam_metrics, solve_mesh

sk = pytest.importorskip("skfem")
STEEL = preset("SS400")
CLAMP = dict(type="clamp", faces=[0])
FORCE = dict(type="force", faces=[1], vector_N=[0, 0, -100.])


def _block(lengths=(20., 10., 5.), divisions=(2, 1, 1)):
    domain = sk.MeshTet.init_tensor(*[
        np.linspace(0., length, n + 1) for length, n in zip(lengths, divisions)
    ]).oriented()
    p, cells = domain.p.T, domain.t.T
    # Number faces -X, +X, -Y, +Y, -Z, +Z. Deliberately shuffle facet order.
    tris = domain.facets[:, domain.boundary_facets()].T[::-1].copy()
    xyz = p[tris]
    face_ids = np.full(len(tris), -1)
    for i, size in enumerate(lengths):
        face_ids[(xyz[:, :, i] == 0.).all(axis=1)] = 2 * i
        face_ids[(xyz[:, :, i] == size).all(axis=1)] = 2 * i + 1
    assert (face_ids >= 0).all()
    return dict(points=p, tets=cells, triangles=tris, face_ids=face_ids,
                regions=np.zeros(len(cells), dtype=int))


def test_cantilever_tip_area_average_signed_stress_and_reactions():
    # At 20 and 40 divisions the section runs along shared edges. At
    # 31 divisions it crosses triangles and needs interpolated stresses.
    tip = []
    for divisions in ((20, 2, 1), (31, 3, 2), (40, 4, 2)):
        mesh = _block((200., 20., 10.), divisions)
        arrays, metrics = solve_mesh(mesh, STEEL, [CLAMP, FORCE])
        json.dumps(metrics, allow_nan=False)
        assert metrics["dofs"] == 3 * len(arrays["nodes"])
        assert metrics["force_error"] < .001 and metrics["moment_error"] < .001
        np.testing.assert_allclose(metrics["reaction_N"], [0, 0, 100], atol=1e-5)
        np.testing.assert_allclose(metrics["reaction_moment_Nmm"], [1000, -20000, 0], atol=1e-3)
        section = beam_metrics(mesh, arrays)
        assert section["top_mpa"] == pytest.approx(30, rel=.05)
        assert section["bottom_mpa"] == pytest.approx(-30, rel=.05)
        tip.append(section["tip_uz_mm"])
    assert tip[-1] == pytest.approx(-.780487804878, rel=.02)
    assert abs((tip[-1] - tip[-2]) / tip[-1]) < .01
    cells = arrays["tetra10"]
    assert np.array_equal(cells[:, :4], mesh["tets"])
    edges = [[0, 1], [1, 2], [2, 0], [0, 3], [1, 3], [2, 3]]
    np.testing.assert_allclose(arrays["nodes"][cells[:, 4:]], mesh["points"][cells[:, edges]].mean(axis=2))


def test_displacement_patch_and_stress_tensor():
    # Rollers on the three coordinate planes allow free Poisson contraction.
    def fix_axis(face, i, value=0.):
        vector = [None] * 3
        vector[i] = value
        return dict(type="displacement", faces=[face], vector_mm=vector)

    conditions = [fix_axis(0, 0), fix_axis(2, 1), fix_axis(4, 2), fix_axis(1, 0, .02)]
    arrays, metrics = solve_mesh(_block(), STEEL, conditions)
    u = arrays["nodes"] * [.001, -.0003, -.0003]
    np.testing.assert_allclose(arrays["displacement_mm"], u, atol=1e-12)
    np.testing.assert_allclose(arrays["stress_MPa"][:, 0], 205.)
    np.testing.assert_allclose(arrays["stress_MPa"][:, 1:], 0., atol=1e-9)
    np.testing.assert_allclose(arrays["von_mises_MPa"], 205.)
    assert metrics["force_error"] < 1e-9
    right = np.isclose(arrays["nodes"][:, 0], 20.)
    assert arrays["reaction_N"][right, 0].sum() == pytest.approx(205 * 50.)


def test_force_once_per_selection_inward_pressure_and_gravity_units():
    # +X and +Y faces have areas of 50 and 100 mm². Their centroids are
    # (20,5,2.5) and (10,10,2.5). Check both the resultant and its line of action.
    mesh = _block()
    arrays, metrics = solve_mesh(mesh, STEEL, [
        CLAMP, dict(type="force", faces=[1, 3], vector_N=[0., 0., -30.])
    ])
    np.testing.assert_allclose(metrics["force_N"], [0, 0, -30])
    np.testing.assert_allclose(metrics["force_moment_Nmm"], [-250, 400, 0])
    # A constant traction on a P2 triangle acts only on edge midpoints.
    np.testing.assert_allclose(arrays["load_N"][:len(mesh["points"])], 0., atol=1e-12)
    _, pressure = solve_mesh(mesh, STEEL, [CLAMP, dict(type="pressure", faces=[1, 3], pressure_MPa=2.)])
    np.testing.assert_allclose(pressure["force_N"], [-100., -200., 0.], atol=1e-10)
    _, gravity = solve_mesh(mesh, STEEL, [CLAMP, dict(type="gravity", vector_m_s2=[0., 0., -10.])])
    np.testing.assert_allclose(gravity["force_N"], [0., 0., -.0785])
    np.testing.assert_allclose(gravity["force_moment_Nmm"], [-.3925, .785, 0.])


def test_disconnected_regions_each_need_all_six_rigid_modes_constrained():
    one = _block()
    two = dict(points=np.vstack([one["points"], one["points"] + [0., 0., 30.]]),
               tets=np.vstack([one["tets"], one["tets"] + len(one["points"])]),
               triangles=np.vstack([one["triangles"], one["triangles"] + len(one["points"])]),
               face_ids=np.r_[one["face_ids"], one["face_ids"] + 6],
               regions=np.r_[one["regions"], one["regions"] + 1])
    with pytest.raises(ValueError, match="Solid 2.*6 free"):
        solve_mesh(two, STEEL, [CLAMP, FORCE])
    with pytest.raises(ValueError, match="Solid 2.*1 free"):
        solve_mesh(two, STEEL, [CLAMP, FORCE, dict(type="displacement", faces=[6], vector_mm=[0., 0., None])])
    arrays, _ = solve_mesh(two, STEEL, [dict(type="clamp", faces=[0, 6]), FORCE])
    np.testing.assert_allclose(arrays["displacement_mm"][arrays["nodes"][:, 2] >= 30.], 0.)


def test_reject_missing_faces_bad_boundary_and_conflicting_restraints():
    mesh = _block()
    with pytest.raises(ValueError, match="Conflicting displacements along Z"):
        solve_mesh(mesh, STEEL, [CLAMP, dict(type="displacement", faces=[2], vector_mm=[None, None, .1])])
    with pytest.raises(ValueError, match="valid PartBody faces"):
        solve_mesh(mesh, STEEL, [CLAMP, dict(FORCE, faces=[1, 99])])
    mesh["triangles"][0] = mesh["triangles"][1]
    with pytest.raises(ValueError, match="Boundary triangles"):
        solve_mesh(mesh, STEEL, [CLAMP, FORCE])


def test_reject_oversized_quadratic_mesh_before_allocating_basis(monkeypatch):
    from watcad.sim import solver

    mesh = _block()
    monkeypatch.setattr(solver, "MAX_DOFS", 3 * len(mesh["points"]))
    monkeypatch.setattr(sk, "Basis", lambda *_a, **_kw: pytest.fail("Allocated a quadratic basis."))
    with pytest.raises(ValueError, match="Increase the mesh size"):
        solve_mesh(mesh, STEEL, [CLAMP, FORCE])


def test_pressure_on_four_actual_through_holes_points_into_the_metal():
    pytest.importorskip("gmsh")
    from watcad.samples import PARTS
    from watcad.sim import load_part, meshing

    part = load_part(next(s.path for s in PARTS if s.title == "Four-Hole Plate"))
    holes = [f for f in part.faces if f.kind == "cylinder"]
    assert len(holes) == 4
    mesh = meshing.generate_mesh(part, 8.)
    arrays, metrics = solve_mesh(mesh, STEEL, [
        dict(type="clamp", faces=[f.index for f in part.faces if abs(f.center_mm[2]) < 1e-6]),
        dict(type="pressure", faces=[f.index for f in holes], pressure_MPa=1.),
    ])
    np.testing.assert_allclose(metrics["force_N"], 0., atol=1e-8)
    assert metrics["force_error"] < .001 and metrics["moment_error"] < .001
    for face in holes:
        offset = arrays["nodes"][:, :2] - face.center_mm[:2]
        radius = np.linalg.norm(offset, axis=1)
        wall = radius <= 3.001
        # A reversed normal also has zero resultant. Check the radial thrust
        # independently for each hole, allowing for polygonal approximation.
        radial = np.sum(arrays["load_N"][wall, :2] * offset[wall] / radius[wall, None])
        assert radial == pytest.approx(60. * np.pi, rel=.005)
