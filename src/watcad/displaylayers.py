"""Drawing layers for a viewport. Pickers always use the complete CAD mesh."""

import numpy as np
import pyvista as pv
from vtkmodules.vtkRenderingCore import vtkActor2D, vtkCoordinate, vtkPolyDataMapper2D

from .graphics import rgba, style


def set_cell_colors(actor, colors):
    """Set per-cell colors without a lookup table or a global actor opacity."""
    mapper = actor.mapper
    mapper.dataset.cell_data["colors"] = colors
    mapper.SetColorModeToDirectScalars()
    mapper.SetScalarModeToUseCellFieldData()
    mapper.SelectColorArray("colors")
    mapper.ScalarVisibilityOn()


def edge_face_colors(snapshot, faces, properties):
    """Blend with the local adjacent faces, even on a multicolored part."""
    owners = snapshot["edge_body_ids"]
    by_body = {owner: rgba(style(properties, ("face", owner)))[:3] for owner in set(owners)}
    if not any(k[0] == "face" and "color" in v for k, v in properties.items()):
        return np.asarray([by_body[owner] for owner in owners], dtype=np.uint8)
    mapping = {(f["body_id"], f["feature"], f["role"]): color[:3]
               for f, color, key in zip(snapshot["faces"], faces, snapshot["topology_keys"]["face"],
                                        strict=True) if key}
    result = []
    for owner, boundary in zip(owners, snapshot["boundary_refs"], strict=True):
        # Periodic seams have no adjacent face pair. Never borrow the color
        # of an arbitrary first face of that body.
        colors = [mapping[owner, *ref] for ref in boundary["faces"]
                  if (owner, *ref) in mapping] if boundary else []
        result.append(np.mean(colors, axis=0) if colors else by_body[owner])
    return np.asarray(result, dtype=np.uint8).reshape(-1, 3)


def styled_edges(style, data, base, face_colors):
    """Return the drawing colors; never modify the document's edge overrides."""
    if style not in ("soft", "half", "sharp"):
        return base
    colors = base.copy()
    smooth = data.edge_tangent | data.edge_seam
    if style == "sharp":
        if colors.shape[1] == 3:
            colors = np.column_stack((colors, np.full(len(base), 255, np.uint8)))
        colors[smooth, 3] = 0
    else:
        rows = slice(None) if style == "soft" else smooth
        colors[rows, :3] = (colors[rows, :3].astype(float) + face_colors[rows]) * .5
    return colors


def overlay_actor(view, mesh, color, *, width=1, size=1):
    """Highlight an explicitly targeted hidden edge or vertex above the solid."""
    transform = vtkCoordinate()
    transform.SetCoordinateSystemToWorld()
    mapper = vtkPolyDataMapper2D()
    mapper.SetTransformCoordinate(transform)
    mapper.SetInputData(mesh)
    actor = vtkActor2D()
    actor.SetMapper(mapper)
    prop = actor.GetProperty()
    prop.SetColor(pv.Color(color).float_rgb)
    prop.SetLineWidth(width)
    prop.SetPointSize(size)
    view.add_actor(actor, pickable=False, reset_camera=False, render=False)
    return actor


def _mesh(data, mask):
    triangles = data.triangles[mask]
    cells = np.column_stack((np.full(len(triangles), 3), triangles))
    mesh = pv.PolyData(data.points, cells.ravel())
    mesh.cell_data["face_id"] = data.face_ids[mask]
    mesh.cell_data["Normals"] = data.normals[mask]
    mesh.GetCellData().SetActiveNormals("Normals")
    return mesh


class FaceLayers:
    """Disjoint opaque/translucent batches sharing the complete mesh's point IDs."""

    def __init__(self, view, data):
        self.view = view
        self.data = data
        self.surface = _mesh(data, slice(None))
        self.opaque = self._actor()
        self.translucent = self._actor()
        self.opaque_mask = self.translucent_mask = None
        self.outlines = []
        self._boundaries = {}

    def _actor(self):
        actor = pv.Actor(mapper=pv.DataSetMapper(self.surface))
        actor.prop.ambient = .35
        actor.prop.diffuse = .65
        actor.prop.specular = .15
        actor.prop.interpolation = "flat"
        actor.visibility = False
        self.view.add_actor(actor, reset_camera=False, pickable=False, render=False)
        return actor

    def _batch(self, actor, mask, previous, colors, visible):
        present = bool(mask.any())
        actor.visibility = visible and present
        if not present:
            return
        full = mask.all()
        if not np.array_equal(mask, previous):
            actor.mapper.dataset = self.surface if full else _mesh(self.data, mask)
        set_cell_colors(actor, colors if full else colors[mask])

    def paint(self, colors, wireframe):
        # A single RGBA actor sends *every* triangle through VTK's translucent
        # pass as soon as one alpha is below 255. Keep opaque depth writes.
        self.surface.cell_data["colors"] = colors
        alpha = colors[:, 3] if colors.shape[1] == 4 else np.full(len(colors), 255, np.uint8)
        opaque, translucent = alpha == 255, (alpha > 0) & (alpha < 255)
        self._batch(self.opaque, opaque, self.opaque_mask, colors, not wireframe)
        self._batch(self.translucent, translucent, self.translucent_mask, colors, not wireframe)
        self.opaque_mask, self.translucent_mask = opaque, translucent
        for actor in self.outlines:
            self.view.remove_actor(actor, reset_camera=False, render=False)
        self.outlines.clear()

    def _boundary(self, face):
        # Within one topological face each tessellation diagonal occurs twice.
        if face not in self._boundaries:
            triangles = self.data.triangles[self.data.face_ids == face]
            sides = triangles[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2)
            pairs, counts = np.unique(np.sort(sides, axis=1), axis=0, return_counts=True)
            self._boundaries[face] = pairs[counts == 1]
        return self._boundaries[face]

    def outline(self, mask, color, wireframe):
        if not wireframe:
            mask = mask & ~(self.opaque_mask | self.translucent_mask)
        if not mask.any():
            return
        ids = np.unique(self.data.face_ids[mask])
        pairs = np.vstack([self._boundary(f) for f in ids])
        if not len(pairs):
            return
        lines = np.column_stack((np.full(len(pairs), 2), pairs))
        mesh = pv.PolyData(self.data.points, lines=lines.ravel())
        actor = self.view.add_mesh(mesh, color=color, line_width=4, lighting=False,
                                   pickable=False, reset_camera=False, render=False)
        actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
        actor.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -4)
        self.outlines.append(actor)
