"""Map simulation conditions to actual exterior faces and support nodes."""

from dataclasses import dataclass

import numpy as np
import pyvista as pv

from ..displaylayers import set_cell_colors
from .section_geometry import clip
from .facets import Facets, connectivity, subdivide
from .study import _condition, resolve_vertex

CONDITION_COLORS = {
    "vertex_displacement": (87, 241, 162), "traction": (255, 148, 62),
    "clamp": (87, 241, 162), "displacement": (87, 241, 162),
    "force": (255, 148, 62), "pressure": (255, 91, 98), "gravity": (222, 176, 255),
}
FOCUS_COLOR = (255, 221, 75)


@dataclass
class _Surface:
    points: np.ndarray
    triangles: np.ndarray
    face_ids: np.ndarray
    normals: np.ndarray
    reference: np.ndarray | None = None


def _normals(points, triangles):
    a, b, c = points[triangles].transpose(1, 0, 2)
    normals = np.cross(b - a, c - a)
    return normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-30)


def _support_nodes(points, triangles):
    """Straight-sided P2 tetrahedra have one node per corner and per edge."""
    edges = triangles[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2)
    edges = np.unique(np.sort(edges), axis=0)
    return np.vstack((points[np.unique(triangles)], points[edges].mean(axis=1)))


def visible_conditions(doc, *, exclude=None):
    """Resolve the active study's visible conditions for Setup or Mesh."""
    case = doc.active
    if not case or not doc.part:
        return
    for item in case["restraints"] + case["loads"]:
        if not item["visible"] or item["id"] == exclude:
            continue
        try:
            if "vertex" in item:
                item = dict(item, point_mm=resolve_vertex(doc.part, item["vertex"]))
            yield item, doc.indices(item["faces"]) if "faces" in item else []
        except ValueError:
            # The tree flags missing/ambiguous references for reselection.
            continue


def _result_conditions(doc, result, focus=None):
    """Resolve only the labels saved with this result, even for an outdated study."""
    study = result.study
    case = next((c for c in doc.cases if doc.results.get(c["id"]) is result), None)
    current = case["restraints"] + case["loads"] if case else []
    matches = case is not None and doc.status(case) == "Up to date"
    if focus and not matches:
        return
    by_id = {c["id"]: c for c in current} if matches else {}
    metadata = result.metrics.get("condition_display", ())
    if not metadata and matches:
        # Older files lack display metadata. For matching inputs the ordering
        # is part of the result key, so tree visibility remains usable.
        metadata = current
    display = iter(metadata if isinstance(metadata, (list, tuple)) else ())
    vertex_points = iter(result.metrics.get("vertex_points_mm", ()))
    for section in ("restraints", "loads"):
        entries = study.get(section, [])
        if not isinstance(entries, list):
            continue
        for i, entry in enumerate(entries, 1):
            info = next(display, {})
            try:
                item = _condition(entry, section == "restraints")
                faces = []
                if "vertex" in item:
                    point = np.asarray(next(vertex_points, None), dtype=float)
                    if point.shape != (3,) or not np.isfinite(point).all():
                        continue
                    item["point_mm"] = point
                if "faces" in item:
                    for label in study["groups"][item["faces"]]:
                        if label not in study["faces"] or not label.startswith("F") or int(label[1:]) < 1:
                            raise ValueError("Missing saved face")
                        faces.append(int(label[1:]) - 1)
                info = by_id.get(info.get("id"), info)
                uid = info.get("id") if matches else None
                if info.get("visible", True) and (not focus or uid == focus):
                    name = info.get("name")
                    item.update(id=uid, name=name if isinstance(name, str) and name else f"{item['type'].title()}.{i}")
                    yield item, faces
            except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
                # Incomplete annotations must not prevent viewing saved fields.
                continue


class ConditionDisplay:
    def __init__(self, scene):
        self.scene = scene
        self.actors = []
        self._skin = None
        self._solo = None

    def clear(self):
        self._skin = None
        self._solo = self.scene.overlay.highlighted = None
        self._clear_actors()

    def _clear_actors(self):
        self.scene.overlay.set_conditions([], None)
        if self.actors:
            self.scene.view.remove_actor(self.actors, reset_camera=False, render=False)
            self.actors.clear()

    def highlight(self, uid):
        scene = self.scene
        solo = uid if scene.mode in ("mesh", "results") and not scene.controls.show_setup.isChecked() else None
        if scene.overlay.highlighted != uid or self._solo != solo:
            self._solo = solo
            self.scene.overlay.highlighted = uid
            self.refresh()
            self.scene.view.redraw()

    def refresh(self):
        c = self.scene.controls
        self.draw(c.show_setup.isChecked(), c.labels.isChecked(), c.scale.value())

    def draw(self, show_setup, labels, scale):
        scene = self.scene
        self._clear_actors()
        scene.overlay.labels = labels
        if scene.mode == "mesh" and scene.actor is not None:
            scene._mesh_colors()
        if show_setup:
            self._solo = None
        elif not self._solo:
            return
        if scene.mode == "setup" and scene.actor is not None:
            data = scene.data
            if scene.plane is not None:
                # vtkClipPolyData can emit both quadrilaterals and triangles.
                surface = scene.actor.mapper.dataset.triangulate()
                data = _Surface(surface.points, surface.regular_faces,
                                surface.cell_data["face_id"], surface.cell_data["Normals"])
            scene.overlay.set_conditions(scene.conditions, data)
        elif scene.mode == "mesh" and scene.actor is not None:
            self._mesh()
        elif scene.mode == "results" and scene.results:
            result = scene.results[scene.result_index]
            conditions = list(_result_conditions(scene.doc, result, self._solo))
            if conditions:
                if self._skin is None or self._skin.result is not result:
                    self._skin = _ResultBoundary(result)
                data = self._skin.surface(scale, scene.plane)
                for item, _ in conditions:
                    if "vertex" in item:
                        arrays = result.arrays
                        ids = np.flatnonzero(np.linalg.norm(arrays["nodes"] - item["point_mm"], axis=1) <= 1e-7)
                        if len(ids) == 1:
                            item["point_mm"] = arrays["nodes"][ids[0]] + scale * arrays["displacement_mm"][ids[0]]
                scene.overlay.set_conditions(conditions, data)

    def _mesh(self):
        scene = self.scene
        mesh, doc = scene.current_mesh, scene.doc
        if doc.part:
            conditions = [(c, faces) for c, faces in visible_conditions(doc)
                          if not self._solo or c["id"] == self._solo]
        else:
            result = doc.results.get(doc.active_id)
            if not result or result.mesh is not mesh:
                return
            conditions = list(_result_conditions(doc, result, self._solo))
        if not conditions:
            return
        surface = scene.actor.mapper.dataset
        boundary = surface.cell_data["boundary"]
        exterior = boundary >= 0
        ids = np.full(len(boundary), -1)
        ids[exterior] = mesh["face_ids"][boundary[exterior]]
        triangles = surface.regular_faces
        data = _Surface(surface.points, triangles, ids, _normals(surface.points, triangles))
        scene.overlay.set_conditions(conditions, data)
        colors = surface.cell_data["colors"].copy()
        # Gravity acts throughout the entire volume. Keep the exposed element
        # faces recognizable while tinting the outer skin of all solids.
        focused = scene.overlay.highlighted
        if any(item["type"] == "gravity" for item, _ in conditions):
            focus_body = focused and any(item["type"] == "gravity" and focused == item.get("id")
                                         for item, _ in conditions)
            colors[exterior] = FOCUS_COLOR if focus_body else (182, 163, 212)
        for item, faces in sorted(conditions, key=lambda pair: pair[0].get("id") == focused):
            selected = focused and item.get("id") == focused
            kind = item["type"]
            if kind == "gravity":
                continue
            color = FOCUS_COLOR if selected else CONDITION_COLORS[kind]
            mask = np.isin(ids, faces)
            if kind == "vertex_displacement" or (kind in ("clamp", "displacement") and mask.any()):
                if kind == "vertex_displacement":
                    points = surface.points[np.linalg.norm(surface.points - item["point_mm"], axis=1) <= 1e-7]
                    if not len(points):
                        continue
                elif mesh["quality"].get("order", 2) == 1 or scene.mesh_section.facets:
                    points = surface.points[np.unique(triangles[mask])]
                else:
                    points = _support_nodes(surface.points, triangles[mask])
                actor = scene.view.add_points(
                    points, color=color, point_size=7 if selected else 5,
                    lighting=False, pickable=False, reset_camera=False, render=False)
                actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
                actor.mapper.SetRelativeCoincidentTopologyPointOffsetParameter(-4 if selected else -3)
                self.actors.append(actor)
            elif kind in ("force", "pressure", "traction"):
                colors[mask] = color
        if scene.region is None:
            set_cell_colors(scene.actor, colors)


class _ResultBoundary:
    """Index the solved boundary once, independent of the section and scale."""

    def __init__(self, result):
        self.result = result
        arrays, mesh = result.arrays, result.mesh
        triangles, copies = mesh["triangles"], 1
        if "tetra10" in arrays:
            try:
                facets = Facets(connectivity(arrays), len(mesh["points"]))
                triangles, copies = subdivide(facets.six(triangles)), 4
            except ValueError:
                self.skin = None
                return
        self.skin = pv.PolyData.from_regular_faces(arrays["nodes"], triangles)
        self.skin.point_data["reference"] = arrays["nodes"]
        self.skin.cell_data["face_id"] = np.repeat(mesh["face_ids"], copies)
        # Pressure is a dead load. Its direction is defined on the original face.
        self.skin.cell_data["normal"] = _normals(arrays["nodes"], triangles)

    def surface(self, scale, plane):
        if self.skin is None:
            return None
        arrays = self.result.arrays
        self.skin.points = arrays["nodes"] + scale * arrays["displacement_mm"]
        surface = clip(self.skin, plane)
        if not surface.n_cells:
            return None
        if plane is not None:
            surface = surface.triangulate()
        return _Surface(surface.points, surface.regular_faces, surface["face_id"], surface["normal"],
                        surface["reference"])
