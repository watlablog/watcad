"""Part-local actors for wire geometry and trimmed sheets, independent of solids."""
import numpy as np
import pyvista as pv
from vtkmodules.vtkRenderingCore import vtkCellPicker, vtkRenderer

from .cadview import to_world
from .geohistory import ancestors, group_body, CURVES, SURFACES
from .sketchcanvas import HOVER, SELECTED
from .viewport import _edge_mesh


def _surface_mesh(data, face=None):
    cells = np.asarray(data["triangles"], dtype=np.int64)
    if face is not None:
        cells = cells[np.asarray(data["triangle_face_ids"]) == face]
    return pv.PolyData(np.asarray(data["points"], float),
                       np.column_stack((np.full(len(cells), 3), cells)).ravel())


def _pieces(value):
    if value["kind"] == "Composite":
        for part in value["parts"]:
            yield from _pieces(part)
    else:
        yield value


def _wire_mesh(value):
    curves, points = [], []
    for part in _pieces(value):
        if part["kind"] == "Point":
            points.append(part["point"])
        else:
            curves.append(part["points"])
    if not curves:
        return pv.PolyData(np.asarray(points, float))
    mesh = _edge_mesh(curves)
    if points:
        first = mesh.n_points
        mesh.points = np.vstack((mesh.points, points))
        mesh.verts = np.column_stack((np.ones(len(points), int), np.arange(first, mesh.n_points))).ravel()
    return mesh


def _near_path(view, cursor, points):
    path = np.asarray(points, float)
    if len(path) < 2:
        return
    pts = view.qt_positions(path)
    vectors = np.diff(pts, axis=0)
    t = np.clip(np.sum((cursor-pts[:-1])*vectors, axis=1) /
                np.maximum(1e-20, np.sum(vectors**2, axis=1)), 0, 1)
    dist = np.linalg.norm(pts[:-1]+vectors*t[:, None]-cursor, axis=1)
    j = np.argmin(dist)
    if dist[j] <= 6:
        return float(dist[j]), (path[j]+(path[j+1]-path[j])*t[j]).tolist()


def _pick_actor(view, renderer, actors, x, y):
    picker = vtkCellPicker()
    picker.SetTolerance(.001)
    picker.PickFromListOn()
    for actor in actors.values():
        picker.AddPickList(actor)
    if picker.Pick(*view._display_xy(x, y), 0, renderer):
        index = next(i for i, a in actors.items() if a == picker.GetActor())
        return index, list(picker.GetPickPosition()), picker.GetCellId()


def subpart_label(token, value=None):
    if not token:
        return ""
    if token[0] == "component":
        value = value or {}
        choices = value.get("candidates") or value.get("components", ())
        for i, part in enumerate(choices, 1):
            if part["key"] == token[1]:
                label = "Point" if part["kind"] == "Point" else "Contour"
                return f"{label} {i}"
        return "Component"
    name = token[0].title() + " " + str(token[1]+1)
    return name + (" · " + token[2].title() if len(token) == 3 else "")


def properties(doc, values, key, overrides):
    kind, i = key
    shape = values.get(i, {}).get("kind")
    color = {"Point": "#fff2ac", "Plane": "#b6d8ef"}.get(shape, "#f5deb3" if shape in SURFACES else "#b8f3fd")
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
        self.last_part = self.last_face = None
        self.overlays = {}
        self.results = []
        self.result_hover = None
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
        self.last_part = self.last_face = None
        for actor in self.overlays.values():
            self.view.renderer.RemoveActor(actor)
        self.overlays.clear()
        self.results.clear()
        self.result_hover = None

    def show(self, document, snapshot, *, selected=()):
        # Incremental previews share unchanged values with the confirmed
        # snapshot. Reuse their VTK meshes, but reset overlays and visibility.
        values = snapshot.get("geometries", {})
        reuse = {i: actors for i, actors in self.actors.items() if values.get(i) is self.values[i]}
        self.clear()
        self.document = document
        self.values = values
        self.selected.update(selected)
        self.styles = document.appearance
        known = {g["id"] for g in document.geometry_features}
        for i, g in self.values.items():
            if i not in known or not visible(document, ("geometry", i), self.hidden, self.hidden_bodies):
                continue
            kind = g["kind"]
            if i in reuse:
                self.actors[i] = reuse[i]
                renderer = self.view.renderer if kind in SURFACES else self.wire
                for actor in reuse[i]:
                    actor.visibility = True
                    renderer.AddActor(actor)
                if renderer is self.wire:
                    self.wire.DrawOn()
                continue
            if kind == "Plane":
                corners = to_world(g["frame"], [[-12,-12], [12,-12], [12,12], [-12,12]])
                meshes = [pv.PolyData(corners, np.array([4, 0, 1, 2, 3])),
                          _edge_mesh([np.vstack([corners, corners[0]])])]
            elif kind == "Point":
                point = np.asarray(g["point"], float)
                meshes = [pv.PolyData(point[None, :]),
                          _edge_mesh([np.array([point-d, point+d]) for d in np.eye(3)*.65])]
            elif kind in (*CURVES, "Composite"):
                meshes = [_wire_mesh(g)]
            else:
                meshes = [_surface_mesh(g["mesh"])]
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

    def _overlay(self, key, mesh, color, *, surface=False, opacity=1.):
        actor = pv.Actor(mapper=pv.DataSetMapper(mesh))
        actor.mapper.ScalarVisibilityOff()
        actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
        actor.mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-3, -3)
        actor.prop.color = color
        actor.prop.line_width = 4
        actor.prop.point_size = 12
        actor.prop.opacity = opacity
        actor.prop.lighting = surface
        self.overlays[key] = actor
        if surface:
            self.view.renderer.AddActor(actor)
        else:
            self.wire.AddActor(actor)
            self.wire.DrawOn()
        return actor

    def _accent(self, ident, token, key, color):
        g = self.values[ident]
        if token[0] == "edge":
            if token[1] >= len(g.get("edges", ())):
                return
            path = np.asarray(g["edges"][token[1]], float)
            if len(token) == 3:
                mesh = pv.PolyData(path[[0 if token[2] == "start" else -1]])
            else:
                mesh = _edge_mesh([path])
        elif token[0] == "face":
            if token[1] >= len(g.get("faces", ())):
                return
            mesh = _surface_mesh(g["mesh"], token[1])
        else:
            part = next((part for part in g.get("components", ()) if part["key"] == token[1]), None)
            if part is None:
                return
            mesh = _wire_mesh(part)
        self._overlay(key, mesh, color, surface=token[0] == "face")

    def _clear_overlay(self, key):
        if key in self.overlays:
            actor = self.overlays.pop(key)
            self.wire.RemoveActor(actor)
            self.view.renderer.RemoveActor(actor)

    def highlight(self, ids, parts=()):
        for key in list(self.overlays):
            if key[0] == "selected":
                self._clear_overlay(key)
        for index, token in parts:
            if index in self.actors:
                self._accent(index, token, ("selected", index, token), SELECTED)
        selected = set(ids)
        self.selected = selected
        self.paint()
        self.view.render()

    def hover(self, ident, token=None):
        self._clear_overlay(("hover",))
        self.hovered = ident if not token else None
        if token and ident in self.actors:
            self._accent(ident, token, ("hover",), HOVER)
        self.paint()

    def preview_results(self, ident, choices, hidden=()):
        """Show every candidate, including the discarded side of a split."""
        for i in (ident, *hidden):
            for actor in self.actors.get(i, ()):
                actor.visibility = False
        edges = {}
        cuts = {}
        for i, entry in enumerate(choices):
            sheet = "mesh" in entry
            if sheet:
                for path in entry["mesh"]["edges"]:
                    # A cut is the boundary shared by two pieces of one input.
                    # Face orientation can reverse the same edge's traversal.
                    a = np.round(path, 6)
                    key = (entry["source"], min(tuple(a.ravel()), tuple(a[::-1].ravel())))
                    if key in edges and edges[key] != i:
                        cuts[key] = path
                    edges[key] = i
            mesh = _surface_mesh(entry["mesh"]) if sheet else _wire_mesh(entry.get("curve", entry))
            actor = self._overlay(("result", i), mesh, SELECTED, surface=sheet)
            self.results.append((entry, actor, SELECTED, 1.))
        if cuts:
            self._overlay(("intersections",), _edge_mesh(cuts.values()), "#ffdf50")

    def color_results(self, selected):
        """Reuse the partition to update pick feedback immediately."""
        self.result_hover = None
        for i, (entry, actor, *_) in enumerate(self.results):
            keep = i in selected
            if "selected" in entry:
                sheet = "mesh" in entry
                color = ("#97ddec" if sheet else SELECTED) if keep else "#eb5344"
                opacity = .96 if keep else (.4 if sheet else .5)
                if sheet:
                    # Keep the red discard cue legible on back-facing patches.
                    actor.prop.lighting = keep
                    actor.prop.ambient, actor.prop.diffuse = .26, .74
            else:
                color, opacity = (SELECTED, 1.) if keep else ("#93d7ee", .7)
            actor.prop.color, actor.prop.opacity = color, opacity
            self.results[i] = entry, actor, color, opacity
        self.view.render()

    def pick_result(self, x, y):
        cursor = np.array([x, y])
        hits, sheets = [], {}
        for i, (entry, actor, *_) in enumerate(self.results):
            if "mesh" in entry:
                sheets[i] = actor
                continue
            for part in _pieces(entry.get("curve", entry)):
                if part["kind"] == "Point":
                    delta = np.linalg.norm(cursor - self.view.qt_position(part["point"]))
                    if delta <= 8:
                        hits.append((delta, i))
                elif hit := _near_path(self.view, cursor, part["points"]):
                    hits.append((hit[0], i))
        if hits:
            return min(hits)[1]
        if sheets and (hit := _pick_actor(self.view, self.view.renderer, sheets, x, y)):
            return hit[0]

    def hover_result(self, index):
        if index == self.result_hover:
            return
        self.result_hover = index
        for i, (_, actor, color, opacity) in enumerate(self.results):
            actor.prop.color = HOVER if i == index else color
            actor.prop.opacity = max(.6, opacity) if i == index else opacity
        self.view.render()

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
                    actor.visibility = actors[0].visibility and bool(color or self.view.render_style != "shading")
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
        self.last_part = self.last_face = None
        if not self.actors or min(self.view.render_window.GetSize()) <= 0:
            return None
        cursor, view = np.array([x, y]), self.view
        points, paths, planes, sheets = [], [], {}, {}
        depth = np.asarray(view.camera.direction)

        def point(position, token):
            if mode in ("all", "point"):
                d = np.linalg.norm(cursor - view.qt_position(position))
                if d < 8:
                    points.append((d, np.dot(position, depth), i, position, token))

        def curve(path, token):
            if mode in ("all", "edge") and (hit := _near_path(view, cursor, path)):
                paths.append((hit[0], np.dot(hit[1], depth), i, hit[1], token))

        for i, actors in self.actors.items():
            if i in self.excluded or not actors[0].visibility:
                continue
            g = self.values[i]
            kind = g["kind"]
            if kind == "Plane":
                if mode in ("all", "face", "plane"):
                    planes[i] = actors[0]
            elif kind in SURFACES:
                if mode in ("all", "face"):
                    sheets[i] = actors[0]
                if mode != "face" and (mode != "all" or view.render_style != "shading"):
                    seams = g["mesh"].get("edge_seam", ())
                    for j, path in enumerate(g.get("edges", ())):
                        if not len(path) or (j < len(seams) and seams[j]):
                            continue
                        curve(path, ("edge", j))
                        if not np.allclose(path[0], path[-1], rtol=0, atol=1e-8):
                            point(path[0], ("edge", j, "start"))
                            point(path[-1], ("edge", j, "end"))
            else:
                parts = g.get("components") or [g]
                for part in parts:
                    token = ("component", part["key"]) if len(parts) > 1 else None
                    for leaf in _pieces(part):
                        if leaf["kind"] == "Point":
                            point(leaf["point"], token)
                        else:
                            curve(leaf["points"], token)
        if points or paths:
            # Prefer a real wire to a coincident underlying boundary. Depth
            # breaks ties between overlapping edges on the same sheet.
            for _, _, i, position, part in sorted(points or paths, key=lambda h: (
                    self.values[h[2]]["kind"] in SURFACES, round(h[0], 3), h[1])):
                if self.values[i]["kind"] in SURFACES and view.render_style != "wireframe":
                    hit = view.pick_surface(x, y)
                    if hit and np.dot(np.subtract(position, hit[1]), depth) > 1e-5:
                        continue
                self.last_part = part
                return i, position
        for choices, renderer in ((planes, self.wire), (sheets, view.renderer)):
            if not choices or (choices is sheets and view.render_style == "wireframe" and mode == "all"):
                continue
            if picked := _pick_actor(view, renderer, choices, x, y):
                i, pos, cell = picked
                if choices is sheets:
                    if view.render_style != "wireframe":
                        hit = view.pick_surface(x, y)
                        if hit and np.dot(np.subtract(pos, hit[1]), depth) > 1e-5:
                            continue
                    self.last_face = int(self.values[i]["mesh"]["triangle_face_ids"][cell])
                    if len(self.values[i]["faces"]) > 1:
                        self.last_part = ("face", self.last_face)
                return i, pos
        return None
