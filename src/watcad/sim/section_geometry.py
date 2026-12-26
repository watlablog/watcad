"""Display-only sections. A plane (origin, normal) keeps the non-positive side."""
from __future__ import annotations

import numpy as np
import pyvista as pv
from vtkmodules.vtkCommonDataModel import vtkPlane, vtkPlaneCollection
from vtkmodules.vtkCommonExecutionModel import vtkAlgorithm
from vtkmodules.vtkFiltersCore import vtkClipPolyData, vtkCutter
from vtkmodules.vtkFiltersGeneral import vtkClipClosedSurface

from .facets import Facets, connectivity, subdivide


def _plane(plane, *, reverse=False):
    origin, normal = plane
    out = vtkPlane()
    out.SetOrigin(origin)
    out.SetNormal(-np.asarray(normal) if reverse else normal)
    return out


def _distance(points, plane):
    origin, normal = plane
    return (points - origin) @ normal


def clip(surface: pv.PolyData, plane) -> pv.PolyData:
    """Clip an exterior or its lines, preserving cell IDs and interpolating point data."""
    if plane is None or not surface.n_cells or _distance(surface.points, plane).max() <= 0:
        return surface
    cutter = vtkClipPolyData()
    cutter.SetInputData(surface)
    cutter.SetClipFunction(_plane(plane))
    cutter.InsideOutOn()
    cutter.SetOutputPointsPrecision(vtkAlgorithm.DOUBLE_PRECISION)
    cutter.Update()
    return pv.wrap(cutter.GetOutput())


def cad_cap(surface: pv.PolyData, plane) -> pv.PolyData:
    """Fill material on the cut plane, leaving holes and cavities open.

    Keep this actor separate from the clipped CAD surface. A new cap has
    no design face identity and cannot be used as a load or support.
    """
    if plane is None or not surface.n_cells:
        return pv.PolyData()
    signed = _distance(surface.points, plane)
    if signed.min() >= 0 or signed.max() <= 0:
        return pv.PolyData()
    planes = vtkPlaneCollection()
    # vtkClipClosedSurface retains the positive half-space.
    planes.AddItem(_plane(plane, reverse=True))
    cutter = vtkClipClosedSurface()
    source = surface.clean()
    cutter.SetInputData(source)
    cutter.SetClippingPlanes(planes)
    cutter.GenerateClipFaceOutputOn()
    cutter.SetTolerance(max(surface.length * 1e-10, 1e-12))
    cutter.Update()
    cap = pv.wrap(cutter.GetClipFaceOutput())
    openings = pv.wrap(cutter.GetOutput()).n_open_edges
    if openings and source.is_all_triangles:
        # With several aligned holes VTK may miss triangles between loops.
        # Start the contours in spatial order and check the closed result
        # before accepting the alternate triangulation.
        order = np.argsort(-source.cell_centers().points.sum(axis=1), kind="stable")
        candidate = pv.PolyData.from_regular_faces(source.points, source.regular_faces[order])
        # The next Update reuses the cutter's output object.
        cap = cap.copy(deep=False)
        cutter.SetInputData(candidate)
        cutter.Update()
        if pv.wrap(cutter.GetOutput()).n_open_edges < openings:
            cap = pv.wrap(cutter.GetClipFaceOutput())
    # VTK leaves all the original CAD points in this output. Remove the
    # unreferenced points so Fit All sees only the visible geometry.
    return cap.clean(point_merging=False) if cap.n_cells else pv.PolyData()


class MeshSection:
    """Index tetrahedron neighbours once, then expose whole retained tetrahedra."""

    def __init__(self, mesh):
        self.points = mesh["points"]
        self.wire = self.facets = None
        if "tetra10" in mesh:
            p2, xyz = mesh["tetra10"], mesh["nodes"]
            # Preserve one polygon per exterior facet on straight-sided
            # meshes. Only a non-affine face needs display subdivision.
            mids = p2[:, 4:]
            pairs = p2[:, [[0, 1], [1, 2], [2, 0], [0, 3], [1, 3], [2, 3]]]
            if not np.allclose(xyz[mids], self.points[pairs].mean(axis=2), rtol=1.e-12, atol=1.e-10):
                self.facets = Facets(p2, len(self.points))
                self.points = xyz
        tets = mesh["tets"]
        self.centers = self.points[tets].mean(axis=1)
        # Same outward winding as meshing._boundary. Matching by vertex IDs
        # also works when two separate solids touch at the same coordinates.
        facets = tets[:, [[1, 2, 3], [0, 3, 2], [0, 1, 3], [0, 2, 1]]].reshape(-1, 3)
        keys = np.sort(facets)
        order = np.lexsort(keys.T)
        adjacent = np.all(keys[order[1:]] == keys[order[:-1]], axis=1)
        first = order[:-1][adjacent]
        second = order[1:][adjacent]
        self.interior = facets[first]
        self.left, self.right = first // 4, second // 4

        external = order[~(np.r_[False, adjacent] | np.r_[adjacent, False])]
        boundary_keys = np.sort(mesh["triangles"])
        indices = np.lexsort(boundary_keys.T)
        if np.any(adjacent[:-1] & adjacent[1:]) or not np.array_equal(keys[external], boundary_keys[indices]):
            raise ValueError("The mesh boundary does not match the tetrahedra.")
        # Retain the boundary numbering with the parent's outward winding.
        self.owners = np.empty(len(indices), dtype=np.int64)
        self.owners[indices] = external // 4
        self.boundary = np.empty_like(boundary_keys)
        self.boundary[indices] = facets[external]

    def surface(self, plane) -> pv.PolyData:
        """Mark newly exposed internal faces with boundary = -1."""
        if plane is None:
            triangles, elements = self.boundary, self.owners
            boundary = np.arange(len(triangles))
        else:
            keep = _distance(self.centers, plane) <= 0
            outside = np.flatnonzero(keep[self.owners])
            exposed = keep[self.left] != keep[self.right]
            left, right = self.left[exposed], self.right[exposed]
            inner = self.interior[exposed]
            # Reverse faces where the second owning tetrahedron is retained.
            inner[keep[right]] = inner[keep[right], ::-1]
            triangles = np.vstack((self.boundary[outside], inner))
            elements = np.r_[self.owners[outside], np.where(keep[left], left, right)]
            boundary = np.r_[outside, np.full(len(inner), -1, dtype=np.int64)]
        self.wire = None
        if self.facets and len(triangles):
            six = self.facets.six(triangles)
            nodes, local = np.unique(six.ravel(), return_inverse=True)
            local = local.reshape(-1, 6)
            outline = local[:, [[0, 3], [3, 1], [1, 4], [4, 2], [2, 5], [5, 0]]].reshape(-1, 2)
            outline = np.unique(np.sort(outline), axis=0)
            self.wire = pv.PolyData(self.points[nodes], lines=pv.CellArray.from_regular_cells(outline))
            local = subdivide(local)
            boundary, elements = np.repeat(boundary, 4), np.repeat(elements, 4)
        else:
            nodes, local = np.unique(triangles.ravel(), return_inverse=True)
        surface = pv.PolyData.from_regular_faces(self.points[nodes], local.reshape(-1, 3))
        surface.point_data["node"] = nodes
        surface.cell_data["boundary"] = boundary
        surface.cell_data["element"] = elements
        return surface


def _parent_wire(surface):
    """Discard internal edges of the P2 display subdivision within each element."""
    triangles = surface.regular_faces
    edges = np.sort(triangles[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2))
    owners = np.repeat(surface.cell_data["element"], 3)
    # A segment used twice by one parent is a rendering diagonal. A shared
    # element boundary occurs once in each parent and is drawn only once.
    tagged, counts = np.unique(np.column_stack((owners, edges)), axis=0, return_counts=True)
    outlines = np.unique(tagged[counts == 1, 1:], axis=0)
    return pv.PolyData(surface.points, lines=pv.CellArray.from_regular_cells(outlines))


def cut_result(arrays, scale, plane, field, *, material=None) -> tuple[pv.PolyData, pv.PolyData]:
    """Slice deformed linear or quadratic tetrahedra with the exterior's field convention."""
    if plane is None:
        return pv.PolyData(), pv.PolyData()
    xyz = arrays["nodes"] + scale * arrays["displacement_mm"]
    tets = connectivity(arrays)
    signed = _distance(xyz, plane)
    if signed.min() >= 0 or signed.max() <= 0:
        return pv.PolyData(), pv.PolyData()
    # Include a coincident facet from the kept element only. Limit the
    # expensive P2 subdivision to tetrahedra intersecting the plane.
    distances = signed[tets]
    parents = np.flatnonzero((distances.min(axis=1) < 0) & (distances.max(axis=1) >= 0))
    if not len(parents):
        return pv.PolyData(), pv.PolyData()
    kind = pv.CellType.QUADRATIC_TETRA if tets.shape[1] == 10 else pv.CellType.TETRA
    volume = pv.UnstructuredGrid({kind: tets[parents]}, xyz)
    volume.cell_data["element"] = parents
    if material is not None:
        volume.point_data["material"] = material
    values, association = field
    if association == "node":
        # vtkCutter interpolates on the same midside-node subdivision as
        # the quadratic exterior in viewer._surface.
        volume.point_data["field"] = values
    else:
        # Preserve discontinuities between separate centroid stresses.
        volume.cell_data["field"] = values[parents]
    cutter = vtkCutter()
    cutter.SetInputData(volume)
    cutter.SetCutFunction(_plane(plane))
    cutter.SetOutputPointsPrecision(vtkAlgorithm.DOUBLE_PRECISION)
    cutter.Update()
    surface = pv.wrap(cutter.GetOutput())
    if not surface.n_cells:
        return surface, pv.PolyData()
    surface.set_active_scalars("field")
    return surface, _parent_wire(surface)
