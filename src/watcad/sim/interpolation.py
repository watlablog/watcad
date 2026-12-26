"""Isoparametric point location and material interpolation for TET4/TET10."""
from __future__ import annotations

import numpy as np

from .elements import EDGES
from .facets import Facets

# Tetrahedra and boundary triangles use identical first three edge slots.
_EPS = 2.e-9


def _shape(local, quadratic):
    """Values N_i and dN_i/dxi_j on a reference simplex."""
    d = local.shape[1]
    bary = np.column_stack((1. - local.sum(axis=1), local))
    grad = np.vstack((-np.ones(d), np.eye(d)))
    if not quadratic:
        return bary, np.broadcast_to(grad, (*bary.shape, d))
    i, j = (EDGES if d == 3 else EDGES[:3]).T
    values = np.column_stack((bary * (2*bary-1), 4*bary[:, i]*bary[:, j]))
    derivatives = np.concatenate(((4*bary[..., None]-1) * grad,
                                  4*(bary[:, i, None]*grad[j] + bary[:, j, None]*grad[i])), axis=1)
    return values, derivatives


def _inside(local):
    return (local.min(axis=1) >= -_EPS) & (local.sum(axis=1) <= 1. + _EPS)


def _geometry(points, local):
    n, dn = _shape(local, points.shape[1] > 4)
    return np.einsum("ni,nij->nj", n, points), points.transpose(0, 2, 1) @ dn


def _inverse(points, xyz, directions=None):
    """Invert a tetrahedron map, or intersect a triangle map with a line.

    In the triangle case the third unknown is signed distance along the ray
    from the nominal point. Reject parallel rays, singular maps and misses.
    """
    ray = directions is not None
    d = 2 if ray else 3
    nd = points - points[:, :1]
    target = xyz - points[:, 0]
    jac = nd[:, 1:d+1].transpose(0, 2, 1).copy()
    if ray:
        jac = np.concatenate((jac, -directions[..., None]), axis=2)
    # Newton iteration starts on the affine hull. Extrapolated candidates
    # may be singular or have no inverse, even for a valid curved element.
    local = np.zeros((len(xyz), 3))
    residual = target.copy()
    scale = np.linalg.norm(jac, axis=1).max(axis=1)
    tol = np.maximum(1.e-11, 2.e-12 * scale)
    active = np.ones(len(local), dtype=bool)
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        for _ in range(14):
            determinant = np.linalg.det(jac)
            # Coplanar rays at a symmetry plane may have round-off-sized
            # normal components. A tangential hit does not locate a radius.
            if ray:
                area = np.linalg.norm(np.cross(jac[:, :, 0], jac[:, :, 1]), axis=1)
                active &= np.abs(determinant) > 1.e-12 * area
            else:
                active &= determinant > 0.
            active &= np.isfinite(determinant) & (np.abs(local[:, :d]).max(axis=1) < 4.)
            mask = active & (np.linalg.norm(residual, axis=1) > tol)
            if not mask.any():
                break
            local[mask] += np.linalg.solve(jac[mask], residual[mask, :, None])[..., 0]
            value, j = _geometry(nd, local[:, :d])
            if ray:
                value -= directions * local[:, 2:]
            jac[:, :, :d] = j
            residual = target - value
    ok = active & (np.linalg.norm(residual, axis=1) <= tol) & _inside(local[:, :d])
    return local, ok


class _Bounds:
    """Conservative boxes for curved elements, indexed in radius bands."""

    def __init__(self, points, dim=3):
        from scipy.spatial import cKDTree
        corners = points[:, :dim+1]
        support = corners
        if points.shape[1] > dim + 1:
            # Lagrange nodes alone can miss extrema. Quadratic Bézier
            # control points give a convex hull of the entire curved simplex.
            i, j = (EDGES if dim == 3 else EDGES[:3]).T
            mid = 2*points[:, dim+1:] - .5*(corners[:, i]+corners[:, j])
            support = np.concatenate((corners, mid), axis=1)
        self.lo, self.hi = support.min(axis=1), support.max(axis=1)
        center = (self.lo+self.hi)/2
        radii = .5 * (self.hi-self.lo).max(axis=1)
        self.pad = max(2.e-10, _EPS*radii.max())
        bands = np.frexp(radii)[1]
        self.trees = []
        for band in np.unique(bands):
            ids = np.flatnonzero(bands == band)
            self.trees.append((ids, cKDTree(center[ids]), radii[ids].max()))

    def candidates(self, xyz, margin=0.):
        extra = self.pad + margin
        queries, cells = [], []
        for ids, tree, r in self.trees:
            neighbors = tree.query_ball_point(xyz, r+extra, p=np.inf)
            q = np.repeat(np.arange(len(xyz)), [len(v) for v in neighbors])
            if not len(q):
                continue
            k = ids[np.concatenate(neighbors).astype(int)]
            keep = ((xyz[q] >= self.lo[k]-extra) & (xyz[q] <= self.hi[k]+extra)).all(axis=1)
            queries.append(q[keep])
            cells.append(k[keep])
        if not queries:
            return np.empty(0, int), np.empty(0, int)
        return np.concatenate(queries), np.concatenate(cells)


class Locator:
    """Return all incident elements. Mesh and points are in millimetres."""

    def __init__(self, nodes, cells):
        self.nodes, self.cells = nodes, cells
        self.bounds = _Bounds(nodes[cells])
        self.faces = None

    def locate(self, xyz):
        q, k = self.bounds.candidates(xyz)
        if not len(q):
            return q, k, np.empty((0, 3))
        local, ok = _inverse(self.nodes[self.cells[k]], xyz[q])
        order = np.lexsort((k[ok], q[ok]))
        return q[ok][order], k[ok][order], local[ok][order]

    def surface(self, mesh, xyz, rays, distance):
        if self.faces is None:
            faces = mesh["triangles"]
            if self.cells.shape[1] == 10:
                faces = Facets(self.cells, len(mesh["points"])).six(faces)
            self.faces = faces, _Bounds(self.nodes[faces], 2)
        faces, bounds = self.faces
        mapped = np.full_like(xyz, np.nan)
        for start in range(0, len(xyz), 256):
            q, k = bounds.candidates(xyz[start:start+256], distance)
            if not len(q):
                continue
            q += start
            local, ok = _inverse(self.nodes[faces[k]], xyz[q], rays[q])
            ok &= np.abs(local[:, 2]) <= distance
            q, offset = q[ok], local[ok, 2]
            order = np.argsort(np.abs(offset))
            ids, first = np.unique(q[order], return_index=True)
            mapped[ids] = xyz[ids] + rays[ids] * offset[order[first], None]
        return mapped


def interpolate(points, displacement, local):
    """Interpolate displacement and tensor strain in the physical frame."""
    n, dn = _shape(local, points.shape[1] == 10)
    jac = (points - points[:, :1]).transpose(0, 2, 1) @ dn
    if np.any(np.linalg.det(jac) <= 0):
        raise ValueError("Invalid Jacobian at the evaluation point.")
    grad = (displacement - displacement[:, :1]).transpose(0, 2, 1) @ dn @ np.linalg.inv(jac)
    return np.einsum("ni,nij->nj", n, displacement), .5*(grad + grad.transpose(0, 2, 1))


def mapped_centroids(points):
    """Use solver reference centroids, and integrate the cubic TET10 determinant."""
    local = np.full((len(points), 3), .25)
    relative = points - points[:, :1]
    xy, jac = _geometry(relative, local)
    volumes = np.linalg.det(jac)/6.
    if points.shape[1] == 10:
        # Degree-three rule on a tetrahedron (weights normalized by 1/6).
        volumes *= -.8
        for pt in np.eye(4)[:, 1:]/3 + 1/6:
            _, jac = _geometry(relative, np.broadcast_to(pt, local.shape))
            volumes += .45 * np.linalg.det(jac)/6.
    if (volumes <= 0.).any():
        raise ValueError("Nonpositive volume in result.")
    return xy + points[:, 0], volumes
