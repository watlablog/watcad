"""Part-local actors for wire geometry and trimmed sheets, independent of solids."""
import numpy as np
import pyvista as pv
from vtkmodules.vtkRenderingCore import vtkCellPicker, vtkRenderer

from .cadview import to_world
from .geohistory import ancestors, group_body, CURVES, SURFACES
from .sketchcanvas import HOVER, SELECTED
from .viewport import _edge_mesh


def properties(doc, values, key, overrides):
    kind, i = key
    shape = values.get(i, {}).get("kind")
    color = {"Point": "#fff2ac", "Plane": "#b6d8ef"}.get(shape, "#a7d8f9" if shape in SURFACES else "#b8f3fd")
    result = dict(color=color, transparency=35 if shape in SURFACES else 0)
    for parent in reversed(list(ancestors(doc, kind, i))):
        result.update(overrides.get(("group", parent), {}))
    result.update(overrides.get(key, {}))
    return result


def visible(doc, key, hidden, hidden_bodies=()):
    kind, i = key
    return (i not in hidden and hidden.isdisjoint(ancestors(doc, kind, i))
            and (not hidden_bodies or group_body(doc, kind, i) not in hidden_bodies))


class GeometryLayer:
    """The wire layer has a fresh depth buffer. Sheets share solid depth."""
    def __init__(self, view):
        self.view = view
        self.wire = vtkRenderer()
        self.wire.SetLayer(1)
        self.wire.SetActiveCamera(view.camera)
        self.wire.PreserveColorBufferOn()
        self.wire.PreserveDepthBufferOff()
        self.wire.InteractiveOff()
        self.wire.DrawOff()
        view.render_window.AddRenderer(self.wire)
        self.actors = {}
        self.values = {}
        self.selected = set()
        self.hovered = None
        self.document = None
        self.styles = {}
        self.hidden = set()
        self.hidden_bodies = set()
        self.excluded = set()
        view.render_style_changed.connect(lambda *_: self.paint())

    def clear(self):
        self.wire.RemoveAllViewProps()
        self.wire.DrawOff()
        for actors in self.actors.values():
            for actor in actors:
                self.view.renderer.RemoveActor(actor)
        self.actors.clear()
        self.values = {}
        self.selected.clear()
        self.hovered = None
        self.excluded.clear()

    def show(self, document, snapshot):
        self.clear()
        self.document = document
        self.values = snapshot.get("geometries", {})
        self.styles = document.appearance
        known = {g["id"] for g in document.geometry_features}
        for i, g in self.values.items():
            if i not in known or not visible(document, ("geometry", i), self.hidden, self.hidden_bodies):
                continue
            kind = g["kind"]
            if kind == "Plane":
                corners = to_world(g["frame"], [[-12,-12], [12,-12], [12,12], [-12,12]])
                meshes = [pv.PolyData(corners, np.array([4, 0, 1, 2, 3])),
                          _edge_mesh([np.vstack([corners, corners[0]])])]
            elif kind == "Point":
                point = np.asarray(g["point"], float)
                meshes = [pv.PolyData(point[None, :]),
                          _edge_mesh([np.array([point-d, point+d]) for d in np.eye(3)*.65])]
            elif kind in CURVES:
                meshes = [_edge_mesh([np.asarray(g["points"], float)])]
            else:
                data = g["mesh"]
                cells = np.asarray(data["triangles"], dtype=np.int64)
                mesh = pv.PolyData(np.asarray(data["points"], float),
                                   np.column_stack((np.full(len(cells), 3), cells)).ravel())
                meshes = [mesh]
                if g["edges"]:
                    meshes.append(_edge_mesh([np.asarray(e, float) for e in g["edges"]]))
            actors = self.actors[i] = []
            for j, mesh in enumerate(meshes):
                actor = pv.Actor(mapper=pv.DataSetMapper(mesh))
                actor.mapper.ScalarVisibilityOff()
                actor.prop.lighting = kind in SURFACES and j == 0
                actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
                actor.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -3)
                if kind in SURFACES:
                    actor.mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-1, -1)
                    self.view.renderer.AddActor(actor)
                else:
                    self.wire.AddActor(actor)
                    self.wire.DrawOn()
                actors.append(actor)
        self.paint()

    def highlight(self, ids):
        selected = set(ids)
        if selected == self.selected:
            return
        self.selected = selected
        self.paint()
        self.view.render()

    def hover(self, ident):
        self.hovered = ident
        self.paint()

    def paint(self, styles=None):
        if styles is not None:
            self.styles = styles
        for i, actors in self.actors.items():
            kind = self.values[i]["kind"]
            style = properties(self.document, self.values, ("geometry", i), self.styles)
            color = SELECTED if i in self.selected else HOVER if self.hovered == i else None
            for j, actor in enumerate(actors):
                sheet = kind in SURFACES
                opacity = 1 - style["transparency"]/100
                if j == 0 and kind == "Plane":
                    opacity *= .21 if color else .09
                if sheet and j == 1:
                    actor.visibility = bool(color or self.view.render_style != "shading")
                prop = actor.prop
                prop.color = color or ("#254e65" if sheet and j == 1 else style["color"])
                prop.opacity = (0 if sheet and j == 0 and self.view.render_style == "wireframe"
                                else max(.55, opacity) if color and kind != "Plane" else opacity)
                prop.line_width = 4 if color else 1.4 if sheet or kind == "Plane" else 2.4
                prop.point_size = 13 if color else 9

    def bounds(self, fallback, include):
        boxes = [a[0].bounds for a in self.actors.values()]
        if not boxes:
            return fallback
        if include:
            boxes.append(fallback)
        data = np.asarray(boxes)
        a, b = data[:, ::2].min(0), data[:, 1::2].max(0)
        if max(b-a) < 1e-5:
            a, b = a-10, b+10
        return tuple(np.column_stack((a, b)).ravel())

    def pick(self, x, y, mode="all"):
        if not self.actors or min(self.view.render_window.GetSize()) <= 0:
            return None
        cursor, view = np.array([x, y]), self.view
        points, paths, planes, sheets = [], [], {}, {}
        for i, actors in self.actors.items():
            if i in self.excluded:
                continue
            g = self.values[i]
            kind = g["kind"]
            if kind == "Point" and mode in ("all", "point"):
                delta = np.linalg.norm(np.subtract(view.qt_position(g["point"]), cursor))
                if delta < 8:
                    points.append((delta, i, g["point"]))
            elif kind in CURVES and mode in ("all", "edge"):
                path = np.asarray(g["points"])
                pts = view.qt_positions(path)
                vectors = np.diff(pts, axis=0)
                t = np.clip(np.sum((cursor-pts[:-1])*vectors, axis=1) /
                            np.maximum(1e-20, np.sum(vectors**2, axis=1)), 0, 1)
                dist = np.linalg.norm(pts[:-1]+vectors*t[:, None]-cursor, axis=1)
                j = np.argmin(dist)
                if dist[j] <= 6:
                    paths.append((dist[j], i, (path[j]+(path[j+1]-path[j])*t[j]).tolist()))
            elif mode in ("all", "face"):
                if kind == "Plane":
                    planes[i] = actors[0]
                elif kind in SURFACES:
                    sheets[i] = actors[0]
        if points or paths:
            return min(points or paths)[1:]
        for choices, renderer in ((planes, self.wire), (sheets, view.renderer)):
            if not choices:
                continue
            if choices is sheets and view.render_style == "wireframe" and mode == "all":
                continue
            picker = vtkCellPicker()
            picker.SetTolerance(.001)
            picker.PickFromListOn()
            for actor in choices.values():
                picker.AddPickList(actor)
            if picker.Pick(*view._display_xy(x, y), 0, renderer):
                pos = list(picker.GetPickPosition())
                if choices is sheets and view.render_style != "wireframe":
                    hit = view.pick_surface(x, y)
                    if hit and np.dot(np.subtract(pos, hit[1]), view.camera.direction) > 1e-5:
                        continue
                i = next(i for i, a in choices.items() if a == picker.GetActor())
                self.last_face = None
                if choices is sheets:
                    self.last_face = self.values[i]["mesh"]["triangle_face_ids"][picker.GetCellId()]
                return i, pos
        return None
