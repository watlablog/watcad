"""Workbench render layers for the solved field and its undeformed reference."""

from dataclasses import replace

import numpy as np
import pyvista as pv

from ..viewdata import DisplayData
from ..viewport import _edge_mesh
from .section_geometry import cad_cap, clip, cut_result
from .viewer import ResultPlot
from .elements import EDGES
from .facets import connectivity


class CADShape:
    """Use the same tessellation, face mapping and BRep outlines as Setup."""

    def __init__(self, part):
        data = DisplayData.from_snapshot(part.snapshot["bodies"][0])
        indices = np.array([f.index for f in part.faces])[data.face_ids]
        self.data = replace(data, face_ids=indices)
        self.surface = pv.PolyData.from_regular_faces(data.points, data.triangles)
        self.surface.cell_data["face_id"] = indices
        self.surface.cell_data["Normals"] = data.normals
        self.surface.GetCellData().SetActiveNormals("Normals")
        self.outline = _edge_mesh(data.edges)


def lines(view, data, color, width=1.):
    actor = view.add_mesh(data, color=color, line_width=width, lighting=False,
                          pickable=False, reset_camera=False, render=False)
    actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
    actor.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -2)
    return actor


def perimeter(cap):
    return cap.extract_feature_edges(boundary_edges=True, feature_edges=False,
                                     manifold_edges=False, non_manifold_edges=False)


def material_coordinates(arrays):
    """A continuous P1 coordinate field on the renderer's P2 subdivision.

    vtkClipPolyData and vtkCutter interpolate it even at newly-created section
    vertices. Elevate the picked material point back to the actual P2 element
    before sampling. This also works at very large display deformation scales.
    """
    linear = arrays["nodes"]
    if "tetra10" in arrays:
        linear = linear.copy()
        ids = arrays["tetra10"]
        linear[ids[:, 4:]] = linear[ids[:, EDGES]].mean(axis=2)
    return linear


def material_point(arrays, dataset, cell_id, pcoords):
    """Recover a material location from a vtkCellPicker hit on skin or section."""
    cell = dataset.GetCell(cell_id)
    weights = [0.] * cell.GetNumberOfPoints()
    cell.InterpolateFunctions(pcoords, weights)
    pt_ids = [cell.GetPointId(i) for i in range(len(weights))]
    xyz = np.asarray(weights) @ dataset.point_data["material"][pt_ids]
    if "tetra10" not in arrays:
        return xyz
    cell = connectivity(arrays)[dataset.cell_data["element"][cell_id]]
    nodes = arrays["nodes"][cell]
    rst = np.linalg.solve((nodes[1:4] - nodes[0]).T, xyz - nodes[0])
    bary = np.r_[1. - rst.sum(), rst]
    return np.r_[bary*(2*bary-1), 4*bary[EDGES].prod(axis=1)] @ nodes


class WorkbenchPlot(ResultPlot):
    """Keep the full exterior as the source, including when the section is empty."""

    def __init__(self, view, result, fields, cad):
        super().__init__(view, result, fields)
        self.result = result
        self.material = material_coordinates(result.arrays)
        self.surface.point_data["material"] = self.material[self.surface["node"]]
        self.cad = cad
        self.reference_wire = self.original.mapper.dataset
        self.reference_surface = self.surface.copy()
        self.reference_surface.clear_data()
        self.reference_edges = None
        self.reference_actors = []
        self.cap = self.cap_edges = None
        self._reference_key = self._field_key = None

    def clear(self):
        self._remove_cap()
        if self.reference_actors:
            self.view.remove_actor(self.reference_actors, reset_camera=False, render=False)
        super().clear()

    def _remove_cap(self):
        for actor in (self.cap, self.cap_edges):
            if actor is not None:
                self.view.remove_actor(actor, reset_camera=False, render=False)
        self.cap = self.cap_edges = None

    def plot(self, title, limits=None):
        self.title = title
        self._field_key = None
        return super().plot(title, limits)

    def _section(self, plane, scale):
        self._remove_cap()
        self.surface.points = self.xyz + scale * self.delta
        self.wire.points = self.surface.points
        self.contour.mapper.dataset = clip(self.surface, plane)
        # Materialize the active-scalar filter before the picker sees the new surface.
        self.contour.mapper.Update()
        self.edges.mapper.dataset = clip(self.wire, plane)
        self.view.surface_picker.InitializePickList()
        self.view.surface_picker.AddPickList(self.contour)
        if plane is None:
            return
        field = self.fields[self.title]
        cap, edges = cut_result(self.result.arrays, scale, plane, field, material=self.material)
        if cap.n_cells:
            self.cap = self.view.add_mesh(
                cap, scalars="field", preference="cell" if field[1] == "element" else "point",
                cmap=self.contour.mapper.lookup_table, clim=self.contour.mapper.scalar_range,
                lighting=False, show_scalar_bar=False, reset_camera=False, render=False)
            self.cap.mapper.Update()
            self.view.surface_picker.AddPickList(self.cap)
        if edges.n_cells:
            self.cap_edges = lines(self.view, edges, "#152838")

    def _reference(self, plane, mesh):
        if self.reference_actors:
            self.view.remove_actor(self.reference_actors, reset_camera=False, render=False)
            self.reference_actors.clear()
        # In mesh mode use the actual undeformed FE skin: meshes on curved
        # parts can deviate from the CAD tessellation between corner nodes.
        if self.cad is not None and not mesh:
            source, outline = self.cad.surface, self.cad.outline
        else:
            source = self.reference_surface
            if not mesh and self.reference_edges is None:
                self.reference_edges = source.extract_feature_edges(feature_angle=30.)
            outline = self.reference_edges
        self.original.mapper.dataset = clip(self.reference_wire, plane)
        if self.cad is not None and not mesh:
            cap = cad_cap(source, plane)
        else:
            cap, wire = cut_result(self.result.arrays, 0., plane, self.fields[self.title])
        for data in (clip(source, plane), cap):
            if data.n_cells:
                actor = self.view.add_mesh(data, color="#dae1e6", ambient=.5, diffuse=.5,
                                           pickable=False, render=False, reset_camera=False)
                # At zero displacement (especially on a fixed plane), the
                # opaque field should win the depth test over its reference.
                actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
                actor.mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(1, 2)
                self.reference_actors.append(actor)
        if not mesh:
            edge = clip(outline, plane)
            if edge.n_cells:
                self.reference_actors.append(lines(self.view, edge, "#edf1f4", 1.7))
        if cap.n_cells:
            rim = perimeter(cap)
            if rim.n_cells:
                self.reference_actors.append(lines(self.view, rim, "#edf1f4", 1.7))
            if mesh and wire.n_cells:
                self.reference_actors.append(lines(self.view, wire, "#edf1f4"))

    def redraw(self, scale, reference, edges, *, plane=None, transparency=75):
        # Opacity and wire toggles should not repeatedly slice the solution.
        coords = None if plane is None else tuple(np.concatenate(plane))
        if self._field_key != (coords, scale):
            self._section(plane, scale)
            self._field_key = (coords, scale)
        self.edges.visibility = edges
        if self.cap_edges is not None:
            self.cap_edges.visibility = edges
        if reference and self._reference_key != (coords, edges):
            self._reference(plane, edges)
            self._reference_key = (coords, edges)
        opacity = 1. - transparency / 100.
        for actor in self.reference_actors:
            actor.visibility = reference
            actor.prop.opacity = min(1., opacity * 2.5) if actor.mapper.dataset.n_lines else opacity
        self.original.visibility = reference and edges
        self.original.prop.opacity = min(1., opacity * 2.)
        self.view.redraw()
