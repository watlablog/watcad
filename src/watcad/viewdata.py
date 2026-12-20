"""Copied display data and generation-local selection; no Qt or VTK imports."""

from dataclasses import dataclass
from typing import Literal

import numpy as np

from .external import CIRCLE_POINTS, topology_keys
from .references import DIST_TOL


def _circle_points(edge):
    """End-face center and exact positions on a full circular boundary."""
    center = np.asarray(edge["center"])
    normal = np.asarray(edge["normal"])
    # Canonicalize the plane normal so opposite cap orientations give the
    # same four extrema. Project global X (Y for a near-X axis) into it.
    dominant = np.argmax(abs(normal))
    if normal[dominant] < 0:
        normal = -normal
    seed = np.eye(3)[int(abs(normal[0]) > .9)]
    u = seed - (seed @ normal) * normal
    u *= edge["radius"] / np.linalg.norm(u)
    v = np.cross(normal, u)
    points = [center, center + u, center + v, center - u, center - v]
    # The start of a closed BRep circle may coincide with a quadrant.
    seam = edge["points"][0]
    if all(np.linalg.norm(p - seam) > DIST_TOL for p in points[1:]):
        points.append(np.asarray(seam))
    return zip(CIRCLE_POINTS, points)


# Persist the keys independently of the labels used by the View menu.
VIEW_MODES = {
    "edges": "Shading with Edges", "shading": "Shading", "soft": "Soft Edges",
    "half": "Half Visible Smooth Edges", "sharp": "Shading without Smooth Edges",
    "hidden": "Shading with Hidden Edges", "wireframe": "Wireframe",
}


def _edge_flags(mesh, key):
    # Legacy snapshots have no edge classification. Keep every edge visible.
    flags = mesh.get(key)
    if flags is None:
        return [False] * len(mesh["edges"])
    if np.shape(flags) != (len(mesh["edges"]),):
        raise ValueError(f"Invalid display edge mapping for {key}.")
    return flags


def assemble_snapshot(snapshot, hidden=()):
    """Flatten visible meshes for VTK only. Each body keeps its own BRep result.

    Face, edge and point indices are local to this view generation. Reference lookup
    always uses feature/role IDs or the original body data, even when hidden.
    """
    faces, edges, edge_owners, point_owners = [], [], [], []
    boundaries, dressup, corners, point_sources = [], [], [], []
    mesh = {key: [] for key in ("points", "triangles", "triangle_face_ids", "face_normals",
                                "edges", "edge_tangent", "edge_seam", "corner_points")}
    for body_id, result in snapshot["bodies"].items():
        part = result["mesh"]
        if body_id in hidden or not part:
            continue
        vertex_offset = len(mesh["points"])
        face_offset = len(faces)
        if len(part["edges"]) != len(result["edge_refs"]):
            raise ValueError("Incomplete body edge metadata.")
        faces.extend({**f, "body_id": body_id, "index": f["index"] + face_offset} for f in result["faces"])
        edges.extend(result["edge_refs"])
        boundaries.extend(result.get("boundary_refs", [None] * len(part["edges"])))
        dressup.extend(result.get("dressup_refs", [None] * len(part["edges"])))
        count = len(part["corner_points"])
        corners.extend(result.get("corner_refs", [None] * count))
        sharp = part.get("sharp_corner_count", count)
        point_sources.extend(("point" if i < sharp else "junction", i) for i in range(count))
        edge_owners.extend([body_id] * len(part["edges"]))
        # Coincident corners in distinct bodies remain independently selectable.
        point_owners.extend([body_id] * count)
        for key in ("points", "face_normals", "edges", "corner_points"):
            mesh[key].extend(part[key])
        for index, edge in enumerate(result.get("measure_items", {}).get("edge", ())):
            if edge.get("kind") != "circle":
                continue
            boundary = result["boundary_refs"][index]
            for kind, point in _circle_points(edge):
                mesh["corner_points"].append(point.tolist())
                corners.append(boundary["faces"] if boundary else None)
                point_sources.append((kind, index))
                point_owners.append(body_id)
        for key in ("edge_tangent", "edge_seam"):
            mesh[key].extend(_edge_flags(part, key))
        mesh["triangles"].extend((np.asarray(part["triangles"]) + vertex_offset).tolist()
                                 if vertex_offset else part["triangles"])
        mesh["triangle_face_ids"].extend(i + face_offset for i in part["triangle_face_ids"])
    result = {**snapshot, "mesh": mesh if faces else None, "faces": faces, "edge_refs": edges,
              "boundary_refs": boundaries, "dressup_refs": dressup, "corner_refs": corners,
              "edge_body_ids": edge_owners, "point_body_ids": point_owners, "point_sources": point_sources}
    result["topology_keys"] = topology_keys(result)
    return result


@dataclass(frozen=True)
class Selection:
    generation: int
    kind: Literal["face", "edge", "point"]
    index: int


@dataclass(frozen=True)
class DisplayData:
    points: np.ndarray
    triangles: np.ndarray
    face_ids: np.ndarray
    normals: np.ndarray
    edges: tuple[np.ndarray, ...]
    corner_points: np.ndarray
    point_body_ids: np.ndarray
    circle_points: np.ndarray
    edge_tangent: np.ndarray
    edge_seam: np.ndarray

    @classmethod
    def from_snapshot(cls, snapshot: dict) -> "DisplayData":
        def array(value, dtype):
            result = np.array(value, dtype=dtype, copy=True)
            result.setflags(write=False)
            return result

        mesh = snapshot["mesh"]
        corners = array(mesh["corner_points"], float)
        if corners.shape == (0,):
            corners = corners.reshape(0, 3)
        # The standalone single-solid viewer has no document or body table.
        owners = snapshot.get("point_body_ids", [0] * len(corners))
        sources = snapshot.get("point_sources")
        circular = ([kind in CIRCLE_POINTS for kind, _ in sources] if sources is not None
                    else [False] * len(corners))
        if (corners.shape != (len(corners), 3) or not np.isfinite(corners).all()
                or np.shape(owners) != (len(corners),) or len(circular) != len(corners)):
            raise ValueError("Invalid display corner mapping.")
        data = cls(array(mesh["points"], float), array(mesh["triangles"], np.int64),
                   array(mesh["triangle_face_ids"], np.int64), array(mesh["face_normals"], float),
                   tuple(array(edge, float) for edge in mesh["edges"]), corners, array(owners, np.int64),
                   array(circular, bool),
                   array(_edge_flags(mesh, "edge_tangent"), bool), array(_edge_flags(mesh, "edge_seam"), bool))
        if (data.triangles.ndim != 2 or data.triangles.shape[1] != 3
                or data.face_ids.shape != (len(data.triangles),)
                or data.normals.shape != (len(data.triangles), 3)
                or any(e.ndim != 2 or e.shape[1] != 3 or len(e) < 2 for e in data.edges)):
            raise ValueError("Invalid display face or edge mapping.")
        return data

    def accepts(self, selection: Selection, generation: int) -> bool:
        if selection.generation != generation:
            return False
        if selection.kind == "face":
            return bool(np.any(self.face_ids == selection.index))
        if selection.kind == "point":
            return 0 <= selection.index < len(self.corner_points)
        return selection.kind == "edge" and 0 <= selection.index < len(self.edges)


def prepare_cases() -> dict[int, dict]:
    """Serialize native calls before entering the Qt event loop (native holds GIL)."""
    from .geometry import evaluate_case

    cases = {}
    for holes in (0, 1, 4):
        print(f"3D表示を準備中：{holes}穴", flush=True)
        result = evaluate_case(holes)
        if not result["passed"]:
            failures = ", ".join(c["name"] for c in result["checks"] if not c["passed"])
            raise RuntimeError(f"{holes}穴の形状検証に失敗しました：{failures}")
        result["display"] = DisplayData.from_snapshot(result["snapshot"])
        cases[holes] = result
    return cases
