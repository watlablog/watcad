"""Small-strain isotropic elasticity on a labelled tetrahedral mesh."""
from __future__ import annotations

from time import perf_counter
import warnings

import numpy as np
from scipy.sparse.linalg import MatrixRankWarning, spsolve

from ..materials import Material


# Limit the fill-in risk of direct 3D factorization on a desktop. The actual
# memory cost also depends on connectivity and the ordering selected by SuperLU.
MAX_DOFS = 180_000


def _boundary_facets(domain, mesh):
    """Map CAD triangles to scikit-fem facets, independent of numbering and winding."""
    boundary = domain.boundary_facets()
    faces = np.asarray(mesh["face_ids"])
    source = np.sort(mesh["triangles"], axis=1)
    target = domain.facets[:, boundary].T
    source_order, target_order = np.lexsort(source.T), np.lexsort(target.T)
    if faces.shape != boundary.shape or not np.array_equal(source[source_order], target[target_order]):
        raise ValueError("Boundary triangles must match the exterior of the volume mesh exactly.")
    indices = np.empty_like(boundary)
    indices[source_order] = boundary[target_order]
    return indices, faces


def _check_restraints(nodes, cells, regions, fixed):
    """An independent rigid motion has six parameters per connected solid."""
    for region in np.unique(regions):
        ids = np.unique(cells[regions == region])
        points = nodes[ids]
        rows, axes = np.nonzero(fixed[ids])
        free = np.eye(6)
        if rows.size:
            # Centre and scale the lever arms to make this test independent of
            # the distance from the origin and the units of the model.
            offsets = (points[rows] - points.mean(axis=0)) / np.ptp(points, axis=0).max()
            directions = np.eye(3)[axes]
            motions = np.hstack((directions, np.cross(offsets, directions)))
            # Work with only six columns even on large faces. Pad short
            # selections so we also get all null vectors for one or two DOFs.
            _, singular, vectors = np.linalg.svd(np.vstack((motions, np.zeros((6, 6)))), full_matrices=False)
            free = vectors[singular <= singular[0] * max(motions.shape) * np.finfo(float).eps]
        if len(free):
            names = ("Tx", "Ty", "Tz", "Rx", "Ry", "Rz")
            modes = ", ".join(name for name, v in zip(names, np.linalg.norm(free, axis=0)) if v > 1e-8)
            center = ", ".join(f"{x:.5g}" for x in points.mean(axis=0))
            noun = "mode" if len(free) == 1 else "modes"
            raise ValueError(
                f"Solid {region + 1} is under-constrained ({len(free)} free rigid-body {noun}). "
                f"Near ({center}) mm, check translation (T) and rotation (R) components: {modes}. "
                "Add restraints to this solid."
            )


def _conditions(basis, mesh, material, conditions):
    from skfem import FacetBasis, LinearForm, asm
    from skfem.helpers import dot
    from .traction import traction_values

    @LinearForm
    def uniform(v, w):
        return w.x_force * v[0] + w.y_force * v[1] + w.z_force * v[2]

    @LinearForm
    def pressure(v, w):
        return -w.pressure * dot(w.n, v)

    facets, face_ids = _boundary_facets(basis.mesh, mesh)
    force = np.zeros(basis.N)
    prescribed = np.full((basis.N // 3, 3), np.nan)
    tractions = []

    def restrain(nodes, values):
        if len(values) != 3 or all(v is None for v in values):
            raise ValueError("Specify at least one displacement component.")
        for axis, value in enumerate(values):
            if value is None:
                continue
            if not np.isfinite(value):
                raise ValueError("Prescribed displacements must be finite.")
            old = prescribed[nodes, axis]
            if np.any(np.isfinite(old) & (old != value * 1e-3)):
                raise ValueError(f"Conflicting displacements along {'XYZ'[axis]} at shared nodes.")
            prescribed[nodes, axis] = value * 1e-3

    for item in conditions:
        kind = item["type"]
        if kind == "vertex_displacement":
            xyz = np.asarray(item["point_mm"], dtype=float)
            ids = np.flatnonzero(np.linalg.norm(mesh["points"] - xyz, axis=1) <= 1e-7)
            if len(ids) != 1:
                raise ValueError("Vertex Displacement needs exactly one matching mesh vertex. Check the selection.")
            restrain(ids, item["vector_mm"])
            continue
        if kind == "gravity":
            load_basis = basis
            vector = material.density * np.asarray(item["vector_m_s2"], dtype=float)
        else:
            selected = item["faces"]
            if not len(selected) or np.setdiff1d(selected, face_ids).size:
                raise ValueError(f"Select valid PartBody faces for {kind}.")
            ids = facets[np.isin(face_ids, selected)]
            if kind in ("clamp", "displacement"):
                values = (0., 0., 0.) if kind == "clamp" else item["vector_mm"]
                restrain(np.unique(basis.get_dofs(facets=ids).all() // 3), values)
                continue
            order = 6 if kind == "traction" else (2 if basis.mesh.affine else 5)
            load_basis = FacetBasis(basis.mesh, basis.elem, facets=ids, intorder=order)
            if kind == "traction":
                # Consistent nodal loads at the physical quadrature points, including
                # midside shape functions and the local outward normal on curved faces.
                xyz = np.asarray(load_basis.global_coordinates()) * 1000.
                values = traction_values(item["vector_MPa"], xyz, np.asarray(load_basis.normals)) * 1e6
                applied = asm(uniform, load_basis, x_force=values[0], y_force=values[1], z_force=values[2])
                force += applied
                xyz_nodes = basis.doflocs[:, ::3].T * 1000.
                tractions.append(dict(
                    force_N=applied.reshape(-1, 3).sum(axis=0).tolist(),
                    moment_Nmm=np.cross(xyz_nodes, applied.reshape(-1, 3)).sum(axis=0).tolist(),
                    min_MPa=(values.min(axis=(1, 2)) * 1e-6).tolist(),
                    max_MPa=(values.max(axis=(1, 2)) * 1e-6).tolist()))
                continue
            if kind == "pressure":
                force += asm(pressure, load_basis, pressure=item["pressure_MPa"] * 1e6)
                continue
            if kind != "force":
                raise ValueError(f"Unsupported static load or restraint: {kind}.")
            # Total applied force is shared across the entire selection.
            vector = np.asarray(item["vector_N"], dtype=float) / load_basis.dx.sum()
        if vector.shape != (3,):
            raise ValueError("Specify three load components.")
        force += asm(uniform, load_basis, x_force=vector[0], y_force=vector[1], z_force=vector[2])
    if not np.isfinite(force).all():
        raise ValueError("Applied loads must be finite.")
    return prescribed, force, tractions


def _stresses(basis, displacement, lam, mu):
    # On an affine P2 tetrahedron stress is linear. Its volume average is
    # exactly the centroid value. Keep the unaveraged xx field for sections.
    if not basis.mesh.affine:
        # The gradient of a curved element is not affine. Evaluate it at
        # the actual reference centroid and corners rather than extrapolating.
        from skfem import Basis
        points = np.vstack((np.full(3, .25), np.zeros(3), np.eye(3)))
        basis = Basis(basis.mesh, basis.elem, quadrature=(points.T, np.ones(5)))
    g = basis.interpolate(displacement).grad
    hydro = lam * (g[0, 0] + g[1, 1] + g[2, 2])
    xx = hydro + 2 * mu * g[0, 0]
    components = (xx, hydro + 2 * mu * g[1, 1], hydro + 2 * mu * g[2, 2],
                  mu * (g[0, 1] + g[1, 0]), mu * (g[1, 2] + g[2, 1]),
                  mu * (g[2, 0] + g[0, 2]))
    stress = np.column_stack([component.mean(axis=1) if basis.mesh.affine else component[:, 0] for component in components]) * 1e-6
    x, y, z, xy, yz, zx = stress.T
    vm = np.sqrt(.5 * ((x - y)**2 + (y - z)**2 + (z - x)**2) + 3 * (xy**2 + yz**2 + zx**2))
    barycentric = np.vstack((1. - basis.X.sum(axis=0), basis.X))
    corners = (xx @ np.linalg.inv(barycentric) if basis.mesh.affine else xx[:, 1:]) * 1e-6
    return stress, vm, corners


def _balance(nodes, force, reaction):
    """Resultants at the global origin, including reactions at P2 midpoints."""
    def resultants(loads, supports):
        applied = loads.sum(axis=0)
        resisted = supports.sum(axis=0)
        # Normalize against the applied loads, not large cancelling reactions
        # on a narrow support. With prescribed motion alone use reactions and
        # a unit floor, since pure translation creates only roundoff residuals.
        scale = np.linalg.norm(loads, axis=1).sum()
        if not scale:
            scale = max(1., np.linalg.norm(supports, axis=1).sum())
        error = float(np.linalg.norm(applied + resisted) / scale)
        return applied.tolist(), resisted.tolist(), error

    f, r, fe = resultants(force, reaction)
    m, rm, me = resultants(np.cross(nodes, force), np.cross(nodes, reaction))
    return dict(force_N=f, reaction_N=r, force_moment_Nmm=m, reaction_moment_Nmm=rm,
                force_error=fe, moment_error=me)


def solve_mesh(mesh: dict, material: Material, conditions: list[dict], progress=print):
    """Return nodal and cell arrays in mm, N and MPa, plus a JSON-ready summary.

    Solve in SI units. Each P2 node has interleaved XYZ DOFs. ElementTetP2
    orders its edges 01, 12, 20, 03, 13, 23, matching VTK_QUADRATIC_TETRA.
    """
    from skfem import Basis, ElementTetP1, ElementTetP2, ElementVector, MeshTet, MeshTet2, asm, condense
    from skfem.models.elasticity import lame_parameters, linear_elasticity

    if not isinstance(material, Material):
        raise ValueError("Assign a material to the Part or Study before solving.")
    started = perf_counter()
    progress("Checking loads and restraints")
    domain = MeshTet(np.ascontiguousarray(mesh["points"].T * 1e-3),
                     np.ascontiguousarray(mesh["tets"].T))
    q = mesh.get("quality", {})
    linear = q.get("order", 2) == 1
    dofs = 3 * (domain.nvertices + (0 if linear else domain.nedges))
    if dofs > MAX_DOFS:
        raise ValueError(f"The {'linear' if linear else 'quadratic'} mesh needs {dofs:,} DOFs, above the direct solver limit "
                         f"of {MAX_DOFS:,}. Increase the mesh size in mm and solve again.")
    if not linear and "tetra10" in mesh:
        if not np.array_equal(domain.t2e.T + domain.nvertices, mesh["tetra10"][:, 4:]):
            raise ValueError("The quadratic edge numbering does not match the finite element space.")
        if q.get("curved_mapping"):
            domain = MeshTet2(np.ascontiguousarray(mesh["nodes"].T * 1e-3), domain.t)
    element = ElementTetP1() if linear else ElementTetP2()
    basis = Basis(domain, ElementVector(element), intorder=2 if domain.affine else 5)
    nodes = np.ascontiguousarray(basis.doflocs[:, ::3].T * 1000.)
    cells = np.ascontiguousarray(basis.element_dofs[::3].T // 3)
    prescribed, force, tractions = _conditions(basis, mesh, material, conditions)
    fixed = np.isfinite(prescribed)
    _check_restraints(nodes, cells, np.asarray(mesh["regions"]), fixed)
    progress(f"Assembling stiffness matrix ({basis.N:,} DOFs)")
    lam, mu = lame_parameters(material.young_modulus_gpa * 1e9, material.poisson_ratio)
    stiffness = asm(linear_elasticity(lam, mu), basis)
    constrained = np.flatnonzero(fixed)
    displacement = np.nan_to_num(prescribed.ravel())
    assembled = perf_counter()
    progress("Solving the linear system")
    if constrained.size < basis.N:
        reduced, rhs, displacement, free = condense(stiffness, force, x=displacement, D=constrained)
        with warnings.catch_warnings():
            warnings.simplefilter("error", MatrixRankWarning)
            try:
                displacement[free] = spsolve(reduced, rhs)
            except (MatrixRankWarning, RuntimeError) as exc:
                raise ValueError("Singular stiffness matrix. Check supports and element quality.") from exc
        del reduced
    if not np.isfinite(displacement).all():
        raise ValueError("Non-finite displacements. Check supports and element quality.")
    solved = perf_counter()
    progress("Computing reactions and stresses")
    internal = stiffness @ displacement
    residual = internal - force
    reaction = np.where(fixed, residual.reshape(-1, 3), 0.)
    stress, vm, corners = _stresses(basis, displacement, lam, mu)
    delta = displacement.reshape(-1, 3) * 1000.
    loads = force.reshape(-1, 3)
    arrays = dict(nodes=nodes, displacement_mm=delta, reaction_N=reaction,
                  load_N=loads, stress_MPa=stress, von_mises_MPa=vm, stress_xx_corners_MPa=corners)
    arrays["tetra4" if linear else "tetra10"] = cells
    if not all(np.isfinite(a).all() for a in arrays.values()):
        raise ValueError("Non-finite results. Check loads, material properties and element quality.")
    metrics = _balance(nodes, loads, reaction)
    metrics.update(max_displacement_mm=float(np.linalg.norm(delta, axis=1).max()),
                   max_von_mises_mpa=float(vm.max()), dofs=int(basis.N),
                   strain_energy_Nmm=float(500. * (displacement @ internal)),
                   traction_resultants=tractions,
                   vertex_points_mm=[list(map(float, c["point_mm"])) for c in conditions if c["type"] == "vertex_displacement"],
                   assembly_s=assembled - started, solve_s=solved - assembled)
    return arrays, metrics


def _section_stress(vertices, values, z):
    """Width average on the x=100 cut, retaining both traces on a shared edge."""
    surface = np.isclose(vertices[:, :, 2], z, rtol=0., atol=1e-8)
    total = length = 0.
    for cell in np.flatnonzero(surface.sum(axis=1) == 3):
        face = surface[cell]
        x, y = vertices[cell, face, :2].T
        stress = values[cell, face]
        x = x - 100.
        x[np.abs(x) < 1e-8] = 0.
        hits = [(y[i], stress[i]) for i in np.flatnonzero(x == 0.)]
        shared = len(hits) == 2
        for i, j in ((0, 1), (1, 2), (2, 0)):
            if x[i] * x[j] < 0.:
                t = x[i] / (x[i] - x[j])
                hits.append((y[i] + t * (y[j] - y[i]), stress[i] + t * (stress[j] - stress[i])))
        if len(hits) == 2:
            (y0, s0), (y1, s1) = hits
            width = abs(y1 - y0) * (.5 if shared else 1.)
            total += width * .5 * (s0 + s1)
            length += width
    if not np.isclose(length, 20.):
        raise ValueError("The beam benchmark requires a 20 mm wide section at X = 100 mm.")
    return float(total / length)


def beam_metrics(mesh, arrays):
    """200 × 20 × 10 mm reference beam with fixed end at the origin."""
    vertices = mesh["points"][mesh["tets"]]
    tip = np.isclose(vertices[:, :, 0], 200., rtol=0., atol=1e-8)
    on_tip = tip.sum(axis=1) == 3
    if not on_tip.any():
        raise ValueError("The beam benchmark requires its loaded end at X = 200 mm.")
    a, b, c = vertices[on_tip][tip[on_tip]].reshape(-1, 3, 3).transpose(1, 0, 2)
    areas = .5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    # Exact integral of a quadratic over a triangle is A/3 times the sum
    # of its three midpoint values. The three corner shape functions integrate to zero.
    edges = np.array([[0, 1], [1, 2], [2, 0], [0, 3], [1, 3], [2, 3]])
    if "tetra4" in arrays:
        samples = arrays["tetra4"][on_tip][tip[on_tip]].reshape(-1, 3)
    else:
        samples = arrays["tetra10"][on_tip, 4:][tip[on_tip][:, edges].all(axis=2)].reshape(-1, 3)
    uz = arrays["displacement_mm"][samples, 2].mean(axis=1)
    corners = arrays["stress_xx_corners_MPa"]
    return dict(tip_uz_mm=float(np.average(uz, weights=areas)),
                top_mpa=_section_stress(vertices, corners, 10.),
                bottom_mpa=_section_stress(vertices, corners, 0.))
