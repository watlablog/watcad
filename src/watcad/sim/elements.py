"""Elevate linear Gmsh tetrahedra using shared edges and validate CAD conformity."""
from collections import defaultdict

import numpy as np

# VTK and scikit-fem ordering. Gmsh supplies only the four corners. Generate
# the remaining nodes by endpoint pair, never by Gmsh's TET10 local number.
EDGES = np.array([[0, 1], [1, 2], [2, 0], [0, 3], [1, 3], [2, 3]])
_GRAD = np.vstack((-np.ones(3), np.eye(3)))


def _project(part, kind, index, points):
    if not hasattr(part.context, "project_mesh"):
        raise ValueError("Rebuild the native extension for curved mesh projection.")
    result = np.asarray(part.context.project_mesh(kind, int(index), points.tolist()))
    if result.shape != points.shape or not np.isfinite(result).all():
        raise ValueError("Invalid projected CAD coordinates.")
    return result


def _face_area_error(part, mesh, shifts):
    """Integrate the same quadratic triangular patches used for surface loads."""
    from .facets import surface_areas
    area = surface_areas(mesh["points"][mesh["triangles"]], shifts)
    sums = np.bincount(mesh["face_ids"], weights=area)
    return float(max(abs(sums[f.index] / f.area_mm2 - 1.) for f in part.faces))


def _boundary(part, mesh, edges, midpoints, curved):
    """Group by the supporting BRep entity, with priority to a shared edge."""
    from .sizing import Sizing
    sizing = Sizing(part, dict(size_mm=mesh["quality"]["size_mm"]))
    local_face = {f.index: i for i, f in enumerate(part.faces)}
    points, tri = mesh["points"], mesh["triangles"]
    edge_ids = {tuple(pair): i for i, pair in enumerate(edges)}
    incident = defaultdict(set)
    face_edges = np.empty_like(tri)
    for i, (corners, face) in enumerate(zip(tri, mesh["face_ids"], strict=True)):
        for j in range(3):
            eid = edge_ids[tuple(sorted((corners[j], corners[(j+1) % 3])))]
            face_edges[i, j] = eid
            incident[eid].add(local_face[face])
    chord_centers = midpoints.copy()
    if curved:
        batches = defaultdict(list)
        for eid, faces in incident.items():
            if all(sizing.faces[f]["kind"] == "plane" for f in faces):
                continue
            if len(faces) == 1:
                key = "face", next(iter(faces))
            else:
                index = sizing.owner(*sorted(faces), points[edges[eid]])
                if index is None:
                    # Smooth patches can share a BRep boundary without a
                    # persistent edge key. Accept only coincident projections.
                    a, b = [_project(part, "face", i, midpoints[[eid]])[0] for i in faces]
                    if np.linalg.norm(a - b) > 1.e-7:
                        raise ValueError("Ambiguous support at the intersection of two CAD faces.")
                    midpoints[eid] = a
                    continue
                key = "edge", index
            batches[key].append(eid)
        for (kind, index), ids in batches.items():
            midpoints[ids] = _project(part, kind, index, chord_centers[ids])
    # Probe the actual isoparametric triangular patch at the centroid,
    # midpoints and both quarter-points on each edge. This is a sample,
    # not an upper bound over a trimmed free-form surface.
    offset = midpoints - chord_centers
    if curved and np.any(np.abs(offset) > 1.e-13):
        mesh["quality"]["max_face_area_error"] = _face_area_error(part, mesh, offset[face_edges])
    worst = 0.
    for face in part.faces:
        if face.kind == "plane":
            continue
        indices = np.flatnonzero(mesh["face_ids"] == face.index)
        boundary_edges = np.unique(face_edges[indices])
        a, b = points[edges[boundary_edges]].transpose(1, 0, 2)
        center = points[tri[indices]].mean(axis=1) + 4/9 * offset[face_edges[indices]].sum(axis=1)
        samples = np.vstack((center, midpoints[boundary_edges],
                             .75*a + .25*b + .75*offset[boundary_edges],
                             .25*a + .75*b + .75*offset[boundary_edges]))
        projected = _project(part, "face", local_face[face.index], samples)
        worst = max(worst, float(np.linalg.norm(samples - projected, axis=1).max()))
    return worst


def _quality(corners, shifts, regions=None, targets=None):
    # h_max / minimum altitude, normalized to one for a regular tetrahedron.
    vectors = corners[:, EDGES[:, 1]] - corners[:, EDGES[:, 0]]
    lengths = np.linalg.norm(vectors, axis=2)
    jac = (corners[:, 1:] - corners[:, :1]).transpose(0, 2, 1)
    linear = np.linalg.det(jac)
    areas = np.stack([np.linalg.norm(np.cross(vectors[:, a], vectors[:, b]), axis=1)
                      for a, b in ((0, 1), (0, 3), (1, 4), (2, 5))])
    aspect = np.sqrt(2/3) * lengths.max(axis=1) * areas.max(axis=0) / linear
    denominator = np.max(np.prod(lengths[:, [[0, 2, 3], [0, 1, 4], [1, 2, 5], [3, 4, 5]]], axis=2), axis=1)
    scaled = np.sqrt(2.) * linear / denominator
    minimum, volume = linear.copy(), linear.copy()/6
    curved = np.flatnonzero(np.any(np.abs(shifts) > 1.e-13, axis=(1, 2)))
    if len(curved):
        from skfem.quadrature import get_quadrature_tet
        x, weights = get_quadrature_tet(5)
        bary = np.column_stack((1 - x.sum(axis=0), x.T))
        probes = np.vstack((bary, np.eye(4), np.eye(4)[EDGES].mean(axis=1), np.full(4, .25)))
        volume[curved] = 0
        minimum[curved] = np.inf
        scaled[curved] = np.inf
        i, j = EDGES.T
        for k, p in enumerate(probes):
            derivative = 4 * (p[i, None] * _GRAD[j] + p[j, None] * _GRAD[i])
            J = jac[curved] + shifts[curved].transpose(0, 2, 1) @ derivative
            det = np.linalg.det(J)
            # Tangents at all four reference corners under the local Jacobian.
            vec = J @ (np.vstack((np.zeros(3), np.eye(3)))[j] -
                       np.vstack((np.zeros(3), np.eye(3)))[i]).T
            lengths_at = np.linalg.norm(vec, axis=1)
            scale = np.prod(lengths_at[:, [[0,2,3], [0,1,4], [1,2,5], [3,4,5]]], axis=2).max(axis=1)
            minimum[curved] = np.minimum(minimum[curved], det)
            scaled[curved] = np.minimum(scaled[curved], np.sqrt(2.)*det / scale)
            if k < len(weights):
                volume[curved] += weights[k]*det
    invalid = (minimum <= 0) | (scaled <= 0) | ~np.isfinite(scaled)
    if np.any(invalid):
        from .meshing import MeshQualityError
        raise MeshQualityError(f"{invalid.sum()} inverted or degenerate tetrahedra after projection. "
                               "Refine the boundary or select straight geometry.",
                               elements=len(corners), negative_jacobians=int((minimum < 0).sum()),
                               invalid_elements=int(invalid.sum()),
                               min_scaled_jacobian=float(scaled.min()) if np.isfinite(scaled).all() else None)
    if targets is not None:
        region_volumes = np.bincount(regions, weights=volume, minlength=len(targets))
        if np.max(np.abs(region_volumes / targets - 1)) > .01:
            raise ValueError("Projected solid volume differs from CAD by more than 1%.")
    q = dict(min_edge_mm=float(lengths.min()), max_edge_mm=float(lengths.max()),
             min_jacobian_mm3=float(minimum.min()), min_scaled_jacobian=float(scaled.min()),
             negative_jacobians=0, max_aspect_ratio=float(aspect.max()), volume_mm3=float(volume.sum()))
    return np.column_stack((aspect, minimum, scaled)), q


def prepare_elements(part, mesh, settings):
    from skfem import MeshTet
    points, tets = mesh["points"], mesh["tets"]
    domain = MeshTet(np.ascontiguousarray(points.T), np.ascontiguousarray(tets.T))
    edges = domain.edges.T
    midpoints = points[edges].mean(axis=1)
    curved = settings["geometry"] == "curved"
    error = _boundary(part, mesh, edges, midpoints, curved)
    count = len(points)
    if settings["order"] == 2:
        mesh["nodes"] = np.vstack((points, midpoints))
        mesh["tetra10"] = np.column_stack((tets, domain.t2e.T + count))
        count += len(midpoints)
    shifts = (midpoints - points[edges].mean(axis=1))[domain.t2e.T]
    targets = mesh["quality"].pop("region_volumes", None)
    mesh["cell_quality"], stats = _quality(points[tets], shifts, mesh.get("regions"), targets)
    q = mesh["quality"]
    q.update(stats, elements=len(tets), nodes=count, dofs=3*count, order=settings["order"],
             geometry=settings["geometry"], max_deviation_mm=error, deviation_method="sampled",
             curved_mapping=bool(np.any(np.abs(shifts) > 1.e-13)))
    # Bound diagnostics in JSON regardless of mesh size. The detailed
    # per-cell arrays remain in the generated mesh.
    q["lowest_scaled_jacobians"] = [
        dict(element=int(i + 1), value=float(mesh["cell_quality"][i, 2]),
             corner_mean_mm=points[tets[i]].mean(axis=0).tolist())
        for i in np.argsort(mesh["cell_quality"][:, 2])[:5]]
    if q["max_face_area_error"] > .02:
        raise ValueError("Projected face area differs from CAD by more than 2%. Refine the boundary.")
    q["volume_error"] = abs(q["volume_mm3"] / q["cad_volume_mm3"] - 1.)
    if q["volume_error"] > .01:
        raise ValueError("Projected mesh volume differs from CAD by more than 1%.")
    return mesh
