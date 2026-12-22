"""Persistent part-local geometry references for rigid assembly constraints."""

import numpy as np

from .measurement import display_index, geometry, solid_target
from .measuregeom import unit
from .references import DIST_TOL


def make_target(node, path, snapshot, kind, index, *, mode="auto", part=None):
    """Capture an occurrence and a stable Part identity, never a viewport index."""
    target = dict(node=node, path=list(path), kind=kind, mode=mode)
    if kind in ("face", "edge", "point"):
        if not isinstance(index, (int, np.integer)) or not 0 <= index < len(snapshot["topology_keys"][kind]):
            raise ValueError("Select an existing element.")
        ref = solid_target(snapshot, kind, int(index))
        if "key" not in ref:
            raise ValueError("This element has no unique persistent reference. Select another element.")
        target.update(ref)
        # Face roles identify the producing feature and region, but a changed
        # profile may turn that region from a cylinder into a plane.
        if kind == "face":
            target["surface_type"] = geometry(None, snapshot, ref)["kind"]
    elif kind == "plane":
        target["name"] = index
    elif kind == "geometry":
        from .geohistory import sheet_signature
        target["id"] = index
        if part:
            if isinstance(part, dict):
                target.update({k: v for k, v in part.items() if k in ("face", "edge", "component", "role")})
            elif isinstance(part, (list, tuple)) and part[0] in ("face", "edge", "component"):
                target[part[0]] = part[1]
                if len(part) > 2:
                    target["role"] = part[2]
        if "face" in target or "edge" in target:
            target["signature"] = sheet_signature(snapshot["geometries"][index], target)
    elif kind != "node":
        raise ValueError("Select a component, point, line, axis, plane or analytic surface.")
    return target


def target_index(snapshot, target):
    """Resolve against the current visible snapshot for highlighting."""
    kind = target.get("kind", "node")
    if kind in ("face", "edge", "point"):
        if "key" not in target:
            raise ValueError("The constraint needs a persistent geometry reference.")
        return display_index(snapshot, target)
    if kind == "plane":
        return target["name"]
    if kind == "geometry":
        if target["id"] not in snapshot.get("geometries", {}):
            raise ValueError("The referenced ShapeSet element is missing.")
        return target["id"]
    return None


def _face_triangles(entity):
    mesh = entity.get("face_mesh")
    if not mesh:
        return None
    triangles = np.asarray(mesh["triangles"], int)
    if "native" in entity:
        triangles = triangles[np.asarray(mesh["triangle_face_ids"]) == entity["native"]["index"]]
    if not len(triangles):
        return None
    return np.asarray(mesh["points"], float)[triangles]


def resolve_target(target, parts, *, patch=False):
    """Resolve an exact primitive relative to its local Product occurrence.

    Request a finite patch only for checking contact extents after solving.
    Neither rendering nor tessellation is used to determine an axis or a plane.
    """
    from .assembly import matrix

    key = target["node"], tuple(target.get("path", ()))
    if key not in parts:
        raise ValueError("The referenced component is missing. Resolve its link or replace the selection.")
    part, snapshot, pose = parts[key]
    index = target_index(snapshot, target)
    if index is None:
        raise ValueError("Select geometry on the component.")
    g = geometry(part, snapshot, target)
    kind = g["kind"]
    if target.get("surface_type", kind) != kind:
        raise ValueError("The referenced face changed surface type. Select it again.")
    mode = target.get("mode", "auto").lower()
    if mode == "center" and kind not in ("circle", "arc", "sphere"):
        raise ValueError("Select a circular edge or spherical face for a center.")
    if mode == "axis" and kind not in ("circle", "arc", "cylinder"):
        raise ValueError("Select a circular edge or cylindrical face for an axis.")
    direction, triangles, radius = None, None, 0.
    if kind == "point":
        origin = center = g["point"]
    elif kind == "line":
        if target["kind"] == "edge":
            # Native edge traversal may reverse after a Part edit. Use the
            # same ordered intersection of supporting planes as Sketcher.
            from .external import source_geometry
            g = source_geometry(snapshot, "edge", index)
        a, b = np.asarray(g["points"], float)[[0, -1]]
        origin = center = (a + b) / 2
        direction = unit(b - a)
    elif kind in ("circle", "arc"):
        origin = center = g["center"]
        if mode in ("center", "point"):
            kind = "point"
        else:
            kind = "line"
            direction = unit(g["normal"])
    elif kind in ("plane", "surface") and "normal" in g:
        kind = "plane"
        direction = unit(g["normal"])
        origin = g["origin"] if "origin" in g else g["centroid"]
        center = g.get("centroid", origin)
        if patch:
            triangles = _face_triangles(g)
    elif kind in ("cylinder", "sphere"):
        radius = float(g["radius"])
        origin = center = g["center"]
        if kind == "cylinder":
            direction = unit(g["axis"])
            if mode in ("axis", "line"):
                kind = "line"
        elif mode in ("center", "point"):
            kind = "point"
        if patch:
            triangles = _face_triangles(g)
    else:
        raise ValueError("Choose a point, straight edge, circular edge, plane, cylinder or sphere.")
    choices = dict(point=("point", "center"), line=("axis", "line"), plane=("plane", "surface"),
                   cylinder=("surface",), sphere=("surface",))
    if mode != "auto" and mode not in choices[kind]:
        raise ValueError("The selected geometry no longer supports the chosen reference type.")
    transform = matrix(pose)
    r, t = transform[:3, :3], transform[:3, 3]
    return dict(kind=kind, origin=r @ origin + t, centroid=r @ center + t,
                direction=None if direction is None else r @ direction, radius=radius,
                area=float(g.get("area", 0.)),
                triangles=None if triangles is None else triangles @ r.T + t)


def _plane_overlap(a, b, normal):
    """A separating-axis test on the trimmed faces, including any inner holes."""
    u = unit(np.cross(normal, np.eye(3)[np.argmin(abs(normal))]))
    basis = np.column_stack((u, np.cross(normal, u)))
    a, b = a @ basis, b @ basis
    if len(a) > len(b):
        a, b = b, a
    lo, hi = b.min(axis=1), b.max(axis=1)
    for tri in a:
        hits = b[np.all((hi + DIST_TOL >= tri.min(axis=0)) & (lo - DIST_TOL <= tri.max(axis=0)), axis=1)]
        if not len(hits):
            continue
        edges = np.concatenate((np.broadcast_to(np.roll(tri, 1, 0) - tri, hits.shape),
                                np.roll(hits, 1, 1) - hits), axis=1)
        axes = edges[..., ::-1] * [1., -1.]
        left, right = tri @ axes.transpose(0, 2, 1), hits @ axes.transpose(0, 2, 1)
        gap = np.maximum(left.min(axis=1) - right.max(axis=1), right.min(axis=1) - left.max(axis=1))
        if np.any(np.all(gap <= DIST_TOL * np.linalg.norm(axes, axis=2), axis=1)):
            return True
    return False


def _on_face(triangles, point, direction):
    """Whether a ray from the center hits a trimmed spherical patch."""
    a, b, c = (triangles - point).transpose(1, 0, 2)
    signs = np.column_stack([np.cross(x, y) @ direction for x, y in ((a, b), (b, c), (c, a))])
    inside = np.all(signs >= -1.e-10, axis=1) | np.all(signs <= 1.e-10, axis=1)
    return np.any(inside & ((a + b + c) @ direction > 0))


def _intervals(triangles, point, direction, normal, radial=False):
    """Intervals on a line inside a plane, or a cylinder at a radial direction."""
    local = triangles - point
    if radial:
        local = local[np.max(local @ normal, axis=1) > 0.]
    across = local @ np.cross(direction, normal)
    along = local @ direction
    other = np.roll(across, 1, 1)
    delta = other - across
    fraction = np.divide(-across, delta, out=np.zeros_like(across), where=abs(delta) > 1.e-12)
    crosses = (np.minimum(across, other) <= DIST_TOL) & (np.maximum(across, other) >= -DIST_TOL)
    values = along + np.clip(fraction, 0., 1.) * (np.roll(along, 1, 1) - along)
    return np.column_stack((np.min(np.where(crosses, values, np.inf), axis=1),
                            np.max(np.where(crosses, values, -np.inf), axis=1)))[crosses.any(axis=1)]


def contact_overlap(a, b, internal=False):
    """Advisory extent check after solving analytic surface tangency."""
    if a["triangles"] is None or b["triangles"] is None:
        return True
    ka, kb = a["kind"], b["kind"]
    if kb == "plane" and ka != "plane":
        return contact_overlap(b, a, internal)
    ta, tb = a["triangles"], b["triangles"]
    p, q = a["origin"], b["origin"]
    u, v = a["direction"], b["direction"]
    if ka == kb == "plane":
        return _plane_overlap(ta, tb, u)
    if ka == "plane":
        towards = -u if (q - p) @ u > 0 else u
        witness = q + towards * b["radius"]
        if kb == "sphere":
            return _on_face(tb, q, towards) and _on_face(ta, witness - u, u)
        first = _intervals(ta, q, v, towards)
        second = _intervals(tb, q, v, towards, radial=True)
    else:
        radial = q - p
        if ka == "cylinder":
            radial = radial - (radial @ u) * u
        if np.linalg.norm(radial) < DIST_TOL:
            if ka == "sphere":
                return True
            x, y = ta @ u, tb @ u
            return min(x.max(), y.max()) + DIST_TOL >= max(x.min(), y.min())
        d = unit(radial)
        side_a = -d if internal and a["radius"] < b["radius"] else d
        side_b = d if internal and a["radius"] > b["radius"] else -d
        if ka == "sphere":
            return _on_face(ta, p, side_a) and _on_face(tb, q, side_b)
        first = _intervals(ta, p, u, side_a, radial=True)
        second = _intervals(tb, q, u, side_b, radial=True) + (q - p) @ u
    return any(np.any((second[:, 0] <= hi + DIST_TOL) & (second[:, 1] >= lo - DIST_TOL))
               for lo, hi in first)
