"""Corner faces and mid-edge connectivity shared by PyVista and headless plots."""
import numpy as np


def connectivity(arrays):
    return arrays["tetra10"] if "tetra10" in arrays else arrays["tetra4"]


class Facets:
    """Map any oriented triangle to P2 nodes without matching floating coordinates."""

    def __init__(self, cells, corners):
        self.width = corners
        edges = cells[:, [[0, 1], [1, 2], [2, 0], [0, 3], [1, 3], [2, 3]]]
        self.codes, first = np.unique(self._keys(edges).ravel(), return_index=True)
        self.mids = cells[:, 4:].ravel()[first]

    def _keys(self, pairs):
        pairs = pairs.astype(np.int64, copy=False)
        return pairs.min(axis=-1) * self.width + pairs.max(axis=-1)

    def six(self, tri):
        lookup = self._keys(tri[:, [[0, 1], [1, 2], [2, 0]]])
        indices = np.searchsorted(self.codes, lookup)
        if np.any(indices >= len(self.codes)) or not np.array_equal(self.codes[indices], lookup):
            raise ValueError("The tetrahedra and the displayed boundary have different edges.")
        return np.column_stack((tri, self.mids[indices]))


def subdivide(six):
    return six[:, [[0, 3, 5], [3, 1, 4], [5, 4, 2], [3, 4, 5]]].reshape(-1, 3)


def surface_areas(corners, shifts=None):
    """Area per triangular facet, with optional 01, 12, 20 midside offsets."""
    a, b, c = corners.transpose(1, 0, 2)
    area = .5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    if shifts is None:
        return area
    curved = np.any(np.abs(shifts) > 1.e-13, axis=(1, 2))
    if not np.any(curved):
        return area
    from skfem.quadrature import get_quadrature_tri
    x, weights = get_quadrature_tri(5)
    basis = (corners[curved, 1:] - corners[curved, :1]).transpose(0, 2, 1)
    offset = shifts[curved].transpose(0, 2, 1)
    i, j = np.array([[0, 1], [1, 2], [2, 0]]).T
    grad = np.vstack((-np.ones(2), np.eye(2)))
    area[curved] = 0.
    for p, weight in zip(np.column_stack((1 - x.sum(axis=0), x.T)), weights, strict=True):
        jac = basis + offset @ (4 * (p[i, None]*grad[j] + p[j, None]*grad[i]))
        area[curved] += weight * np.linalg.norm(np.cross(jac[:, :, 0], jac[:, :, 1]), axis=1)
    return area


def boundary(mesh, cells):
    """Map the CAD boundary to parent stresses, curved outlines and plotting facets."""
    tri = mesh["triangles"]
    facets = cells[:, [[1, 2, 3], [0, 3, 2], [0, 1, 3], [0, 2, 1]]].reshape(-1, 3)
    keys, indices, counts = np.unique(np.sort(facets), axis=0, return_index=True, return_counts=True)
    order = np.lexsort(np.sort(tri).T[::-1])
    if not np.array_equal(keys[counts == 1], np.sort(tri)[order]):
        raise ValueError("Missing parent cell on the analysis boundary.")
    parents = np.empty(len(tri), dtype=int)
    parents[order] = indices[counts == 1] // 4
    if cells.shape[1] == 4:
        return parents, tri, tri
    six = Facets(cells, len(mesh["points"])).six(tri)
    return parents, six[:, [0, 3, 1, 4, 2, 5]], subdivide(six)
