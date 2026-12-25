"""Translate resolved selections to CAD constraints, independent of Qt and Gmsh."""
from __future__ import annotations

from collections import defaultdict
from math import asin, ceil, isclose, pi, sqrt

import numpy as np

MAX_DIVISIONS = 10000


def arc_count(radius, sag, sweep=2*pi):
    """Use 1-cos(theta/2)=2sin²(theta/4) to avoid cancellation for small s/R."""
    if not np.isfinite(sag) or sag <= 0 or not np.isfinite(radius) or radius <= 0:
        raise ValueError("Radius and absolute sag must be positive and finite.")
    half = sqrt(min(1., sag / radius) / 2.)
    if not half or sweep > MAX_DIVISIONS * 4 * asin(half):
        raise ValueError("Sag requires too many divisions. Increase the absolute sag.")
    return max(1, ceil(sweep / (4 * asin(half)) - 1.e-12))


def _through_hole(faces, edge_faces, edges, face, rims):
    """Recognize a connected, complete cylindrical wall and two exterior rims."""
    wall = faces[face]
    error = ValueError("Hole Distribution requires a simple cylindrical through hole.")
    if wall["kind"] != "cylinder":
        raise error
    axis = np.asarray(wall["axis"])
    center = np.asarray(wall["center"])
    radius = wall["radius"]
    tolerance = max(radius * 1.e-6, 1.e-7)

    # A cylindrical wall may be split into several patches along generators.
    def same(other):
        return (other["kind"] == "cylinder"
                and abs(other["radius"] - radius) < tolerance
                and abs(np.dot(axis, other["axis"])) > 1 - 1.e-8
                and np.linalg.norm(np.cross(center - other["center"], axis)) < tolerance)

    group = {face}
    while True:
        joined = {j for i, adj in enumerate(edge_faces) if group.intersection(adj)
                  and edges[i]["kind"] == "line" for j in adj if same(faces[j])}
        if joined <= group:
            break
        group |= joined
    ends = defaultdict(list)
    for i, adj in enumerate(edge_faces):
        if not group.intersection(adj) or adj <= group:
            continue
        edge = edges[i]
        other = faces[next(iter(adj - group))]
        if edge["kind"] not in ("arc", "circle") or other["kind"] != "plane":
            raise error
        z = np.dot(axis, np.subtract(edge["center"], center))
        if abs(np.dot(axis, edge["normal"])) < 1 - 1.e-8 or abs(edge["radius"] - radius) > tolerance:
            raise error
        if np.dot(axis, other["normal"]) * z <= 0:
            raise error  # blind end or shoulder
        # A bore's planar material extends away from its axis at both rims.
        rim = rims[i]
        if rim and max(np.dot(np.subtract(rim["origin"], edge["center"]), ray)
                       for ray in rim["rays"]) < radius * .5:
            raise error
        ends[next((a for a in ends if abs(z - a) < tolerance), z)].append(i)
    if len(ends) != 2 or not all(
            isclose(sum(edges[i]["length"] for i in rim), 2*pi*radius, rel_tol=1.e-5)
            for rim in ends.values()):
        raise error
    return group, list(ends.values())


def _divide(count, weights, required):
    """Allocate a whole circumference among real CAD arcs without losing nodes."""
    if count < len(weights):
        raise ValueError("Increase the number of divisions to cover every CAD arc.")
    targets = count * np.array(weights) / sum(weights)
    lower = np.asarray(required) if count >= sum(required) else np.ones(len(weights), dtype=int)
    counts = np.maximum(lower, np.floor(targets)).astype(int)
    while counts.sum() < count:
        counts[np.argmax(targets - counts)] += 1
    while counts.sum() > count:
        counts[np.argmax(np.where(counts > lower, counts - targets, -np.inf))] -= 1
    return counts.tolist()


class Sizing:
    """Local identifiers are valid only during generation of this PartBody."""

    def __init__(self, part, spec):
        self.part = part
        self.spec = spec
        self.body = part.snapshot["bodies"][0]
        meta = self.body["measure_items"]
        self.edges, self.faces = meta["edge"], meta["face"]
        face_map = {(f["feature"], f["role"]): i for i, f in enumerate(self.body["faces"])}
        self.adjacent = [{face_map[tuple(k)] for k in ref["faces"] if tuple(k) in face_map}
                         if ref else set() for ref in self.body["boundary_refs"]]
        self.by_pair = defaultdict(list)
        for i, pair in enumerate(self.adjacent):
            if len(pair) == 2:
                self.by_pair[tuple(sorted(pair))].append(i)
        self.lower = spec.get("min_size_mm") or 0.
        self.upper = spec.get("max_size_mm") or np.inf
        self.size = self.clip(spec["size_mm"])
        self.growth = spec.get("growth", 1.3)
        self.curvature = spec.get("curvature", True)
        self.sag = spec.get("sag_mm")
        self.sags = {}
        self.sizes = {}
        self.influence = {}
        self.counts = {}
        self.axial = {}
        self.distributions = []
        self.conflicts = []
        self.holes = {}
        self._targets = {
            "edge": {j: i for i, j in enumerate(k for k, owner in
                     enumerate(part.snapshot["edge_body_ids"]) if owner == 0)},
            "face": {f.index: i for i, f in enumerate(part.faces)},
        }
        self.points = {}
        requests = []
        refinement = []
        for local in spec.get("local", []):
            for target in local["targets"]:
                kind, key = target["kind"], target["index"]
                i = self._targets[kind][key] if kind in self._targets else key
                item = kind, i
                if kind == "point":
                    self.points[i] = part.snapshot["mesh"]["corner_points"][i]
                match local["type"]:
                    case "size":
                        size = self.clip(local["size_mm"])
                        if kind == "body":
                            self.size = size
                        else:
                            self.sizes[item] = min(size, self.sizes.get(item, np.inf))
                    case "sag":
                        self.sags[item] = min(local["sag_mm"], self.sags.get(item, np.inf))
                    case "refinement":
                        refinement.append((item, local))
                    case "edge" | "hole":
                        requests.append((item, local))
        base = self.sizes.copy()
        for item, local in refinement:
            size = self.clip(base.get(item, self.size) / 2**local["level"])
            if size <= self.sizes.get(item, np.inf):
                self.sizes[item] = size
                self.influence[item] = (local["distance_mm"], self.growth)
        for (kind, i), local in requests:
            self._distribution(kind, i, local)

    def clip(self, size):
        return min(self.upper, max(self.lower, size))

    def owner(self, face_a, face_b, xyz_pair):
        """Resolve a PartBody CAD edge using its two faces and segment endpoints."""
        ids = self.by_pair.get(tuple(sorted((face_a, face_b))), ())
        if len(ids) == 1:
            return ids[0]
        if not ids:
            return None
        # If multiple CAD edges have this face pair, both end points must
        # lie on one trimmed edge. Never assign by distance to its center.
        xyz = np.asarray(xyz_pair)
        matches = []
        for i in ids:
            projected = self.part.context.project_mesh("edge", i, xyz.tolist())
            if np.linalg.norm(xyz - projected, axis=1).max() < 1.e-6:
                matches.append(i)
        return matches[0] if len(matches) == 1 else None

    def edge_sag(self, i):
        local = ([self.sags["edge", i]] if ("edge", i) in self.sags else
                 [self.sags["face", k] for k in self.adjacent[i] if ("face", k) in self.sags])
        return min(local) if local else self.sag

    def _distribution(self, kind, i, local):
        name = local["name"]
        count = local["divisions"]
        hole = local["type"] == "hole"
        if hole:
            if kind == "edge":
                cylinders = [j for j in self.adjacent[i] if self.faces[j]["kind"] == "cylinder"]
                if self.edges[i]["kind"] not in ("circle", "arc") or len(cylinders) != 1:
                    raise ValueError(f"{name}: Select one complete through hole.")
                i = cylinders[0]
            walls, paths = _through_hole(self.faces, self.adjacent, self.edges, i, self.body["dressup_refs"])
            closed = True
        else:
            paths = [[i]]
            edge = self.edges[i]
            closed = bool(np.linalg.norm(np.subtract(edge["points"][0], edge["points"][-1])) < 1.e-7)
        if count < (3 if closed else 1) or count > MAX_DIVISIONS:
            raise ValueError(f"{name}: Invalid division count.")
        required = {}
        for path in paths:
            for j in path:
                sag, edge = self.edge_sag(j), self.edges[j]
                required[j] = 1
                if sag is not None and "radius" in edge:
                    required[j] = arc_count(edge["radius"], sag, edge["length"]/edge["radius"])
        minimum = max(sum(required[i] for i in path) for path in paths)
        requested = count
        if count < minimum:
            if local.get("priority", "ask") == "ask":
                self.conflicts.append(dict(name=name, requested=count, minimum=minimum))
            elif local["priority"] == "sag":
                count = minimum
        for path in paths:
            divisions = _divide(count, [self.edges[j]["length"] for j in path], [required[j] for j in path])
            for j, n in zip(path, divisions, strict=True):
                if self.counts.setdefault(j, n) != n:
                    raise ValueError(f"{name}: Conflicting distribution counts on the same edge.")
        if hole:
            for j in walls:
                self.holes[j] = count
                if local.get("axial_size_mm") is not None:
                    self.axial[j] = self.clip(local["axial_size_mm"])
                self.influence["face", j] = (local.get("distance_mm"), local.get("growth") or self.growth)
        self.distributions.append(dict(name=name, type=local["type"], requested=requested,
                                       divisions=count, closed=closed, paths=paths))
