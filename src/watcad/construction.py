"""Evaluate associative 3D construction geometry at a single history step.

Only plain data leaves the worker. Points are in mm, angles are in degrees
and frames are right handed. Meshes and polylines are for display only.
"""

import math

import numpy as np
from scipy.optimize import minimize_scalar

from .geohistory import CURVES, SURFACES
from .measuregeom import _basis
from .references import ANGLE_TOL, DIST_TOL, PLANES, fixed_frame

_EPS = 1.e-10


def _xyz(value):
    a = np.asarray(value, float)
    if a.shape != (3,) or not np.isfinite(a).all():
        raise ValueError("Expected three finite coordinates.")
    return a


def _number(value):
    if isinstance(value, bool) or not math.isfinite(value):
        raise ValueError("Enter a finite number.")
    return float(value)


def _unit(a, reason="The selected direction is undefined."):
    a = _xyz(a)
    mag = np.linalg.norm(a)
    if not math.isfinite(mag) or mag < _EPS:
        raise ValueError(reason)
    return a / mag


def _axes(f):
    return tuple(_xyz(f[key]) for key in ("o", "u", "v"))


def _normal(frame):
    _, u, v = _axes(frame)
    return _unit(np.cross(u, v))


def _frame(o, normal, hint=None):
    n = _unit(normal, "The references do not define a unique plane.")
    # Prefer world X unless its projection vanishes. A deterministic H axis
    # prevents tiny normal changes from interchanging H and V on XY planes.
    for x in (hint, [1, 0, 0], [0, 1, 0]):
        if x is None:
            continue
        u = _xyz(x)
        projected = u - n * (n @ u)
        if np.linalg.norm(projected) > ANGLE_TOL:
            u = _unit(projected)
            return dict(o=_xyz(o).tolist(), u=u.tolist(), v=np.cross(n, u).tolist())
    raise ValueError("Could not orient the plane.")


def _rotate(vector, axis, angle):
    t = math.radians(_number(angle))
    axis = _unit(axis)
    return (vector * math.cos(t) + np.cross(axis, vector) * math.sin(t)
            + axis * (axis @ vector) * (1 - math.cos(t)))


def keep_frame(frame, basis_hint):
    """Transport the previous H axis through the minimum rotation of the normal.

    An arbitrarily chosen global reference direction has a seam, e.g. on a
    cylinder as its normal passes through world X. Carrying H across that seam
    keeps sketches on the plane continuous when a parameter changes.
    """
    if basis_hint is None:
        return frame
    fixed_frame({"isolated": basis_hint})
    n, before = _normal(frame), _normal(basis_hint)
    h = _unit(basis_hint["u"])
    axis = np.cross(before, n)
    sine = np.linalg.norm(axis)
    if sine > _EPS:
        h = _rotate(h, axis, math.degrees(math.atan2(sine, before @ n)))
    return _frame(frame["o"], n, h)


def isolate(value):
    """Recover independent, editable inputs without using display samples."""
    kind = value["kind"]
    if "components" in value:
        # A derived feature has its own defining command. Replacing just its
        # parameters with a primitive would leave a mismatched history entry.
        return None
    if kind == "Point":
        return dict(method="coordinates", **dict(zip("xyz", value["point"])))
    if kind == "Plane":
        f = value["frame"]
        n = _normal(f)
        return dict(method="equation", a=float(n[0]), b=float(n[1]), c=float(n[2]),
                    d=float(n @ f["o"]), basis_hint={k: list(f[k]) for k in ("o", "u", "v")})
    if kind == "Line":
        return dict(method="two_points", points=[list(p) for p in value["points"]])
    if kind in ("Circle", "Arc"):
        frame = {k: list(value["frame"][k]) for k in ("o", "u", "v")}
        plane = {"isolated": {"kind": "Plane", "frame": frame}}
        params = dict(method="center_radius", plane=plane, center=list(frame["o"]), radius=value["radius"])
        if kind == "Arc":
            params.update(start=value["start"], end=value["end"])
        return params
    if kind in ("Extrude", "Revolve", "Fill"):
        # Keep analytic input curves, including interpolation constraints.
        # Mesh triangles are unsuitable for rebuilding editable sheets.
        spec = value.get("definition")
        if not spec:
            return None
        profile = []
        for curve in spec["curves"]:
            source = dict(kind="Spline", spec=curve) if curve["kind"] == "Spline" else curve
            profile.append({"isolated": {"kind": curve["kind"], "params": isolate(source)}})
        params = {"profile": profile}
        if kind == "Extrude":
            params.update(direction=spec["direction"], length=spec["length"])
        if kind == "Revolve":
            o, d = spec["axis"]["o"], spec["axis"]["d"]
            line = {"method": "two_points", "points": [o, np.add(o, d).tolist()]}
            params.update(axis={"isolated": {"kind": "Line", "params": line}},
                          reverse=spec["angle"] < 0, angle=abs(spec["angle"]))
        return params
    if kind == "Spline":
        spec = value.get("interpolation") or value.get("spec")
        if spec is None:
            return None
        params = dict(points=[list(p) for p in spec["points"]], closed=spec["closed"])
        for side in ("start", "end"):
            key = side + "_tangent"
            if key in spec:
                params[key] = _unit(spec[key]).tolist()
                params[side + "_strength"] = float(np.linalg.norm(spec[key]))
        return params
    return None


def _fit(points, *, strict=False):
    pts = np.asarray(points)
    if len(pts) < 3:
        raise ValueError("Select at least three points.")
    o = pts.mean(axis=0)
    _, s, vh = np.linalg.svd(pts-o, full_matrices=False)
    if s[1] - s[2] < DIST_TOL:
        raise ValueError("The points do not define a unique plane.")
    if strict and abs((pts-o) @ vh[-1]).max() > DIST_TOL:
        raise ValueError("The curve must be planar.")
    normal = vh[-1]
    # SVD signs are arbitrary. Orient by the order of the input points.
    for a, b in zip(pts[1:-1], pts[2:]):
        area = np.cross(a-pts[0], b-pts[0]) @ normal
        if abs(area) > DIST_TOL**2:
            return _frame(o, normal if area > 0 else -normal, a-pts[0])
    raise ValueError("The points are collinear.")


def _line_pair(lines):
    (o, u), (p, v) = lines
    n = np.cross(u, v)
    if np.linalg.norm(n) < ANGLE_TOL:
        return o, u, v, np.cross(u, p-o)
    if abs((p-o) @ _unit(n)) > DIST_TOL:
        raise ValueError("The selected lines are skew. Select coplanar lines.")
    intersection = o + u * (np.cross(p-o, v) @ n) / (n @ n)
    return intersection, u, v, n


def _circular(kind, frame, radius, start=0., end=360.):
    radius, start, end = map(_number, (radius, start, end))
    if radius < DIST_TOL or not ANGLE_TOL < abs(end-start) <= 360.:
        raise ValueError("Use a positive radius and a sweep of up to 360 degrees.")
    o, u, v = _axes(frame)
    count = max(3, math.ceil(abs(end-start)/2) + 1)
    t = np.radians(np.linspace(start, end, count))
    xyz = o + radius * (np.column_stack((np.cos(t), np.sin(t))) @ np.array([u, v]))
    return dict(kind=kind, frame=frame, radius=radius, start=start, end=end,
                center=o.tolist(), normal=np.cross(u, v).tolist(), points=xyz.tolist(),
                length=radius * abs(math.radians(end-start)))


def _line(a, b):
    length = math.dist(a, b)
    if length < DIST_TOL:
        raise ValueError("A line needs two distinct points.")
    return dict(kind="Line", points=[_xyz(a).tolist(), _xyz(b).tolist()], length=length)


def _fraction(t):
    t = _number(t)
    if not 0. <= t <= 1.:
        raise ValueError("Select a position within the curve or surface.")
    return t


def _sample(g, t):
    """Return position and unit tangent at normalized arc length t."""
    t = _fraction(t)
    if g["kind"] == "Composite":
        remaining = t * g["length"]
        for section in g["parts"]:
            if remaining <= section["length"]:
                return _sample(section, remaining / section["length"])
            remaining -= section["length"]
        return _sample(g["parts"][-1], 1.)
    if g["kind"] == "Line":
        a, b = map(_xyz, g["points"])
        return a + t * (b-a), _unit(b-a)
    if g["kind"] in ("Circle", "Arc"):
        o, u, v = _axes(g["frame"])
        sweep = g["end"] - g["start"]
        angle = math.radians(g["start"] + t * sweep)
        c, s = math.cos(angle), math.sin(angle)
        return o + g["radius"] * (u*c + v*s), (v*c-u*s) * np.sign(sweep)
    if g["kind"] == "Spline":
        from . import _watcad_native
        sample = _watcad_native.spline_sample(g["spec"], t)
        return _xyz(sample["point"]), _unit(sample["tangent"])
    raise ValueError("Select a supported curve.")


def _ratio(g, p):
    if "distance" in p:
        return _fraction(_number(p["distance"]) / g["length"])
    return _fraction(p.get("ratio", .5))


def _minima(g, score):
    """Bracket candidates, then refine against the analytic or kernel curve."""
    count = max(32, len(g.get("spec", {}).get("points", ())) * 8)
    ts = np.linspace(0., 1., count+1)
    values = [score(t) for t in ts]
    yield 0.
    for i in range(1, count):
        if values[i-1] >= values[i] <= values[i+1]:
            yield minimize_scalar(score, bounds=(ts[i-1], ts[i+1]),
                                  method="bounded", options={"xatol": 1.e-12}).x
    yield 1.


def _at(g, point):
    def distance(t):
        return math.dist(_sample(g, t)[0], point)

    if g["kind"] == "Line":
        a, b = map(_xyz, g["points"])
        t = np.clip((point-a) @ (b-a) / (g["length"]**2), 0., 1.)
    elif g["kind"] in ("Circle", "Arc"):
        o, u, v = _axes(g["frame"])
        a = math.degrees(math.atan2((point-o) @ v, (point-o) @ u))
        sweep = g["end"] - g["start"]
        t = ((a-g["start"]) * np.sign(sweep)) % 360. / abs(sweep)
        if t > 1:
            t = min((0., 1.), key=distance)
    else:
        t = min(_minima(g, distance), key=distance)
    if distance(t) > DIST_TOL:
        raise ValueError("The reference point must lie on the curve.")
    return _sample(g, t)[1]


def _solution(p, size):
    index = p.get("solution", 1)
    if index not in range(1, size+1):
        raise ValueError(f"Select one of the {size} available solutions.")
    return int(index)-1


def _tangent_point(g, d, p):
    if g["kind"] == "Line":
        raise ValueError("A straight line has no unique tangency point.")

    def error(t):
        return np.linalg.norm(np.cross(_sample(g, t)[1], d))

    if g["kind"] in ("Circle", "Arc"):
        _, u, v = _axes(g["frame"])
        a = math.degrees(math.atan2(-(d @ u), d @ v))
        sweep = g["end"] - g["start"]
        candidates = sorted(((x - g["start"]) * np.sign(sweep)) % 360. / abs(sweep)
                            for x in (a, a+180.))
    else:
        candidates = _minima(g, error)
    solutions = []
    for t in candidates:
        if t > 1 + _EPS:
            continue
        t = min(1., t)
        if error(t) < ANGLE_TOL:
            x = _sample(g, t)[0]
            if not any(math.dist(x, q) < DIST_TOL for q in solutions):
                solutions.append(x)
    if not solutions:
        raise ValueError("No tangent parallel to this direction was found.")
    return solutions[_solution(p, len(solutions))]


def _solid(snapshot, ref):
    from .measurement import geometry, display_index
    if "key" not in ref:
        raise ValueError("Select a face, edge or vertex with a persistent reference.")
    g = geometry(None, snapshot, ref)
    kind = g["kind"]
    if ref["kind"] == "face":
        f = snapshot["faces"][display_index(snapshot, ref)]
        result = dict(kind="Face", spec=dict(kind="Extract", face=g["native"]["index"]),
                      body=ref["body"], surface_type=kind)
        if f["planar"]:
            result["frame"] = f["frame"]
        for k in ("axis", "center", "radius"):
            if k in g:
                result[k] = g[k]
        return result
    if kind == "point":
        return dict(kind="Point", point=g["point"])
    if kind == "line":
        return _line(*g["points"])
    if kind in ("arc", "circle"):
        o, u, v, stop = _basis(g)
        return _circular(kind.title(), _frame(o, np.cross(u, v), u), g["radius"], 0.,
                         min(360., math.degrees(stop)))
    if ref["kind"] == "edge" and ref["body"] in snapshot.get("exports", {}):
        from .shapeops import _solid_edge, _edge_curve
        resolver = _Resolver({}, snapshot)
        source, edge = _solid_edge(resolver, ref)
        return _edge_curve(resolver, source, edge)
    raise ValueError("Select a straight or circular edge.")


def _sketch_curves(snapshot, ref):
    from .sketch import materialize
    sid = ref["sketch"]
    sketch = snapshot["sketches"][sid]
    frame = snapshot["frames"][sid]
    o, u, v = _axes(frame)

    def world(xy):
        return o + np.asarray(xy) @ np.array([u, v])

    entities = materialize(sketch) if sketch.get("version") == 2 else sketch["entities"]
    for e in entities:
        if "entity" in ref:
            if e["id"] != ref["entity"]:
                continue
        elif e.get("construction"):
            continue
        if e["kind"] in ("circle", "arc"):
            f = dict(frame, o=world(e["center"]).tolist())
            yield _circular(e["kind"].title(), f, e["radius"],
                            math.degrees(e.get("start", 0)), math.degrees(e.get("end", math.tau)))
        elif e["kind"] in ("line", "rectangle", "profile"):
            pts = world(e["points"])
            if e["kind"] != "line":
                pts = np.vstack((pts, pts[0]))
            for a, b in zip(pts, pts[1:]):
                yield _line(a, b)


class _Resolver:
    def __init__(self, geometries, snapshot):
        self.geometries = geometries
        self.snapshot = snapshot

    def get(self, ref):
        if isinstance(ref, str):
            ref = {"plane": ref} if ref in PLANES else {"global": ref}
        if not isinstance(ref, dict):
            raise ValueError("Select a geometry reference.")
        if "geometry" in ref:
            key = ref["geometry"]
            if key not in self.geometries:
                raise ValueError("The referenced geometry is missing or occurs later in history.")
            g = self.geometries[key]
            if "component" in ref or "edge" in ref:
                from .shapeops import subelement
                g = subelement(self, g, ref)
            if g["kind"] in SURFACES:
                index = ref.get("face", 0)
                if type(index) is not int or not 0 <= index < len(g["faces"]):
                    raise ValueError("Select an existing surface patch.")
                if "face" in ref or len(g["faces"]) == 1:
                    patch = g["faces"][index]
                    g = dict(g, patch=index, surface_type=patch["kind"])
                    for field in ("frame", "center", "axis", "radius"):
                        if field in patch:
                            g[field] = patch[field]
            return g
        if "solid" in ref:
            return dict(kind="Solid", body=ref["solid"],
                        spec=dict(kind="Solid", solid=self.snapshot["exports"][ref["solid"]]["data"]))
        if "global" in ref:
            name = ref["global"]
            if name not in ("X", "Y", "Z"):
                raise ValueError("Select the X, Y or Z axis.")
            return _line(np.zeros(3), np.eye(3)["XYZ".index(name)])
        if "plane" in ref and isinstance(ref["plane"], str):
            return dict(kind="Plane", frame=PLANES[ref["plane"]])
        if ref.get("kind") in ("face", "edge", "point"):
            return _solid(self.snapshot, ref)
        if "sketch" in ref:
            paths = list(_sketch_curves(self.snapshot, ref))
            if len(paths) == 1:
                return paths[0]
            raise ValueError("Select one curve from the sketch.")
        if "isolated" in ref:
            g = ref["isolated"]
            if isinstance(g, dict) and g.get("kind") == "Plane":
                fixed_frame({"isolated": g["frame"]})
                return g
            if isinstance(g, dict) and g.get("kind") in CURVES:
                return resolve(g, {}, {})
            raise ValueError("Unsupported isolated geometry.")
        raise ValueError("Select a geometry reference.")

    def point(self, ref):
        if isinstance(ref, (list, tuple, np.ndarray)):
            return _xyz(ref)
        if isinstance(ref, dict):
            if "surface" in ref:
                return self.make_point(dict(ref, method="on_surface"))
            if "plane" in ref:
                return self.make_point(dict(ref, method="on_plane"))
        g = self.get(ref)
        if g["kind"] == "Point":
            return _xyz(g["point"])
        role = ref.get("role") if isinstance(ref, dict) else None
        if role in ("start", "end") and g["kind"] in CURVES:
            return _xyz(g["points"][0 if role == "start" else -1])
        if role == "center" and "center" in g:
            return _xyz(g["center"])
        raise ValueError("Select a point or vertex.")

    def plane(self, ref):
        g = self.get(ref)
        if g["kind"] in ("Plane", "Face", *SURFACES) and g.get("frame"):
            return g["frame"]
        raise ValueError("Select a plane or a planar face.")

    def curve(self, ref):
        g = self.get(ref)
        if g["kind"] == "Composite":
            from .shapeops import _curves
            if len(g.get("components", ())) > 1:
                raise ValueError("Select one continuous contour in the 3D view.")
            return dict(g, points=[x for c in _curves(g) for x in c["points"]])
        if g["kind"] not in CURVES:
            raise ValueError("Select a line, circle, arc or spline.")
        return g

    def axis(self, ref):
        g = self.get(ref)
        if g["kind"] == "Line":
            a, b = map(_xyz, g["points"])
            return a, _unit(b-a)
        if "axis" in g and "center" in g:
            return _xyz(g["center"]), _unit(g["axis"])
        raise ValueError("Select a line or an axis.")

    def direction(self, ref):
        if isinstance(ref, (list, tuple, np.ndarray)):
            return _unit(ref)
        g = self.get(ref)
        if g.get("frame"):
            return _normal(g["frame"])
        return self.axis(ref)[1]

    def _sheet_spec(self, g):
        if g["kind"] not in ("Face", *SURFACES):
            raise ValueError("Select a surface or a face.")
        spec = g["spec"]
        if g["kind"] == "Face":
            payload = self.snapshot["exports"][g["body"]]
            return dict(spec, solid=payload["data"])
        return spec

    def locate_pick(self, params):
        """Turn a 3D click into editable local coordinates once, at creation."""
        from . import _watcad_native
        point = _xyz(params.pop("picked_xyz"))
        if "surface" in params:
            g = self.get(params["surface"])
            if g["kind"] != "Plane":
                sample = _watcad_native.surface_sample(
                    self._sheet_spec(g), point=point.tolist(), face=params.get("face", g.get("patch", 0)))
                params["u"], params["v"] = np.clip(sample["uv"], 0., 1.).tolist()
                return
            params["plane"] = params.pop("surface")
            for key in ("u", "v", "face"):
                params.pop(key, None)
            if "method" in params:
                params["method"] = "on_plane"
        o, u, v = _axes(self.plane(params["plane"]))
        params.update(h=float((point-o) @ u), v=float((point-o) @ v))

    def _surface(self, p, point=None):
        from . import _watcad_native
        g = self.get(p["surface"])
        face = p.get("face", g.get("patch", 0))
        if point is None and "picked_xyz" in p:
            point = _xyz(p["picked_xyz"])
        if g["kind"] == "Plane":
            o, u, v = _axes(g["frame"])
            n = _normal(g["frame"])
            if point is not None:
                return point - n * ((point-o) @ n), n
            return o + u*_number(p["u"]) + v*_number(p["v"]), n
        spec = self._sheet_spec(g)
        if point is not None:
            result = _watcad_native.surface_sample(spec, point=point.tolist(), face=face)
        else:
            uv = [_fraction(p[k]) for k in ("u", "v")]
            result = _watcad_native.surface_sample(spec, uv=uv, face=face)
        return _xyz(result["point"]), _unit(result["normal"])

    def _surface_normal(self, p, point):
        x, n = self._surface(p, point)
        if math.dist(x, point) > DIST_TOL:
            raise ValueError("The reference point must lie on the selected surface.")
        return n

    def make_point(self, p):
        method = p.get("method", "coordinates")
        if method == "coordinates":
            origin = self.point(p["origin"]) if "origin" in p else np.zeros(3)
            return origin + _xyz([p.get(k, 0.) for k in "xyz"])
        if method == "on_curve":
            curve = self.curve(p["curve"])
            return _sample(curve, _ratio(curve, p))[0]
        if method == "on_plane":
            f = self.plane(p["plane"])
            o, u, v = _axes(f)
            if "picked_xyz" in p:
                x = _xyz(p["picked_xyz"])
                n = _normal(f)
                return x - n * (n @ (x-o))
            return o + _number(p["h"])*u + _number(p["v"])*v
        if method == "on_surface":
            return self._surface(p, self.point(p["point"]) if "point" in p else None)[0]
        if method == "center":
            g = self.get(p["curve"])
            if "center" not in g or g.get("surface_type") == "cylinder":
                raise ValueError("Select a circle, an arc or a sphere.")
            return _xyz(g["center"])
        if method == "tangent":
            return _tangent_point(self.curve(p["curve"]), self.direction(p["direction"]), p)
        if method == "between":
            a, b = map(self.point, p["points"])
            return a + (b-a)*_number(p.get("ratio", .5))
        raise ValueError("Unknown point creation method.")

    def make_plane(self, p):
        method = p.get("method", "offset")
        sign = -1 if p.get("reverse") else 1
        if method in ("offset", "parallel", "angle"):
            f = self.plane(p["plane"])
            o, u, v = _axes(f)
            n = _normal(f)
            if method == "angle":
                a, d = self.axis(p["axis"])
                # The hinge direction lies in both the new and reference
                # planes, and the selected line fixes the new plane's origin.
                if p.get("project"):
                    a = a - n*(n @ (a-o))
                    d = _unit(d - n*(n @ d), "The projected axis collapses to a point.")
                elif abs(n @ d) > ANGLE_TOL:
                    raise ValueError("Use a parallel rotation axis or project it on the plane.")
                angle = sign * _number(p["angle"])
                return _frame(a, _rotate(n, d, angle), _rotate(u, d, angle))
            if method == "offset":
                o = o + sign*_number(p["offset"])*n
            else:
                o = self.point(p["point"])
            return _frame(o, n, u)
        if method == "three_points":
            a, b, c = map(self.point, p["points"])
            return _frame(a, np.cross(_unit(b-a), _unit(c-a)), b-a)
        if method == "two_lines":
            o, u, _, n = _line_pair(list(map(self.axis, p["lines"])))
            return _frame(o, n, u)
        if method == "point_line":
            a, d = self.axis(p["line"])
            point = self.point(p["point"])
            return _frame(point, np.cross(d, point-a), d)
        if method == "planar_curve":
            g = self.curve(p["curve"])
            if g.get("frame"):
                return g["frame"]
            return _fit(g["points"], strict=True)
        if method == "normal":
            g = self.curve(p["curve"])
            if "point" in p:
                x = self.point(p["point"])
                t = _at(g, x)
            else:
                x, t = _sample(g, _ratio(g, p))
            return _frame(x, t)
        if method == "tangent":
            o = self.point(p["point"])
            return _frame(o, self._surface_normal(p, o))
        if method == "equation":
            v = _xyz([p[k] for k in "abc"])
            n = _unit(v, "At least one of A, B, C must be nonzero.")
            base = _xyz(p["basis_hint"]["o"]) if "basis_hint" in p else np.zeros(3)
            return _frame(base + n * (_number(p["d"])/np.linalg.norm(v) - n @ base), n)
        if method == "mean":
            return _fit([self.point(x) for x in p["points"]])
        if method == "between":
            f1, f2 = map(self.plane, p["planes"])
            o, u, _ = _axes(f1)
            target = _xyz(f2["o"])
            n, m = _normal(f1), _normal(f2)
            t = _number(p.get("ratio", .5))
            if n @ m < -ANGLE_TOL:
                m = -m
            axis = np.cross(n, m)
            if np.linalg.norm(axis) < ANGLE_TOL:
                return _frame(o + n * (n @ (target-o))*t, n, u)
            # Rotate about the actual intersection of both infinite planes.
            origin = o + np.cross(axis, n) * ((target-o) @ m) / (axis @ axis)
            angle = math.degrees(math.atan2(np.linalg.norm(axis), n @ m))
            if p.get("reverse"):
                angle -= 180.
            return _frame(origin, _rotate(n, axis, t * angle), _rotate(u, axis, t * angle))
        raise ValueError("Unknown plane creation method.")

    def make_line(self, p):
        method = p.get("method", "two_points")
        length = 20.
        if method == "two_points":
            a, b = map(self.point, p["points"])
            d, length = _unit(b-a, "Select two distinct points."), math.dist(b, a)
        elif method == "bisector":
            a, u, v, n = _line_pair(list(map(self.axis, p["lines"])))
            if np.linalg.norm(np.cross(u, v)) < ANGLE_TOL:
                raise ValueError("Select two intersecting lines.")
            d = _unit(u-v if _solution(p, 2) else u+v)
        elif method in ("point_direction", "normal", "angle", "tangent"):
            a = self.point(p["point"])
            if method == "point_direction":
                d = self.direction(p["direction"])
            elif method == "normal":
                d = self._surface_normal(p, a)
            else:
                d = _at(self.curve(p["curve"]), a)
                if method == "angle":
                    f = self.plane(p["plane"])
                    n = _normal(f)
                    if abs(d @ n) > ANGLE_TOL or abs((a-f["o"]) @ n) > DIST_TOL:
                        raise ValueError("The point and tangent must lie in the support plane.")
                    d = _rotate(d, n, p["angle"])
        else:
            raise ValueError("Unknown line creation method.")
        if p.get("reverse"):
            d = -d
        end = _number(p.get("end", length))
        if "upto" in p:
            ref = p["upto"]
            if isinstance(ref, dict) and self.get(ref)["kind"] == "Point":
                target = self.point(ref)
                end = (target-a) @ d
                if math.dist(target, a + end*d) > DIST_TOL:
                    raise ValueError("The limiting point must lie on the line.")
            else:
                f = self.plane(ref)
                n = _normal(f)
                if abs(d @ n) < ANGLE_TOL:
                    raise ValueError("The line is parallel to the limiting plane.")
                end = (f["o"]-a) @ n / (d @ n)
        start = -end if p.get("symmetric") else _number(p.get("start", 0))
        return _line(a + start*d, a + end*d)

    def make_circle(self, kind, p):
        method = p.get("method", "center_radius")
        start, end = 0., 360.
        if kind == "Arc":
            start, end = _number(p.get("start", 0)), _number(p.get("end", 90))
        if method == "three_points":
            a, b, c = map(self.point, p["points"])
            ab, ac = b-a, c-a
            n = _unit(np.cross(_unit(ab), _unit(ac)),
                      "A circle needs three non-collinear points.")
            delta = np.linalg.solve([ab, ac, n], [ab @ ab / 2., ac @ ac / 2., 0.])
            o = a + delta
            frame = _frame(o, n, a-o)
            radius = np.linalg.norm(delta)
            if kind == "Arc":
                _, u, v = _axes(frame)
                # First point starts the arc and the second lies on the
                # positive sweep to the third, including major arcs.
                end = math.degrees(math.atan2((c-o) @ v, (c-o) @ u)) % 360.
                start = 0.
        elif method == "center_axis":
            o = self.point(p["center"])
            frame = _frame(o, self.direction(p["axis"]))
            radius = _number(p["radius"])
        elif method in ("center_point", "center_radius", "two_points_radius"):
            support = self.plane(p["plane"])
            origin, u, _ = _axes(support)
            n = _normal(support)
            if method == "two_points_radius":
                a, b = map(self.point, p["points"])
                radius = _number(p["radius"])
                chord = b-a
                d = np.linalg.norm(chord)
                if radius < d/2 or d < DIST_TOL:
                    raise ValueError("Use distinct points separated by at most the diameter.")
                if abs(chord @ n) > DIST_TOL:
                    raise ValueError("The two points must lie in the support plane.")
                side = np.cross(n, chord/d)
                h = math.sqrt(max(0., radius**2 - (d/2)**2))
                o = (a+b)/2 + (-h if _solution(p, 2) else h)*side
                u = a-o
                if kind == "Arc" and "end" not in p:
                    start = 0.
                    end = math.degrees(math.atan2(np.cross(u, b-o) @ n, u @ (b-o))) % 360.
            else:
                o = self.point(p["center"])
                if method == "center_point":
                    u = self.point(p["point"])-o
                    if abs(u @ n) > DIST_TOL:
                        raise ValueError("The point must lie in the support plane.")
                    radius = np.linalg.norm(u)
                else:
                    radius = _number(p["radius"])
            if abs((o-origin) @ n) > DIST_TOL:
                raise ValueError("The center must lie in the support plane.")
            frame = _frame(o, n, u)
        else:
            raise ValueError("Unknown circle creation method.")
        return _circular(kind, frame, radius, start, end)

    def make_spline(self, p):
        from . import _watcad_native
        pts = [self.point(x).tolist() for x in p["points"]]
        closed = bool(p.get("closed", False))
        if closed and len(pts) > 1 and math.dist(pts[0], pts[-1]) < DIST_TOL:
            pts.pop()
        if len(pts) < 3 or any(math.dist(a, b) < DIST_TOL for a, b in zip(pts, pts[1:])):
            raise ValueError("A spline needs three or more points. Avoid consecutive duplicates.")
        spec = dict(kind="Spline", points=pts, closed=closed)
        for side in ("start", "end"):
            key = side + "_tangent"
            if key in p:
                strength = _number(p.get(side + "_strength", 1.))
                if abs(strength) < _EPS:
                    raise ValueError("Use a nonzero tangent strength.")
                spec[key] = (self.direction(p[key])*strength).tolist()
        return dict(_watcad_native.spline3d(spec), kind="Spline", spec=spec, interpolation=spec, closed=closed)

    def _profile(self, profile):
        refs = profile if isinstance(profile, list) else [profile]
        curves = []
        for ref in refs:
            if isinstance(ref, dict) and "sketch" in ref:
                curves.extend(_sketch_curves(self.snapshot, ref))
            else:
                from .shapeops import parts
                curves.extend(parts(self.get(ref)))
        if not curves:
            raise ValueError("Select at least one profile curve.")
        for g in curves:
            if g["kind"] not in CURVES:
                raise ValueError("Select a profile curve.")
            if g["kind"] == "Spline":
                yield g["spec"]
            elif g["kind"] == "Line":
                yield dict(kind="Line", points=g["points"])
            else:
                yield {k: g[k] for k in ("kind", "frame", "radius", "start", "end")}

    def surface_data(self, spec, source_body=None):
        """Supply exact integrals only for uncut faces of one source solid."""
        from . import _watcad_native
        if source_body is not None:
            body = self.snapshot["bodies"][source_body]
            faces = body["measure_items"]["face"]
            indices = (s["face"] for s in spec.get("surfaces", (spec,)))
            # Keep the hints out of stored definitions and nested operations.
            spec = dict(spec, source_faces={i: faces[i] for i in indices})
        return _watcad_native.surface3d(spec)

    def make_surface(self, kind, p):
        source_body = None
        spec = dict(kind=kind)
        if kind == "Extract":
            g = self.get(p["surface"])
            source = self._sheet_spec(g)
            if g["kind"] == "Face":
                source_body = g["body"]
                spec = source
            else:
                spec.update(source=source, face=p.get("face", g.get("patch", 0)))
        else:
            spec["curves"] = list(self._profile(p["profile"]))
            sign = -1 if p.get("reverse") else 1
            if kind == "Extrude":
                length = _number(p["length"])
                if length < DIST_TOL:
                    raise ValueError("Enter a positive extrusion length.")
                spec.update(direction=(sign*self.direction(p["direction"])).tolist(), length=length)
            elif kind == "Revolve":
                o, d = self.axis(p["axis"])
                angle = sign*_number(p.get("angle", 360.))
                if not ANGLE_TOL < abs(angle) <= 360.:
                    raise ValueError("Enter a sweep of up to 360 degrees.")
                spec.update(axis=dict(o=o.tolist(), d=d.tolist()), angle=angle)
        result = self.surface_data(spec, source_body)
        if _number(result["area"]) <= 0:
            raise ValueError("The resulting surface has no area.")
        faces = result["faces"]
        if faces and all("centroid" in f for f in faces):
            result["centroid"] = np.average([f["centroid"] for f in faces], axis=0,
                                            weights=[f["area"] for f in faces]).tolist()
        if kind != "Extract" and not any("resolved" in c for c in spec["curves"]):
            result["definition"] = spec
        return dict(result, kind=kind, spec=spec)


def locate_inputs(item, geometries, snapshot):
    """Resolve clicks in the worker's private draft, including inline spline points."""
    params = item["params"]
    if item["kind"] == "Point" and params.get("method") in ("on_plane", "on_surface"):
        points = [params]
    elif item["kind"] == "Spline":
        points = params.get("points", [])
    else:
        return False
    changed = False
    for point in points:
        if isinstance(point, dict) and "picked_xyz" in point:
            _Resolver(geometries, snapshot).locate_pick(point)
            changed = True
    return changed


def resolve(item, geometries, snapshot):
    """Resolve one feature using only earlier geometry and the current solid snapshot."""
    r = _Resolver(geometries, snapshot)
    try:
        p = item["params"]
        if not isinstance(p, dict):
            raise ValueError("Expected geometry parameters.")
        kind = item["kind"]
        if kind == "Point":
            return dict(kind=kind, point=_xyz(r.make_point(p)).tolist())
        if kind == "Plane":
            frame = r.make_plane(p)
            if p.get("method") in ("equation", "normal", "tangent", "mean"):
                frame = keep_frame(frame, p.get("basis_hint"))
            return dict(kind=kind, frame=frame)
        if kind == "Line":
            return r.make_line(p)
        if kind in ("Circle", "Arc"):
            return r.make_circle(kind, p)
        if kind == "Spline":
            return r.make_spline(p)
        from .geohistory import OPERATIONS
        if kind in OPERATIONS or kind == "Extract" and "elements" in p:
            from .shapeops import compute
            return compute(r, kind, p)
        if kind in SURFACES:
            return r.make_surface(kind, p)
        raise ValueError("Unknown geometry type.")
    except KeyError as exc:
        raise ValueError(f"Missing geometry input or reference: {exc.args[0]}.") from None
    except (TypeError, IndexError, ArithmeticError, RuntimeError, np.linalg.LinAlgError) as exc:
        raise ValueError(f"Unable to construct the requested geometry. {exc}") from None
