"""Temporary mesh support selection on CAD topology and element quality overlays."""

import numpy as np
import pyvista as pv
from vtkmodules.vtkRenderingCore import vtkCellPicker

from ..viewport import _edge_mesh
from .scene_plot import lines
from .section_geometry import clip


class MeshTargets:
    def __init__(self, scene):
        self.scene = scene
        self.editor = None
        self.targets = []
        self.hover = None
        self.actors = []
        self.edge_picker = vtkCellPicker()
        self.edge_picker.PickFromListOn()

    def setup(self, edges):
        self.edge_picker.InitializePickList()
        if edges:
            self.edge_picker.AddPickList(edges)
        self.hover = None
        self.paint()

    def clear(self):
        self.edge_picker.InitializePickList()
        self._remove()
        self.targets = []
        self.hover = None

    def _remove(self):
        if self.actors:
            self.scene.view.remove_actor(self.actors, render=False, reset_camera=False)
            self.actors.clear()

    def show(self, targets):
        self.targets = targets
        self.hover = None
        self.paint()

    def paint(self):
        scene, view = self.scene, self.scene.view
        self._remove()
        if not scene.data:
            return
        faces = []
        for items, color in [([self.hover] if self.hover else [], "#05d4de"),
                             (self.targets, "#ffae3c")]:
            edges, points = [], []
            for kind, index in items:
                if kind == "face":
                    if items is self.targets:
                        faces.append(index)
                elif kind == "body" and items is self.targets:
                    faces.extend(f.index for f in scene.doc.part.faces)
                elif kind == "edge":
                    edges.append(scene.data.edges[index])
                elif kind == "point":
                    p = np.array(scene.doc.part.snapshot["mesh"]["corner_points"][index])
                    if scene.plane is None or (p - scene.plane[0]) @ scene.plane[1] <= 0:
                        points.append(p)
            if edges:
                clipped = clip(_edge_mesh(edges), scene.plane)
                if clipped.n_cells:
                    self.actors.append(lines(view, clipped, color, 5))
            if points:
                self.actors.append(view.add_mesh(
                    np.asarray(points), style="points", point_size=14, lighting=False, color=color,
                    render_points_as_spheres=True, pickable=False, reset_camera=False, render=False))
        if self.targets or self.editor:
            scene.selected = faces
            scene.hovered = self.hover[1] if self.hover and self.hover[0] in ("face", "body") else None
            scene._paint(render=False)
        view.redraw()

    def _visible(self, point):
        view = self.scene.view
        hit = view.pick_surface(*view.qt_position(point))
        return hit is None or np.dot(point - hit[1], view.camera.direction) <= .05

    def pick(self, x, y):
        scene, view = self.scene, self.scene.view
        kind = self.editor.pick_kind
        if kind in ("face", "body"):
            index = scene._pick(x, y)
            if index is not None:
                return kind, index
        elif kind == "edge":
            p = self.edge_picker
            p.SetTolerance(7 / max(1, np.hypot(view.interactor.width(), view.interactor.height())))
            if p.Pick(*view._display_xy(x, y), 0., view.renderer) and self._visible(p.GetPickPosition()):
                return kind, int(p.GetDataSet().GetCellData().GetArray("cad_edge").GetTuple1(p.GetCellId()))
        elif kind == "point":
            snapshot = scene.doc.part.snapshot
            pts = np.asarray(snapshot["mesh"]["corner_points"])
            if not len(pts):
                return None
            delta = view.qt_positions(pts) - (x, y)
            distance = np.linalg.norm(delta, axis=1)
            keep = (distance <= 9.) & (np.array(snapshot["point_body_ids"]) == 0)
            if getattr(self.editor, "kind", "") == "vertex_displacement":
                keep &= np.array([source[0] == "point" and key is not None for source, key in
                                  zip(snapshot["point_sources"], snapshot["topology_keys"]["point"])])
            if scene.plane is not None:
                keep &= (pts - scene.plane[0]) @ scene.plane[1] <= 0
            for i in np.argsort(np.where(keep, distance, np.inf))[:np.count_nonzero(keep)]:
                if self._visible(pts[i]):
                    return kind, int(i)
        return None

    def move(self, hit):
        if hit != self.hover:
            self.hover = hit
            self.paint()


def quality_overlay(scene):
    """Show even interior elements; keep the Mesh view's whole-element cut."""
    ids = scene.highlighted_cells
    if ids is None or not len(ids):
        return
    if scene.plane is not None:
        origin, normal = scene.plane
        ids = ids[(scene.mesh_section.centers[ids] - origin) @ normal <= 0]
    if len(ids):
        scene.actor.GetProperty().SetOpacity(.16)
        mesh = scene.current_mesh
        quadratic = "tetra10" in mesh
        cells = mesh["tetra10" if quadratic else "tets"][ids]
        nodes, local = np.unique(cells, return_inverse=True)
        cell = pv.CellType.QUADRATIC_TETRA if quadratic else pv.CellType.TETRA
        points = mesh["nodes" if quadratic else "points"][nodes]
        grid = pv.UnstructuredGrid({cell: local.reshape(cells.shape)}, points)
        scene.actors.append(scene.view.add_mesh(
            grid, show_edges=True, color="#ff5b42", edge_color="#831d0f", lighting=False,
            reset_camera=False, pickable=False, render=False))
