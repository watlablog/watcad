"""Map simulation conditions to actual exterior faces and quadratic support nodes."""

from dataclasses import dataclass

import numpy as np
import pyvista as pv

from ..displaylayers import set_cell_colors
from .section_geometry import clip
from .study import _condition

CONDITION_COLORS = {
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
    for section in ("restraints", "loads"):
        entries = study.get(section, [])
        if not isinstance(entries, list):
            continue
        for i, entry in enumerate(entries, 1):
            info = next(display, {})
            try:
                item = _condition(entry, section == "restraints")
                faces = []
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
        scene = self.scene
        self._clear_actors()
        scene.overlay.labels = scene.controls.labels.isChecked()
        if scene.mode == "mesh" and scene.actor is not None:
            scene._mesh_colors()
        if scene.controls.show_setup.isChecked():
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
                data = self._skin.surface(scene.controls.scale.value(), scene.plane)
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
            if kind in ("clamp", "displacement") and mask.any():
                points = _support_nodes(surface.points, triangles[mask])
                actor = scene.view.add_points(
                    points, color=color, point_size=7 if selected else 5,
                    lighting=False, pickable=False, reset_camera=False, render=False)
                actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
                actor.mapper.SetRelativeCoincidentTopologyPointOffsetParameter(-4 if selected else -3)
                self.actors.append(actor)
            elif kind in ("force", "pressure"):
                colors[mask] = color
        if scene.region is None:
            set_cell_colors(scene.actor, colors)


def _result_triangles(mesh, cells):
    """Subdivide each exterior face using its original three midside nodes."""
    tri = mesh["triangles"]
    edges = cells[:, [[0, 1], [1, 2], [2, 0], [0, 3], [1, 3], [2, 3]]]
    # Pack each undirected edge by vertex ID, including coincident solids.
    def keys(pairs):
        pairs = pairs.astype(np.int64, copy=False)
        return pairs.min(axis=-1) * len(mesh["points"]) + pairs.max(axis=-1)

    codes, first = np.unique(keys(edges).ravel(), return_index=True)
    lookup = keys(tri[:, [[0, 1], [1, 2], [2, 0]]])
    locations = np.searchsorted(codes, lookup)
    if locations.max() >= len(codes) or not np.array_equal(codes[locations], lookup):
        return None  # No reliable boundary-to-node mapping in this file.
    mids = cells[:, 4:].ravel()[first[locations]]
    faces = np.column_stack((tri, mids))[:, [[0, 3, 5], [3, 1, 4], [5, 4, 2], [3, 4, 5]]]
    return faces.reshape(-1, 3)


class _ResultBoundary:
    """Index the solved boundary once, independent of the section and scale."""

    def __init__(self, result):
        self.result = result
        arrays, mesh = result.arrays, result.mesh
        triangles = _result_triangles(mesh, arrays["tetra10"])
        if triangles is None:
            self.skin = None
            return
        self.skin = pv.PolyData.from_regular_faces(arrays["nodes"], triangles)
        self.skin.cell_data["face_id"] = np.repeat(mesh["face_ids"], 4)
        # Pressure is a dead load. Its direction is defined on the original face.
        self.skin.cell_data["normal"] = _normals(mesh["points"], mesh["triangles"]).repeat(4, axis=0)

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
        return _Surface(surface.points, surface.regular_faces, surface["face_id"], surface["normal"])
