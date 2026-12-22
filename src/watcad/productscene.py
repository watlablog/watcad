"""Map Part-local elements to a single pickable, transformed assembly view."""

import numpy as np

from .assembly import compose, matrix, world_poses
from .assemblyrefs import make_target, target_index
from .document import PartDocument
from .geometryview import properties, visible
from .viewdata import Selection, assemble_snapshot


def _geometry(value, rotation, move):
    def points(items):
        return (np.asarray(items) @ rotation.T + move).tolist()

    result = dict(value)
    if "frame" in value:
        result["frame"] = {k: points(p) if k == "o" else (rotation @ p).tolist()
                           for k, p in value["frame"].items()}
    for k in ("point", "points"):
        if k in value:
            result[k] = points(value[k])
    if "mesh" in value:
        result["mesh"] = dict(value["mesh"], points=points(value["mesh"]["points"]))
        result["edges"] = [points(e) for e in value["edges"]]
    for k in ("components", "parts"):
        if k in value:
            result[k] = [_geometry(p, rotation, move) for p in value[k]]
    return result


class ProductScene:
    def __init__(self, doc, resolved):
        self.resolved = resolved
        self.lookup = {kind: [] for kind in ("face", "edge", "point")}
        self.shapes = {}
        self.graphic = PartDocument()
        self.styles = {}
        self.poses = {}
        bodies, geometry, corners = {}, {}, []
        world = world_poses(doc)
        for key, (part, snapshot, relative) in resolved.parts.items():
            if key not in resolved.visible:
                continue
            pose = matrix(compose(world[key[0]], relative))
            self.poses[key] = pose
            r, t = pose[:3, :3], pose[:3, 3]

            def transform(array):
                return (np.asarray(array).reshape(-1, 3) @ r.T + t).tolist()

            h = resolved.sources[key].history
            hidden = set(snapshot.get("consumed", ())) | h.hidden_bodies
            ids = {}
            for bid, body in snapshot["bodies"].items():
                mesh = body["mesh"]
                if bid in hidden or not mesh:
                    continue
                ids[bid] = index = len(bodies)
                bodies[index] = dict(body, mesh=dict(
                    mesh, points=transform(mesh["points"]),
                    face_normals=(np.asarray(mesh["face_normals"]) @ r.T).tolist(),
                    edges=[transform(e) for e in mesh["edges"]]))
            for item, style in part.appearance.items():
                if item[0] in ("body", "face", "edge", "point") and item[1] in ids:
                    self.styles[item[0], ids[item[1]], *item[2:]] = style
            for kind, rows in self.lookup.items():
                owners = ([f["body_id"] for f in snapshot["faces"]] if kind == "face"
                          else snapshot[kind + "_body_ids"])
                indices = [i for i, bid in enumerate(owners) if bid in ids]
                rows.extend((key, i) for i in indices)
                if kind == "point" and indices:
                    corners.extend(transform(np.asarray(snapshot["mesh"]["corner_points"])[indices]))
            values = snapshot.get("geometries", {})
            for ident, value in values.items():
                if not visible(part, ("geometry", ident), h.hidden_geometry, hidden):
                    continue
                i = len(self.shapes) + 1
                self.shapes[i] = key, ident
                geometry[i] = _geometry(value, r, t)
                self.graphic.geometry_features.append(dict(id=i, group_id=None))
                self.graphic.appearance["geometry", i] = properties(part, values, ("geometry", ident), part.appearance)
        self.snapshot = assemble_snapshot({"bodies": bodies, "geometries": geometry})
        # Quadrant markers rotate with the Part, even when its axes no longer
        # match the assembly axes. Never regenerate them in the world frame.
        if self.snapshot["mesh"]:
            self.snapshot["mesh"]["corner_points"] = corners
        self.reverse = {k: {row: i for i, row in enumerate(rows)} for k, rows in self.lookup.items()}

    def render(self, view):
        center = view.rotation_center.copy()
        view.show_snapshot(self.snapshot)
        view.renderer.axes_widget.GetRenderer().SetLayer(2)
        view.rotation_center = center
        view.set_graphics(self.snapshot, self.styles)
        view.geometry_layer.show(self.graphic, self.snapshot)
        view.set_point_markers(view.mode == "point")

    def target(self, hit):
        key, index = self.lookup[hit.kind][hit.index]
        return make_target(*key, self.resolved.parts[key][1], hit.kind, index)

    def hit(self, view, x, y, mode=None):
        if shape := view.geometry_layer.pick(x, y, mode or view.mode):
            key, ident = self.shapes[shape[0]]
            return make_target(*key, self.resolved.parts[key][1], "geometry", ident,
                               part=view.geometry_layer.last_part)
        hit = view.pick(x, y, mode)
        if hit:
            try:
                return self.target(hit)
            except ValueError:
                # Rounded seams without a durable identity can still identify
                # the containing component for Fix and Manipulation.
                key, _ = self.lookup[hit.kind][hit.index]
                return dict(node=key[0], path=list(key[1]), kind="node")

    def select(self, view, targets):
        hits, shapes, planes = [], [], []
        for target in targets:
            key = target["node"], tuple(target.get("path", ()))
            kind = target.get("kind", "node")
            if kind == "node":
                keys = {k for k in self.poses if key[0] in self.resolved.ancestors[k]
                        and k[1][:len(key[1])] == key[1]}
                hits.extend(Selection(view.generation, "face", i)
                            for i, (owner, _) in enumerate(self.lookup["face"]) if owner in keys)
                shapes.extend(i for i, (owner, _) in self.shapes.items() if owner in keys)
            elif key in self.poses:
                try:
                    index = target_index(self.resolved.parts[key][1], target)
                except ValueError:
                    continue
                if kind == "geometry":
                    shapes.extend(i for i, value in self.shapes.items() if value == (key, index))
                elif kind == "plane":
                    from .cadview import PLANES, to_world
                    p = to_world(PLANES[index], [[-12,-12], [12,-12], [12,12], [-12,12], [-12,-12]])
                    pose = self.poses[key]
                    planes.append(p @ pose[:3, :3].T + pose[:3, 3])
                elif (key, index) in self.reverse[kind]:
                    hits.append(Selection(view.generation, kind, self.reverse[kind][key, index]))
        view.select_many(hits)
        view.geometry_layer.highlight(shapes)
        for pts in planes:
            view.polyline(pts)
        view.redraw()
