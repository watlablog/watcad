"""Conforming CAD boundary controls for Gmsh.

A trimmed surface is meshed in a planar or unrolled chart. Both owners of a
CAD edge use the same sequence of sampled points. Triangles carry the original
PartBody face labels throughout, including at holes and nested shells.
"""
from __future__ import annotations

from collections import defaultdict
from math import ceil, pi

import numpy as np
from scipy.spatial import cKDTree

from .sizing import MAX_DIVISIONS, arc_count


def _interfaces(tri, labels):
    """Pairs of half-edges at the junctions between two distinct CAD faces."""
    starts, ends = tri.ravel(), tri[:, [1, 2, 0]].ravel()
    faces = np.repeat(labels, 3)
    order = np.lexsort((faces, np.maximum(starts, ends), np.minimum(starts, ends)))
    a, b = order[::2], order[1::2]
    keep = faces[a] != faces[b]
    a, b = a[keep], b[keep]
    return zip(faces[a], faces[b], starts[a], ends[a])


def _paths(segments):
    """Oriented chains with a duplicated endpoint for a closed loop."""
    after = dict(segments)
    if len(after) != len(segments) or len(set(after.values())) != len(after):
        raise ValueError("Non-manifold CAD boundary at a shared vertex.")
    sources = sorted(set(after) - set(after.values()))
    while after:
        path = [sources.pop() if sources else next(iter(after))]
        while path[-1] in after:
            path.append(after.pop(path[-1]))
        yield path


def _basis(axis):
    u = np.cross(axis, np.eye(3)[np.argmin(np.abs(axis))])
    u /= np.linalg.norm(u)
    return u, np.cross(axis, u)


def _oriented_area(points):
    x, y = points.T
    return np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))


def _safe_count(n):
    if not 1 <= n <= MAX_DIVISIONS:
        raise ValueError("Too many boundary divisions. Increase the size or absolute sag.")
    return n


def _uniform_or_graded(xyz, n, i, sizing):
    """Distribute nodes by integrated sizing near point supports, keeping fixed counts exact."""
    if not sizing.points or i in sizing.counts:
        return np.linspace(0., 1., _safe_count(n) + 1)
    distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(xyz, axis=0), axis=1))]
    length = distance[-1]
    samples = np.linspace(0., length, max(101, 2*n+1))
    positions = np.column_stack([np.interp(samples, distance, c) for c in xyz.T])
    sizes = np.full(len(samples), length / n)
    for j, p in sizing.points.items():
        h = sizing.sizes["point", j]
        radius, _ = sizing.influence["point", j]
        slope = (sizing.size-h) / radius
        sizes = np.minimum(sizes, h + slope * np.linalg.norm(positions-p, axis=1))
    density = 1. / sizes
    total = np.r_[0., np.cumsum(.5 * (density[1:] + density[:-1]) * np.diff(samples))]
    steps = _safe_count(ceil(total[-1] - 1.e-8))
    return np.interp(np.linspace(0., total[-1], steps+1), total, samples) / length


def _sample_edge(xyz, edge, i, adj, sizing, concave):
    """Uniform spacing along an arc or line, with exact CAD endpoints."""
    size = min(sizing.sizes.get(("edge", i), sizing.size),
               *(sizing.sizes.get(("face", j), sizing.size) for j in adj))
    length = edge["length"]
    n = sizing.counts.get(i)
    if edge["kind"] == "line":
        n = _safe_count(n or ceil(length / size - 1.e-10))
        t = _uniform_or_graded(xyz, n, i, sizing)
        return xyz[0] + t[:, None]*(xyz[-1]-xyz[0])
    if edge["kind"] in ("arc", "circle"):
        r = edge["radius"]
        angle = length / r
        if n is None:
            sag = sizing.edge_sag(i)
            # Keep a moderate angular bound even if the target size exceeds
            # the diameter. Size adaptation and prescribed sag are independent.
            # The linear volume check must remain usable with curvature
            # adaptation off. For a solid cylinder 26 sides bound the
            # inscribed polygon's area error below one percent.
            minimum = 32 if sizing.curvature and sag is None else (20 if concave else 26)
            base = 2*pi / minimum
            n = max(ceil(length / size), ceil(angle / base - 1.e-8))
            if sag is not None:
                n = max(n, arc_count(r, sag, angle))
            # In an annulus a small chord error relative to the radius can
            # still swallow a large fraction of the width of the land. Bound
            # the swept area at each rim, even when the next face is trimmed.
            for j in adj:
                face = sizing.faces[j]
                if face["kind"] == "plane" and face["area"] < .6 * r*r:
                    n = max(n, arc_count(r, .012 * face["area"] / length, angle))
        _safe_count(n)
        u = xyz[0] - edge["center"]
        v = np.cross(edge["normal"], u)
        if np.dot(v, xyz[1] - xyz[0]) < 0:
            v *= -1
        t = _uniform_or_graded(xyz, n, i, sizing)[:, None] * angle
        points = edge["center"] + np.cos(t)*u + np.sin(t)*v
        if np.linalg.norm(points[-1] - xyz[-1]) > max(r * 1.e-5, 1.e-6):
            raise ValueError("CAD arc no longer matches the selected boundary.")
        points[[0, -1]] = xyz[[0, -1]]
        return points
    # Re-space a general curve along the tessellated path then project to the
    # trimmed CAD edge. Samples are never projected to the nearest other edge.
    n = _safe_count(n or max(len(xyz)-1, ceil(length / size)))
    dist = np.r_[0., np.cumsum(np.linalg.norm(np.diff(xyz, axis=0), axis=1))]
    q = np.linspace(0., dist[-1], n + 1)
    points = np.column_stack([np.interp(q, dist, x) for x in xyz.T])
    if n > 1:
        points[1:-1] = sizing.part.context.project_mesh("edge", i, points[1:-1])
    sag = sizing.edge_sag(i)
    if sag is not None and i not in sizing.counts:
        for _ in range(14):
            mid = .5 * (points[:-1] + points[1:])
            projected = np.asarray(sizing.part.context.project_mesh("edge", i, mid.tolist()))
            split = np.flatnonzero(np.linalg.norm(mid - projected, axis=1) > sag)
            if not len(split):
                break
            _safe_count(len(mid) + len(split))
            points = np.insert(points, split+1, projected[split], axis=0)
        else:
            raise ValueError("Unable to satisfy the absolute sag on a trimmed CAD edge.")
    return points


def _chart(gmsh, points, loops, flat, size, boundary_sizes):
    """Gmsh 2D Delaunay in a face chart, preserving every input segment."""
    geo = gmsh.model.geo
    mesh = gmsh.model.mesh
    ids = np.concatenate(loops)
    if len(set(ids)) != len(ids):
        raise ValueError("Boundary loops touch. Split the face before applying mesh controls.")
    for tag in ids:
        u, v = flat[tag]
        geo.addPoint(u, v, 0., size, int(tag)+1)
    areas = [_oriented_area(np.array([flat[i] for i in loop])) for loop in loops]
    order = np.argsort(-np.abs(areas))
    reverse = areas[order[0]] < 0
    wires = []
    for idx in order:
        loop = loops[idx]
        if reverse:
            loop = loop[::-1]
        lines = []
        for i, j in zip(loop, loop[1:] + loop[:1], strict=True):
            tag = geo.addLine(int(i)+1, int(j)+1)
            geo.mesh.setTransfiniteCurve(tag, 2)
            lines.append(tag)
        wires.append(geo.addCurveLoop(lines))
    tag = geo.addPlaneSurface(wires)
    geo.synchronize()

    # Smoothly increase the size away from locally fine boundaries. Group
    # similar pitches to keep the number of distance fields small.
    grouped = defaultdict(list)
    for i in ids:
        h, slope, band = boundary_sizes.get(i, (size, 1., 0.))
        if h < size * .99:
            grouped[np.floor(10*np.log(h))/10, float(f"{slope:.5g}"), band].append(int(i)+1)
    fields = []
    for (_, slope, band), group in grouped.items():
        h = min(boundary_sizes[i-1][0] for i in group)
        if min(abs(areas[order[0]]) / (2*h*h), len(group) * (band/h+1/slope)**2) > 350000:
            raise ValueError("Local surface mesh too large. Increase the pitch or growth rate.")
        distance = mesh.field.add("Distance")
        mesh.field.setNumbers(distance, "PointsList", group)
        ramp = mesh.field.add("Threshold")
        for key, value in (("InField", distance), ("DistMin", band), ("DistMax", band + (size-h) / slope),
                           ("SizeMin", h), ("SizeMax", size)):
            mesh.field.setNumber(ramp, key, value)
        fields.append(ramp)
    if fields:
        minimum = mesh.field.add("Min")
        mesh.field.setNumbers(minimum, "FieldsList", fields)
        mesh.field.setAsBackgroundMesh(minimum)
    gmsh.option.setNumber("Mesh.MeshSizeMax", size)
    gmsh.option.setNumber("Mesh.MeshSizeMin", 0.)
    gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
    gmsh.option.setNumber("Mesh.MeshOnlyEmpty", 0)
    gmsh.option.setNumber("Mesh.Algorithm", 5)
    mesh.generate(2)
    tags, coords, _ = mesh.getNodes()
    uv = coords.reshape(-1, 3)[:, :2]
    distances, corners = cKDTree(uv).query([flat[i] for i in ids])
    if (np.max(distances) > 1.e-7 or len(set(corners)) != len(ids)
            or len(mesh.getElementsByType(1)[0]) != len(ids)):
        raise ValueError("Meshing changed the prescribed CAD boundary nodes.")
    indices = np.full(len(tags), -1, dtype=int)
    indices[corners] = ids
    new = indices < 0
    indices[new] = len(points) + np.arange(new.sum())
    cells = mesh.getElementsByType(2, tag)[1].reshape(-1, 3)
    order = tags.argsort()
    cells = indices[order[np.searchsorted(tags[order], cells)]]
    return (cells[:, ::-1] if reverse else cells), uv[new]


def _tube(points, loops, face, size):
    """Bridge full cylindrical rims. Keep both CAD rings, including unequal counts."""
    origin, axis = np.array(face["center"]), np.array(face["axis"])
    u, v = _basis(axis)
    first, last = loops[0], loops[1][::-1]

    def coords(ids):
        p = np.array([points[i] for i in ids]) - origin
        return np.unwrap(np.arctan2(p @ v, p @ u)), p @ axis

    a, za = coords(first)
    b, zb = coords(last)
    if max(np.ptp(za), np.ptp(zb)) > 1.e-6:
        raise ValueError("The selected cylinder does not have two complete circular rims.")
    offset = np.argmin(np.abs(np.angle(np.exp(1j*(b-a[0])))))
    last = last[offset:] + last[:offset]
    b, _ = coords(last)
    sign = np.sign(a[-1]-a[0])
    b += 2*pi*round((a[0]-b[0])/(2*pi))
    if sign*(b[-1]-b[0]) < 0:
        raise ValueError("Inconsistent cylinder boundary orientation.")
    height = zb[0] - za[0]
    count = _safe_count(ceil(abs(height) / size - 1.e-9))
    if count * max(len(first), len(last)) > 120000:
        raise ValueError("Cylinder mesh too large. Increase the axial or circumferential size.")
    cells = []
    for j in range(1, count + 1):
        if j == count:
            row, phi = last, b
        else:
            phi = a if len(first) >= len(last) else b
            p = origin + (za[0] + height*j/count) * axis + face["radius"] * (
                np.cos(phi[:, None])*u + np.sin(phi[:, None])*v)
            row = list(range(len(points), len(points)+len(phi)))
            points.extend(p)
        # Merge two ordered angular sequences, choosing the shorter diagonal.
        aa, bb = first + first[:1], row + row[:1]
        x = y = 0
        while x < len(first) or y < len(row):
            if y == len(row) or (x < len(first) and
                    np.linalg.norm(points[aa[x+1]] - points[bb[y]]) <=
                    np.linalg.norm(points[aa[x]] - points[bb[y+1]])):
                cells.append((aa[x], aa[x+1], bb[y]))
                x += 1
            else:
                cells.append((aa[x], bb[y+1], bb[y]))
                y += 1
        first, a = row, phi
    return np.asarray(cells)


def _surface(gmsh, points, loops, face, size, boundary_sizes, axial):
    if face["kind"] == "cylinder" and len(loops) == 2:
        pitch = 2*pi*face["radius"] / max(map(len, loops))
        return _tube(points, loops, face, axial or min(3*pitch, size))
    flat = {}
    if face["kind"] == "plane":
        origin = np.array(face["origin"])
        u, v = _basis(face["normal"])
        for loop in loops:
            p = np.array([points[i] for i in loop]) - origin
            flat.update(zip(loop, np.column_stack((p @ u, p @ v))))
        def lift(uv):
            return origin + uv[:, :1] * u + uv[:, 1:] * v
    else:
        origin, axis = np.array(face["center"]), np.array(face["axis"])
        u, v = _basis(axis)
        for loop in loops:
            p = np.array([points[i] for i in loop]) - origin
            theta = np.unwrap(np.arctan2(p @ v, p @ u))
            flat.update(zip(loop, np.column_stack((theta * face["radius"], p @ axis))))
        def lift(uv):
            theta = uv[:, :1] / face["radius"]
            return origin + face["radius"]*(np.cos(theta)*u + np.sin(theta)*v) + uv[:, 1:]*axis
    gmsh.model.add("CAD face")
    try:
        cells, uv = _chart(gmsh, points, loops, flat, size, boundary_sizes)
        points.extend(lift(uv))
        return cells
    finally:
        gmsh.model.remove()


def _boundary_graph(points, xyz, tri, labels, sizing, charts, concave):
    groups = defaultdict(list)
    for a, b, start, end in _interfaces(tri, labels):
        i = sizing.owner(a, b, xyz[[start, end]])
        groups[a, b, i].append((start, end))
    boundary = defaultdict(list)
    sizes = {i: sizing.sizes.get(("face", i), sizing.size) for i in range(len(sizing.faces))}
    pitch = {}
    tracked = {}
    for (a, b, i), segments in groups.items():
        for chain in _paths(segments):
            if i is not None and a in charts and b in charts:
                sampled = _sample_edge(xyz[chain], sizing.edges[i], i, (a, b), sizing,
                                       a in concave or b in concave)
                if (i in sizing.counts and chain[0] == chain[-1] and
                        sizing.edges[i]["kind"] == "circle" and (a in sizing.holes or b in sizing.holes)):
                    # A complete rim has no physical start vertex. Use the same
                    # angular origin at both ends, independent of tessellation.
                    hole = a if a in sizing.holes else b
                    axis = np.asarray(sizing.faces[hole]["axis"])
                    u, v = _basis(axis)
                    center = sizing.edges[i]["center"]
                    turn = np.cross(sampled[0]-center, sampled[1]-center)
                    angle = np.sign(turn @ axis)*np.linspace(0., 2*pi, len(sampled))[:, None]
                    sampled = center + sizing.edges[i]["radius"]*(np.cos(angle)*u+np.sin(angle)*v)
                    points[chain[0]] = sampled[0]
                new = list(range(len(points), len(points)+len(sampled)-2))
                points.extend(sampled[1:-1])
                chain = [chain[0], *new, chain[-1]]
            if i in sizing.counts:
                if a not in charts or b not in charts or i in tracked:
                    raise ValueError("Exact distribution requires an unambiguous planar or cylindrical boundary.")
                tracked[i] = np.array([points[j] for j in chain])
            h = min(sizes[a], sizes[b], sizing.sizes.get(("edge", i), sizing.size))
            hole = next((j for j in (a, b) if j in sizing.holes), None)
            influences = [sizing.influence[k] for k in (("edge", i), ("face", a), ("face", b))
                          if k in sizing.influence] or [(None, sizing.growth)]
            for j, k in zip(chain, chain[1:]):
                local = sizing.clip(min(h, np.linalg.norm(points[j]-points[k])))
                if local <= 0:
                    raise ValueError("Coincident boundary nodes in the CAD surface.")
                if hole is None:
                    slope = min((sizing.size-local)/d if d and local < sizing.size else g-1.
                                for d, g in influences)
                    band = 0.
                else:
                    distance, growth = sizing.influence["face", hole]
                    slope, band = growth-1., distance or 0.
                for node in (j, k):
                    pitch[node] = min(pitch.get(node, (sizing.size, sizing.growth-1., 0.)), (local, slope, band))
                boundary[a].append((j, k))
                boundary[b].append((k, j))
    if tracked.keys() != sizing.counts.keys():
        raise ValueError("Could not locate every selected CAD edge on the analysis surface.")
    return boundary, pitch, tracked


def _inward(xyz, tri, face):
    a, b, c = xyz[tri[0]]
    return np.dot(np.cross(b-a, c-a), a-face["center"]) < 0


def _charts(xyz, tri, labels, faces):
    """A cylinder with a side penetration cannot be unrolled in one chart."""
    segments = defaultdict(list)
    for a, b, start, end in _interfaces(tri, labels):
        segments[a].append((start, end))
        segments[b].append((end, start))
    supported = {i for i, f in enumerate(faces) if f["kind"] == "plane"}
    for i, face in enumerate(faces):
        if face["kind"] != "cylinder":
            continue
        loops = list(_paths(segments[i]))
        if len(loops) == 1:
            supported.add(i)
        elif len(loops) == 2 and all(np.ptp(xyz[loop] @ face["axis"]) <= 1.e-6 for loop in loops):
            supported.add(i)
    return supported


class _VolumeSizing:
    """Use the surface targets in the volume with a continuous distance ramp."""
    def __init__(self, points, triangles, labels, sizing):
        self.ramps = []
        self.size = sizing.size
        self.lower = sizing.lower
        self.curved = sizing.spec.get("geometry") == "curved"
        self.volume = sizing.body["metrics"]["volume"]
        for (kind, i), h in sizing.sizes.items():
            if kind == "face":
                samples = points[np.unique(triangles[labels == i])]
            elif kind == "edge":
                samples = sizing.body["mesh"]["edges"][i]
            elif kind == "point":
                samples = [sizing.points[i]]
            else:
                continue
            self.add(samples, h, sizing.influence.get((kind, i), (None, sizing.growth)))
        for i, n in sizing.holes.items():
            radius = sizing.faces[i]["radius"]
            pitch = radius * 2*pi / n
            influence, growth = sizing.influence["face", i]
            # Surface triangles carry the exact circumferential spacing.
            # Relax into the volume over a finite band by default.
            area_size = np.sqrt(pitch * sizing.axial.get(i, min(3*pitch, self.size)))
            self.add(points[np.unique(triangles[labels == i])], area_size,
                     (None if influence else min(radius * 2, (self.size-area_size)/(growth-1)), growth),
                     band=influence or 0.)

    def add(self, samples, h, influence, band=0.):
        h = max(h, self.lower)
        if h >= self.size:
            return
        distance, growth = influence
        slope = (self.size-h)/distance if distance else growth-1.
        # Conservative bound on the number of near-minimum cells within
        # the influence of the supports. Avoid an unbounded native allocation.
        if min(self.volume/h**3, len(samples)*(band/h+1/slope)**3) > 1.e6:
            raise ValueError("Local volume mesh too large. Increase the size or reduce the influence distance.")
        self.ramps.append((cKDTree(samples), h, slope, band))

    def apply(self, gmsh):
        if not self.ramps:
            return
        def value(dim, tag, x, y, z, original):
            return min(self.size, *(h + slope * max(0., tree.query([x, y, z])[0]-band)
                                    for tree, h, slope, band in self.ramps))
        gmsh.option.setNumber("Mesh.MeshSizeMin", self.lower)
        gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
        gmsh.model.mesh.setSizeCallback(value)


def remesh(gmsh, xyz, tri, labels, sizing):
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.option.setNumber("General.NumThreads", 1)
    charts = _charts(xyz, tri, labels, sizing.faces)
    if len(charts) < len(sizing.faces) and (sizing.sag or sizing.sags or sizing.sizes):
        from .mesh_refine import refine
        xyz, tri, labels = refine(xyz, tri, labels, sizing, charts)
    points = list(xyz)
    concave = {i for i in charts if sizing.faces[i]["kind"] == "cylinder"
               and _inward(xyz, tri[labels == i], sizing.faces[i])}
    boundary, pitch, tracked = _boundary_graph(points, xyz, tri, labels, sizing, charts, concave)
    for i, point in sizing.points.items():
        distance, node = cKDTree(points).query(point)
        if distance < 1.e-7:
            h = sizing.sizes["point", i]
            slope = (sizing.size-h) / sizing.influence["point", i][0]
            pitch[node] = min(pitch.get(node, (sizing.size, sizing.growth-1., 0.)), (h, slope, 0.))
    patches = []
    for i, face in enumerate(sizing.faces):
        if i not in charts:
            patches.append(tri[labels == i])
            continue
        loops = []
        for path in _paths(boundary[i]):
            if path[0] != path[-1]:
                raise ValueError(f"CAD face F{i+1} has an open boundary.")
            loops.append(path[:-1])
        if not loops:
            raise ValueError(f"CAD face F{i+1} has no usable boundary.")
        if i in sizing.holes and i not in concave:
            raise ValueError("Hole Distribution requires a cylindrical hole, not a convex surface.")
        size = sizing.sizes.get(("face", i), sizing.size)
        sag = sizing.sags.get(("face", i), sizing.sag)
        if face["kind"] == "cylinder" and len(loops) == 1 and sag is not None:
            distance = min(sag, face["radius"])
            size = min(size, 2*np.sqrt(distance * (2*face["radius"] - distance)))
        if face["area"] / size**2 > 35000:
            raise ValueError(f"Mesh on F{i+1} too large. Increase the local size.")
        patches.append(_surface(gmsh, points, loops, face, size, pitch, sizing.axial.get(i)))
    labels = np.repeat(np.arange(len(patches)), [len(c) for c in patches])
    used, cells = np.unique(np.concatenate(patches).ravel(), return_inverse=True)
    points, cells = np.array(points)[used], cells.reshape(-1, 3)
    return points, cells, labels, tracked, _VolumeSizing(points, cells, labels, sizing)


def verify_distributions(points, triangles, sizing, tracked):
    """Measure corner counts after Gmsh, independently of its node numbering."""
    if not tracked:
        return []
    lookup = cKDTree(points)
    pairs = np.stack((triangles, triangles[:, [1, 2, 0]]), axis=2).reshape(-1, 2)
    edges = set(map(tuple, np.sort(pairs, axis=1)))
    reports = []
    for request in sizing.distributions:
        item = request.copy()
        counts = []
        for path in item.pop("paths"):
            count = 0
            for i in path:
                distances, nodes = lookup.query(tracked[i])
                segments = set(zip(np.minimum(nodes[1:], nodes[:-1]), np.maximum(nodes[1:], nodes[:-1])))
                if (distances.max() > 1.e-7 or not segments <= edges or len(segments) != sizing.counts[i]):
                    raise ValueError(f"{item['name']}: Mesher changed the requested edge distribution.")
                count += len(segments)
            counts.append(count)
        extra = int(not item["closed"])
        if any(n != item["divisions"] for n in counts):
            raise ValueError(f"{item['name']}: Final division count differs from the request.")
        reports.append(dict(item, counts=counts, corner_nodes=counts[0]+extra,
                            nodes=counts[0]*sizing.spec.get("order", 2)+extra))
    return reports
