"""Numerical controls for the Phase 0 review, independent of MeshState."""

from itertools import product

import numpy as np
import pytest


def test_tet_solver_requires_every_triangle_of_the_pressure_face():
    pytest.importorskip("skfem")
    from watcad.materials import preset
    from watcad.sim.solver import solve_mesh

    # Split the bottom face into 0.495 and 0.005 mm² triangles with one CAD ID.
    mesh = dict(
        points=np.array([(0., 0., 0.), (1., 0., 0.), (0., 1., 0.), (0., 0., 1.), (.99, 0., 0.)]),
        tets=np.array([(0, 4, 2, 3), (4, 1, 2, 3)]),
        regions=np.array([0, 0]),
        triangles=np.array([(0, 3, 2), (0, 4, 3), (4, 1, 3), (1, 2, 3), (0, 2, 4), (4, 2, 1)]),
        face_ids=np.array([0, 1, 1, 2, 3, 3]),
        quality=dict(order=1),
    )
    conditions = [dict(type="clamp", faces=[0]), dict(type="pressure", faces=[3], pressure_MPa=200.)]
    steel = preset("SS400")
    _, metrics = solve_mesh(mesh, steel, conditions)
    np.testing.assert_allclose(metrics["force_N"], [0., 0., 100.], atol=1e-10)
    np.testing.assert_allclose(metrics["reaction_N"], [0., 0., -100.], atol=1e-10)

    # Omitting the small triangle would silently reduce the load by 1 N.
    mesh["triangles"] = mesh["triangles"][:-1]
    mesh["face_ids"] = mesh["face_ids"][:-1]
    progress = []
    with pytest.raises(ValueError, match="Boundary triangles must match"):
        solve_mesh(mesh, steel, conditions, progress=progress.append)
    assert not any(step.startswith("Assembling") for step in progress)


def _independent_hex8(*, partial):
    """Four unit cubes, 1 MPa axial traction. Test-only NumPy experiment."""
    corners = np.array(list(product((0, 1), repeat=3)))
    signs = 2 * corners - 1
    xyz = np.array(list(product(range(3), range(3), range(2))), dtype=float)
    node_ids = np.arange(len(xyz)).reshape(3, 3, 2)
    cells = {(x, y): node_ids[tuple((corners + [x, y, 0]).T)]
             for x, y in product(range(2), repeat=2)}
    if partial:
        # Duplicate the top edge only on the right of the x=1 interface.
        edge = node_ids[1, 2]
        cells[1, 1][np.isin(cells[1, 1], edge)] = len(xyz) + np.arange(2)
        xyz = np.vstack((xyz, xyz[edge]))

    young, poisson = 205000., .30  # MPa
    mu = young / (2 * (1 + poisson))
    elasticity = np.diag([2 * mu] * 3 + [mu] * 3)
    elasticity[:3, :3] += 2 * mu * poisson / (1 - 2 * poisson)
    stiffness = np.zeros((xyz.size, xyz.size))
    load = np.zeros(xyz.size)
    samples = []
    gauss = np.array([-1., 1.]) / np.sqrt(3.)
    for nodes in cells.values():
        dofs = (3 * nodes[:, None] + np.arange(3)).ravel()
        coords = xyz[nodes]
        for point in product(gauss, repeat=3):
            factors = 1 + signs * point
            gradients = signs * np.roll(factors, 1, axis=1) * np.roll(factors, -1, axis=1) / 8
            jac = coords.T @ gradients
            det = np.linalg.det(jac)
            assert det == pytest.approx(.125)
            strain = np.zeros((6, 24))
            for i, (dx, dy, dz) in enumerate(gradients @ np.linalg.inv(jac)):
                strain[:, 3*i:3*i+3] = ((dx, 0, 0), (0, dy, 0), (0, 0, dz),
                                         (dy, dx, 0), (0, dz, dy), (dz, 0, dx))
            stiffness[np.ix_(dofs, dofs)] += det * (strain.T @ elasticity @ strain)
            samples.append((dofs, strain))
        load[3 * nodes[coords[:, 0] == 2]] += .25  # N per corner of each loaded square

    assert load.sum() == pytest.approx(2.)
    fixed = (xyz == 0.).ravel()  # Roller supports allow free lateral contraction.
    free = ~fixed
    displacement = np.zeros_like(load)
    displacement[free] = np.linalg.solve(stiffness[np.ix_(free, free)], load[free])
    residual = stiffness @ displacement - load
    assert np.max(np.abs(residual[free])) < 1e-11
    reaction = residual[::3][fixed[::3]].sum()
    stress = [(elasticity @ strain @ displacement[dofs])[0] for dofs, strain in samples]
    return reaction, load @ displacement / load.sum(), min(stress), max(stress)


def test_independent_force_balance_alone_does_not_detect_partial_sharing():
    intact = _independent_hex8(partial=False)
    partial = _independent_hex8(partial=True)
    assert intact == pytest.approx((-2., 2. / 205000., 1., 1.), rel=1e-9)
    assert partial[0] == pytest.approx(-2., rel=1e-9)
    assert partial[1] / intact[1] == pytest.approx(1.89806321543, rel=1e-7)
    # Ranges reported to five decimal places in the independent calculation.
    assert partial[2:] == pytest.approx((-.13844, 1.84742), abs=5e-6)
