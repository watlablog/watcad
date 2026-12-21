"""Planar sketch definitions, numerical constraints and analytic curve operations.

No GUI or kernel objects live here. References are stable (kind, identifier)
tuples; coordinates are in mm and displayed angles are in degrees.
"""

from copy import deepcopy
from dataclasses import dataclass, field
import math
import time

import numpy as np
from scipy.optimize import least_squares
from scipy.sparse import lil_matrix, issparse

EPS = 1e-5
DIST_TOL = 1e-6
ANGLE_TOL = 1e-6
TAU = 2 * math.pi
ORIGIN = ("o", 0)
H_AXIS, V_AXIS = ("h", 0), ("v", 0)


class SketchError(ValueError):
    def __init__(self, message, identifiers=()):
        super().__init__(message)
        self.identifiers = list(identifiers)


def allocate(sketch):
    identifier = sketch.setdefault("next", 1)
    sketch["next"] = identifier + 1
    return identifier


def point(sketch, xy):
    identifier = allocate(sketch)
    sketch["points"][identifier] = list(map(float, xy))
    return ("p", identifier)


def entity(sketch, reference):
    return next(e for e in sketch["entities"] if e["id"] == reference[1])


def position(sketch, reference):
    kind, identifier = reference
    if kind == "external":
        geometry = curve(sketch, reference)
        if geometry["kind"] != "point":
            raise SketchError("Select a 3D vertex or circle center.")
        return np.asarray(geometry["points"][0], dtype=float)
    if kind == "o":
        return np.zeros(2)
    if kind == "p":
        return np.array(sketch["points"][identifier], dtype=float)
    e = entity(sketch, reference)
    if kind in ("start", "end"):
        a = e["start"] if kind == "start" else e["end"]
        return np.array(sketch["points"][e["center"]]) + e["radius"] * np.array([math.cos(a), math.sin(a)])
    if e["kind"] == "point":
        return np.array(sketch["points"][e["point"]], dtype=float)
    raise SketchError("Select a point, endpoint or center.")


def is_point(sketch, ref):
    if ref[0] == "external":
        return curve(sketch, ref)["kind"] == "point"
    return ref[0] in ("p", "o", "start", "end") or (ref[0] == "e" and entity(sketch, ref)["kind"] == "point")


def curve(sketch, ref):
    if ref[0] == "external":
        return sketch["external_refs"][ref[1]]["geometry"]
    if ref == H_AXIS:
        return {"kind": "line", "points": [[0., 0.], [1., 0.]], "construction": True}
    if ref == V_AXIS:
        return {"kind": "line", "points": [[0., 0.], [0., 1.]], "construction": True}
    e = deepcopy(entity(sketch, ref))
    if e["kind"] == "line":
        e["points"] = [position(sketch, ("p", e[k])).tolist() for k in ("p1", "p2")]
    elif e["kind"] in ("circle", "arc"):
        e["center"] = list(sketch["points"][e["center"]])
    elif e["kind"] == "point":
        e["points"] = [list(sketch["points"][e["point"]])]
    return e


def materialize(sketch):
    return [curve(sketch, ("e", e["id"])) for e in sketch["entities"]]


def samples(e, count=96):
    if e["kind"] in ("circle", "arc"):
        a, b = (0., TAU) if e["kind"] == "circle" else (e["start"], e["end"])
        angles = np.linspace(a, b, max(3, math.ceil(abs(b-a) / TAU * count) + 1))
        return np.array(e["center"]) + e["radius"] * np.column_stack((np.cos(angles), np.sin(angles)))
    return np.array(e["points"], dtype=float)


def connection_targets(sketch, exclude=()):
    targets=[ORIGIN]+[("p",key) for key in sketch["points"] if key not in exclude]
    for e in sketch["entities"]:
        if e["kind"] == "arc":
            targets.extend([("start",e["id"]),("end",e["id"])])
    return targets


def add_line(sketch, a, b, construction=False, auto=True):
    if np.linalg.norm(np.subtract(a, b)) < EPS:
        raise SketchError("A line needs two different points.")
    refs = [point(sketch, p) for p in (a, b)]
    identifier = allocate(sketch)
    sketch["entities"].append({"id": identifier, "kind": "line", "p1": refs[0][1], "p2": refs[1][1], "construction": construction})
    if auto:
        if abs(a[1] - b[1]) < DIST_TOL:
            add_constraint(sketch, "horizontal", [("e", identifier)])
        elif abs(a[0] - b[0]) < DIST_TOL:
            add_constraint(sketch, "vertical", [("e", identifier)])
        for ref in refs:
            candidates = connection_targets(sketch,[r[1] for r in refs])
            match = next((r for r in candidates if np.linalg.norm(position(sketch, ref)-position(sketch, r)) < DIST_TOL), None)
            if match is not None:
                add_constraint(sketch, "coincident", [ref, match])
    return ("e", identifier)


def add_rectangle(sketch, a, b, dimensions=False, auto=True):
    x, y = a; xx, yy = b
    if min(abs(xx-x), abs(yy-y)) < EPS:
        raise SketchError("Width and height must be positive.")
    corners = [[x,y], [xx,y], [xx,yy], [x,yy]]
    targets = connection_targets(sketch) if auto else ()
    refs = [add_line(sketch, corners[i], corners[(i+1)%4], auto=False) for i in range(4)]
    # The rectangle itself always stays closed and orthogonal. Attach each
    # corner to an existing point at most once, independently of its two edges.
    for i, ref in enumerate(refs):
        corner = endpoints(sketch, ref)[0]
        add_constraint(sketch, ("horizontal", "vertical")[i % 2], [ref])
        add_constraint(sketch, "coincident", [endpoints(sketch, refs[i-1])[1], corner])
        match = next((r for r in targets if math.dist(position(sketch, r), corners[i]) < DIST_TOL), None)
        if match is not None:
            add_constraint(sketch, "coincident", [corner, match])
    if dimensions:
        add_constraint(sketch, "length", [refs[0]], abs(xx-x))
        add_constraint(sketch, "length", [refs[1]], abs(yy-y))
    return refs


def add_circle(sketch, center, radius, construction=False):
    if radius <= EPS:
        raise SketchError("Radius must be positive.")
    ref = point(sketch, center)
    identifier = allocate(sketch)
    sketch["entities"].append({"id": identifier, "kind": "circle", "center": ref[1], "radius": float(radius), "construction": construction})
    return ("e", identifier)


def add_arc(sketch, center, radius, start, end, construction=False):
    ref = add_circle(sketch, center, radius, construction)
    e = entity(sketch, ref)
    e.update(kind="arc", start=float(start), end=float(end))
    validate(sketch)
    return ref


def normalize(sketch):
    """Upgrade legacy closed profiles without changing document/feature IDs."""
    if sketch.get("version") == 2:
        return deepcopy(sketch)
    result = {**deepcopy(sketch), "version": 2, "points": {}, "entities": [], "constraints": [], "next": 1}
    for e in sketch["entities"]:
        if e["kind"] == "circle":
            add_circle(result, e["center"], e["radius"])
        else:
            pts = e["points"]
            for a, b in zip(pts, pts[1:] + pts[:1]):
                add_line(result, a, b)
    if sketch.get("axis"):
        ref=add_line(result, *sketch["axis"], construction=True)
        entity(result,ref)["axis"]=True
    result["axis"] = sketch.get("axis")
    return result


def validate(sketch):
    ids = [e["id"] for e in sketch["entities"]] + [c["id"] for c in sketch["constraints"]] + list(sketch["points"])
    ids.extend(sketch.get("external_refs", {}))
    if len(ids) != len(set(ids)):
        raise SketchError("Duplicate sketch identifiers.")
    for c in sketch["constraints"]:
        if "value" in c and (not math.isfinite(c["value"]) or c["kind"] in ("length","radius","diameter") and c["value"]<=EPS or c["kind"] == "distance" and c["value"]<0):
            raise SketchError("Dimensions must have finite, valid values.",[c["id"]])
        if "fixed" in c and not np.isfinite(c["fixed"]).all():
            raise SketchError("Fixed coordinates must be finite.",[c["id"]])
    for p in sketch["points"].values():
        if len(p) != 2 or not np.isfinite(p).all():
            raise SketchError("Coordinates must be finite numbers.")
    for e in materialize(sketch):
        if e["kind"] == "line" and np.linalg.norm(np.diff(e["points"], axis=0)) < EPS:
            raise SketchError("A line cannot have zero length.", [e["id"]])
        if e["kind"] in ("circle", "arc") and (not math.isfinite(e["radius"]) or e["radius"] <= EPS):
            raise SketchError("Radius must be positive.", [e["id"]])
        if e["kind"] == "arc" and (not np.isfinite([e["start"], e["end"]]).all() or not 1e-7 < e["end"]-e["start"] < TAU-1e-7):
            raise SketchError("An arc sweep must be between 0 and 360 degrees.", [e["id"]])


def endpoints(sketch, ref):
    e = entity(sketch, ref)
    if e["kind"] == "line":
        return [("p", e["p1"]), ("p", e["p2"])]
    if e["kind"] == "arc":
        return [("start", e["id"]), ("end", e["id"])]
    if e["kind"] in ("circle", "point"):
        return [("p", e.get("center", e.get("point")))]
    return []


def _unit(e):
    d = np.subtract(e["points"][1], e["points"][0])
    return d / max(1e-12, np.linalg.norm(d))


def _cross(a, b):
    return a[0]*b[1]-a[1]*b[0]


def _signed_distance(p, line):
    return _cross(_unit(line), np.subtract(p, line["points"][0]))


def midpoint(e):
    if e["kind"] == "line":
        return np.mean(e["points"], axis=0)
    angle = (e["start"] + e["end"]) / 2
    return np.array(e["center"]) + e["radius"] * np.array([math.cos(angle), math.sin(angle)])


def _tangent_contacts(sketch, constraint):
    a, b = (curve(sketch, r) for r in constraint["refs"])
    if a["kind"] == "line" or b["kind"] == "line":
        line, circ = (a, b) if a["kind"] == "line" else (b, a)
        center, origin = np.array(circ["center"]), np.array(line["points"][0])
        u = _unit(line)
        return [(circ, origin + np.dot(center-origin, u)*u)]
    delta = np.subtract(b["center"], a["center"])
    distance = np.linalg.norm(delta)
    if distance < DIST_TOL:
        return []
    u = delta/distance
    sides = (1, -1) if constraint["branch"] == "external" else (constraint["side"],)*2
    return [(e, np.array(e["center"])+side*e["radius"]*u) for e, side in zip((a, b), sides)]


def _geometry_values(sketch, ref):
    if is_point(sketch, ref):
        return position(sketch, ref)
    e = curve(sketch, ref)
    if e["kind"] == "line":
        return np.array(e["points"]).ravel()
    return np.r_[e["center"], e["radius"], ([e["start"], e["end"]] if e["kind"] == "arc" else [])]


def constraint_residual(sketch, c):
    refs, kind = c["refs"], c["kind"]
    pts = [is_point(sketch, r) for r in refs]
    items = [position(sketch, r) if p else curve(sketch, r) for r, p in zip(refs, pts)]
    value = c.get("value", 0.)
    if kind == "fix":
        return np.subtract(_geometry_values(sketch, refs[0]), c["fixed"])
    if kind == "midpoint":
        return items[0] - midpoint(items[1])
    if kind in ("dx", "dy"):
        return [items[1][int(kind == "dy")] - items[0][int(kind == "dy")] - value]
    if kind in ("radius", "diameter"):
        return [items[0]["radius"] * (2 if kind == "diameter" else 1) - value]
    if kind == "length":
        return [np.linalg.norm(np.subtract(*items[0]["points"])) - value]
    if kind in ("horizontal", "vertical"):
        return [np.subtract(items[0]["points"][1], items[0]["points"][0])[int(kind == "horizontal")]]
    if kind in ("parallel", "perpendicular", "angle"):
        a, b = map(_unit, items)
        if kind == "parallel":
            return [_cross(a,b)]
        if kind == "perpendicular":
            return [np.dot(a,b)]
        angle = math.atan2(_cross(a,b), np.dot(a,b)) - math.radians(value)
        return [math.atan2(math.sin(angle), math.cos(angle))]
    if kind == "equal":
        if items[0]["kind"] == "line":
            return [np.linalg.norm(np.subtract(*items[0]["points"])) - np.linalg.norm(np.subtract(*items[1]["points"]))]
        return [items[0]["radius"] - items[1]["radius"]]
    if kind == "concentric":
        return np.subtract(items[0]["center"], items[1]["center"])
    if kind in ("coincident", "distance"):
        if all(pts):
            delta = np.subtract(items[1], items[0])
            return delta if kind == "coincident" else [np.linalg.norm(delta)-value]
        if any(pts):
            p, e = (items[0], items[1]) if pts[0] else (items[1], items[0])
            d = _signed_distance(p, e) if e["kind"] == "line" else np.linalg.norm(p-e["center"])-e["radius"]
            return [d - c.get("side", 1)*value]
        a, b = items
        if a["kind"] == b["kind"] == "line":
            return [_cross(_unit(a),_unit(b)), _signed_distance(a["points"][0],b)-c.get("side",1)*value]
        return np.r_[np.subtract(a["center"],b["center"]), a["radius"]-b["radius"]]
    if kind == "tangent":
        a, b = items
        if a["kind"] == "line" or b["kind"] == "line":
            line, circ = (a,b) if a["kind"] == "line" else (b,a)
            return [_signed_distance(circ["center"],line)-c["side"]*circ["radius"]]
        target = a["radius"]+b["radius"] if c["branch"] == "external" else c["side"]*(a["radius"]-b["radius"])
        return [np.linalg.norm(np.subtract(a["center"],b["center"]))-target]
    if kind == "symmetry":
        a, b, axis = items
        u = _unit(axis); origin = np.array(axis["points"][0])
        def reflect(p):
            d = np.subtract(p,origin)
            return origin + 2*np.dot(d,u)*u-d
        if pts[0]:
            return reflect(a)-b
        if a["kind"] == "line":
            bp = b["points"][::-1] if c.get("flip") else b["points"]
            return np.concatenate([reflect(p)-q for p,q in zip(a["points"],bp)])
        residual = list(reflect(a["center"])-b["center"]) + [a["radius"]-b["radius"]]
        if a["kind"] == "arc":
            def endpoint(arc, key):
                t = arc[key]
                return np.array(arc["center"]) + arc["radius"] * np.array([math.cos(t), math.sin(t)])
            ap = [endpoint(a, k) for k in ("start", "end")]
            bp = [endpoint(b, k) for k in ("end", "start")]
            residual += np.concatenate([reflect(p)-q for p,q in zip(ap,bp)]).tolist()
        return residual
    if kind == "drag":
        return position(sketch,refs[0])-c["target"]
    raise SketchError(f"Unknown constraint: {kind}.")


def measure(sketch, kind, refs):
    # Distance and angle use the same signs and line directions as the solver.
    if kind == "angle":
        u, v = (_unit(curve(sketch, ref)) for ref in refs)
        return math.degrees(math.atan2(_cross(u, v), np.dot(u, v)))
    value = constraint_residual(sketch, {"kind": kind, "refs": refs, "value": 0})[-1]
    return abs(float(value)) if kind == "distance" else float(value)


def reference_measurement(sketch, kind, refs, measured):
    """Test the current measured value, never an edited target or a failed solve."""
    from .sketchdrag import connected
    if not any(r[0] in ("p", "start", "end", "e") for r in refs):
        return True
    component = connected(sketch, refs)
    if not component["constraints"]:
        return False
    for old in component["constraints"]:
        if old["refs"] == refs and (old["kind"] == kind or
                                   {old["kind"], kind} == {"diameter", "radius"}):
            return True
    # A constraint implied indirectly (e.g. a fixed radius or rectangle
    # width via two corners) has no independent row at the current value.
    before = solve(component)
    if not before.success:
        return False
    add_constraint(component, kind, refs, measured)
    trial = solve(component)
    return trial.success and trial.dof == before.dof


def _refresh_measurements(sketch):
    for c in sketch["constraints"]:
        if c.get("reference"):
            c["value"] = measure(sketch, c["kind"], c["refs"])


# Each row describes one possible order of selections. Match a prefix while
# hovering, and the entire row when actually adding the constraint.
_POINT = ("point",)
_LINE = ("line",)
_ROUND = ("circle", "arc")
_CURVE = _LINE + _ROUND
_ALL = _POINT + _CURVE
_SELECTIONS = {
    "fix": [(_ALL,)],
    "horizontal": [(_LINE,)], "vertical": [(_LINE,)], "length": [(_LINE,)],
    "midpoint": [(_POINT, ("line", "arc"))],
    "radius": [(_ROUND,)], "diameter": [(_ROUND,)],
    "parallel": [(_LINE, _LINE)], "perpendicular": [(_LINE, _LINE)], "angle": [(_LINE, _LINE)],
    "dx": [(_POINT, _POINT)], "dy": [(_POINT, _POINT)],
    "concentric": [(_ROUND, _ROUND)],
    "equal": [(_LINE, _LINE), (_ROUND, _ROUND)],
    "coincident": [(_POINT, _ALL), (_CURVE, _POINT), (_LINE, _LINE), (("circle",), ("circle",))],
    "distance": [(_POINT + _LINE, _POINT + _LINE)],
    "tangent": [(_LINE, _ROUND), (_ROUND, _CURVE)],
    "symmetry": [((k,), (k,), _LINE) for k in _ALL],
}


def constraint_count(kind):
    return len(_SELECTIONS[kind][0])


def check_selection(sketch, kind, refs, *, partial=False):
    """Check reference types without creating a constraint, allocating an ID or solving."""
    required = constraint_count(kind)
    if len(refs) > required or (not partial and len(refs) != required):
        raise SketchError(f"Select {required} element(s) for {kind}.")
    if len(set(refs)) != len(refs):
        raise SketchError("Select different elements.")
    if (len(refs) == required and any(ref[0] == "external" for ref in refs)
            and all(ref[0] in ("external", "o", "h", "v") for ref in refs)
            and kind not in ("length", "distance", "radius", "diameter", "dx", "dy", "angle")):
        raise SketchError("Select at least one editable sketch element.")
    kinds = ["point" if is_point(sketch, r) else curve(sketch, r)["kind"] for r in refs]
    rows = _SELECTIONS[kind]
    for index, item in enumerate(kinds):
        matches = [row for row in rows if item in row[index]]
        if not matches:
            if kind == "symmetry" and index == 2:
                raise SketchError("Select a straight line as the symmetry axis.")
            options = [k for k in _ALL if any(k in row[index] for row in rows)]
            names = ["an arc" if name == "arc" else f"a {name}" for name in options]
            raise SketchError("Select " + " or ".join(names) + ".")
        rows = matches
    return kinds


def add_constraint(sketch, kind, refs, value=None, label=None, *, reference=False):
    refs = [tuple(r) for r in refs]
    kinds = check_selection(sketch, kind, refs)
    dimensions = {"length", "distance", "radius", "diameter", "dx", "dy", "angle"}
    if kind in dimensions and (value is None or not math.isfinite(value) or kind in {"length","radius","diameter"} and value <= EPS or kind == "distance" and value < 0):
        raise SketchError("Enter a valid finite dimension.")
    c = {"id": allocate(sketch), "kind": kind, "refs": refs}
    if reference:
        if kind not in dimensions:
            raise SketchError("Only dimensions can be reference measurements.")
        c["reference"] = True
    if value is not None:
        c["value"] = float(value)
    if label is not None:
        c["label"] = list(label)
    if kind == "fix":
        c["fixed"] = list(_geometry_values(sketch,refs[0]))
    if kind == "distance" and kinds != ["point", "point"]:
        d = constraint_residual(sketch, {**c,"value":0})[-1]
        c["side"] = 1 if d >= 0 else -1
    if kind == "tangent":
        a,b = [curve(sketch,r) for r in refs]
        if "line" in kinds:
            line,circ = (a,b) if kinds[0] == "line" else (b,a)
            c["side"] = 1 if _signed_distance(circ["center"],line) >= 0 else -1
        else:
            d = np.linalg.norm(np.subtract(a["center"],b["center"]))
            c["branch"] = "external" if abs(d-a["radius"]-b["radius"]) <= abs(d-abs(a["radius"]-b["radius"])) else "internal"
            c["side"] = 1 if a["radius"] >= b["radius"] else -1
    if kind == "symmetry" and kinds[0] == "line":
        # Choose endpoint correspondence once; do not flip during solving.
        axis = curve(sketch,refs[2]); u = _unit(axis); o = np.array(axis["points"][0])
        ap,bp = [np.array(curve(sketch,r)["points"]) for r in refs[:2]]
        mirrored = np.array([o+2*np.dot(p-o,u)*u-(p-o) for p in ap])
        c["flip"] = np.linalg.norm(mirrored-bp[::-1]) < np.linalg.norm(mirrored-bp)
    if not reference and any(not old.get("reference") and old["kind"] == kind and old["refs"] == refs
                             for old in sketch["constraints"]):
        raise SketchError("This constraint already exists.")
    sketch["constraints"].append(c)
    return c


@dataclass
class SolveResult:
    sketch: dict
    success: bool
    dof: int = 0
    errors: dict = field(default_factory=dict)
    free: list = field(default_factory=list)
    problem: list = field(default_factory=list)
    message: str = ""
    redundant: list = field(default_factory=list)


def _drag_conditions(sketch, targets):
    """Separate the cursor goals from geometry held only during the gesture."""
    locks, goals = [], []
    held = {ref for ref, _ in targets}
    axes = {c["refs"][2] for c in sketch["constraints"] if c["kind"] == "symmetry"}
    for axis in sorted(axes):
        if axis[0] == "e" and axis not in held and held.isdisjoint(endpoints(sketch, axis)):
            locks.append({"kind": "fix", "refs": [axis], "fixed": _geometry_values(sketch, axis)})
    for circle in sketch["entities"]:
        if circle["kind"] == "circle" and ("p", circle["center"]) in held:
            locks.append({"kind": "radius", "refs": [("e", circle["id"])], "value": circle["radius"]})
    for ref, xy in targets:
        if ref[0] == "e" and entity(sketch, ref)["kind"] == "circle":
            center, = endpoints(sketch, ref)
            origin = position(sketch, center)
            locks.append({"kind": "fix", "refs": [center], "fixed": origin})
            goals.append({"kind": "radius", "refs": [ref], "value": math.dist(origin, xy)})
        else:
            goals.append({"kind": "drag", "refs": [ref], "target": xy})
    return locks, goals


def solve(sketch, drag=None, timeout=2., *, placement=None):
    result = deepcopy(sketch)
    variables, initial = [], []
    for identifier,p in result["points"].items():
        for index in range(2):
            variables.append(("point",identifier,index)); initial.append(p[index])
    for e in result["entities"]:
        for key in (("radius", "start", "end") if e["kind"] == "arc" else ("radius",) if e["kind"] == "circle" else ()):
            variables.append(("entity",e["id"],key)); initial.append(e[key])
    table = {e["id"]:e for e in result["entities"]}
    def update(x):
        for (kind,identifier,key),v in zip(variables,x):
            (result["points"][identifier] if kind == "point" else table[identifier])[key] = float(v)
    # Reference annotations never contribute equations, even during drag.
    required = [c for c in result["constraints"] if not c.get("reference")]
    persistent_count = len(required)
    # Selection preferences live for one solve. Keep them out of the sketch,
    # error map and Jacobian used to report the actual degrees of freedom.
    prefer_nearby = bool(drag) or placement is not None
    temporary, goals = list(placement or ()), []
    if drag:
        targets = [(tuple(r), p) for r, p in (drag if isinstance(drag, list) else [drag])]
        locks, goals = _drag_conditions(result, targets)
        temporary.extend(locks)
        if any(c["kind"] == "radius" and c["value"] <= EPS for c in goals):
            return SolveResult(result, False, message="Radius must be positive.")
        # A radius uses one equation, a point in the sketch plane uses two.
        offsets = [np.asarray(constraint_residual(result, c)) for c in goals]
        mouse_rows = sum(len(offset) for offset in offsets)
    required.extend(dict(c, id=-i) for i, c in enumerate(temporary, 1))
    constraints = required + goals
    priority = 1.
    angular = {"parallel", "perpendicular", "angle"}
    scale = max(1., float(np.max(np.abs(initial))) if initial else 1.)
    def residual(x):
        update(x)
        values = []
        for c in constraints:
            values.extend(np.atleast_1d(constraint_residual(result,c)) * (scale if c["kind"] in angular else 1))
        values = np.array(values, dtype=float)
        if drag:
            # A mouse position is a preference. Of equally good motions,
            # prefer the one that moves the remaining free geometry least.
            values[:-mouse_rows] *= priority
        if prefer_nearby:
            return np.concatenate((values, np.subtract(x, initial) * 1e-5))
        return values
    started = time.monotonic()
    def callback(_):
        if time.monotonic()-started > timeout:
            raise StopIteration
    try:
        validate(result)
        if not initial or not constraints:
            _refresh_measurements(result)
            return SolveResult(result, True, len(initial), free=[e["id"] for e in result["entities"]])
        lower, upper = np.full(len(initial),-np.inf), np.full(len(initial),np.inf)
        for i, (_,_,key) in enumerate(variables):
            if key == "radius":
                lower[i] = EPS * 1.001
        # Track exactly which coordinates a relation may change. A bounded
        # least-squares step can otherwise move unrelated free coordinates
        # (e.g. the center of a circle while changing only its diameter).
        columns = {variable: i for i, variable in enumerate(variables)}
        def dependencies(ref, relation):
            kind, identifier = ref
            if kind in ("o", "h", "v", "external"):
                return set()
            if kind == "p":
                return {columns["point", identifier, j] for j in (0, 1)}
            e = table[identifier]
            if relation in ("diameter", "radius", "equal") and e["kind"] in ("circle", "arc"):
                return {columns["entity", identifier, "radius"]}
            indices = {columns["point", e[k], j] for k in ("p1", "p2", "center", "point")
                       if k in e for j in (0, 1)}
            if relation != "concentric":
                indices.update(columns["entity", identifier, key] for key in ("radius", "start", "end")
                               if key in e and (kind == "e" or key in (kind, "radius")))
            return indices
        affected = [set().union(*(dependencies(r, c["kind"]) for r in c["refs"])) for c in constraints]
        unused = sorted(set(range(len(initial))).difference(*affected))
        options={}
        if len(initial)>60:
            # Constraint locality limits numerical differentiation to a few
            # graph colors rather than two residual calls per coordinate.
            counts=[len(np.atleast_1d(constraint_residual(result,c))) for c in constraints]
            rows = sum(counts) + (len(initial) if prefer_nearby else 0)
            sparsity=lil_matrix((rows,len(initial)),dtype=int); row=0
            for indices,count in zip(affected,counts):
                sparsity[row:row+count,sorted(indices)]=1; row+=count
            if prefer_nearby:
                for i in range(len(initial)):
                    sparsity[row+i,i] = 1
            options={"jac_sparsity":sparsity.tocsr(),"tr_solver":"lsmr"}
            if drag:
                # Resolve the lower-weight mouse target even in a large
                # connected profile with many active coincidence constraints.
                options["tr_options"] = {"atol": 1e-14, "btol": 1e-14}
        def fit(start):
            # A second optimization of an already solved preview may drift
            # along a free direction. Compute only its Jacobian for the DOF
            # check when the residuals are well inside modeling tolerance.
            settled = not drag and np.all(np.abs(residual(start)) <= min(DIST_TOL, ANGLE_TOL) * .01)
            return least_squares(residual, start, bounds=(lower,upper), method="trf", jac="3-point",
                                 ftol=1e-11, xtol=1e-11, gtol=1e-11, max_nfev=1 if settled else 120,
                                 callback=callback, **options)
        solution = fit(initial)
        if drag and solution.status != -2:
            hard_errors = solution.fun[:-(mouse_rows+len(initial))]
            if np.any(np.abs(hard_errors) > DIST_TOL * .01):
                # Off-path motion (e.g. a diagonal drag of a symmetric
                # rectangle) needs a second fit along the allowed directions.
                # Validate every actual constraint at normal tolerances below.
                priority = 1e5
                solution = fit(solution.x)
        for i in unused:
            solution.x[i] = initial[i]
        update(solution.x)
        validate(result)
        errors = {c["id"]:float(np.max(np.abs(constraint_residual(result,c)))) for c in required}
        failed = [c["id"] for c in required if errors[c["id"]] > (ANGLE_TOL if c["kind"] in angular else DIST_TOL)]
        if failed:
            return SolveResult(deepcopy(sketch),False,errors=errors,problem=failed,
                               message="Constraints could not be satisfied. Check the highlighted constraints." if solution.status != -2 else "Sketch solving timed out. Reduce the edit and try again.")
        if drag:
            requested = max(np.linalg.norm(offset) for offset in offsets)
            moved = max(np.linalg.norm(offset - constraint_residual(result, c))
                        for offset, c in zip(offsets, goals))
            if requested > DIST_TOL and moved <= DIST_TOL:
                message = ("The current constraints prevent resizing this circle." if goals[0]["kind"] == "radius"
                           else "No movement is possible in this direction.")
                return SolveResult(deepcopy(sketch), False, message=message)
        for c in constraints:
            if c["kind"] == "coincident":
                refs=c["refs"]
                points=[is_point(result,r) for r in refs]
                if any(points) and not all(points):
                    p,e=(position(result,refs[0]),curve(result,refs[1])) if points[0] else (position(result,refs[1]),curve(result,refs[0]))
                    if e["kind"] == "arc" and not _on(e,p):
                        return SolveResult(deepcopy(sketch),False,problem=[c["id"]],message="The coincident point lies outside the arc. Adjust its sweep first.")
            if c["kind"] == "tangent":
                contacts = _tangent_contacts(result, c)
                if not contacts:
                    return SolveResult(deepcopy(sketch),False,problem=[c["id"]],message="Identical circles do not define a tangent contact.")
                if any(e["kind"] == "arc" and not _on(e,p) for e,p in contacts):
                    return SolveResult(deepcopy(sketch),False,problem=[c["id"]],message="The tangent contact lies outside the arc. Adjust its sweep first.")
        # Diagnose only the persistent constraints.
        persistent_rows = sum(len(np.atleast_1d(constraint_residual(result,c))) for c in constraints[:persistent_count])
        jac = solution.jac[:persistent_rows]
        if issparse(jac):
            jac=jac.toarray()
        if persistent_rows:
            jac=jac/np.maximum(np.linalg.norm(jac,axis=1,keepdims=True),1e-12)
            _,singular,vh = np.linalg.svd(jac,full_matrices=True)
            threshold = max(jac.shape)*max(singular[0] if len(singular) else 0,1)*1e-8
            rank = int(sum(singular > threshold))
            free_columns = np.linalg.norm(vh[rank:],axis=0) > 1e-6
        else:
            rank,free_columns = 0,np.ones(len(initial),dtype=bool)
        free_points = {identifier for (kind,identifier,_),f in zip(variables,free_columns) if kind == "point" and f}
        free_entities = {identifier for (kind,identifier,_),f in zip(variables,free_columns) if kind == "entity" and f}
        free = [e["id"] for e in result["entities"] if e["id"] in free_entities or any(e.get(k) in free_points for k in ("p1","p2","center","point"))]
        _refresh_measurements(result)
        return SolveResult(result,True,len(initial)-rank,
                           {c["id"]: errors[c["id"]] for c in required[:persistent_count]},free)
    except (ValueError, KeyError, StopIteration, FloatingPointError) as error:
        return SolveResult(deepcopy(sketch),False,message=f"Could not solve the sketch: {error}")


class SketchSession:
    """Widget-independent draft and atomic local editing history."""
    def __init__(self, sketch):
        self.sketch = normalize(sketch)
        self.initial = deepcopy(self.sketch)
        self.undo_stack, self.redo_stack = [], []
        self.selection = []
        self.result = solve(self.sketch)
        self.sketch = self.result.sketch

    def commit(self, candidate, solved=None):
        solved = solved or solve(candidate)
        if not solved.success:
            raise SketchError(solved.message, solved.problem)
        if solved.sketch != self.sketch:
            self.undo_stack.append(deepcopy(self.sketch))
            self.redo_stack.clear()
        self.sketch, self.result = solved.sketch, solved
        return solved

    def undo(self):
        if not self.undo_stack:
            return
        self.redo_stack.append(self.sketch)
        self.sketch = self.undo_stack.pop()
        self.selection.clear()
        self.result = solve(self.sketch)

    def redo(self):
        if not self.redo_stack:
            return
        self.undo_stack.append(self.sketch)
        self.sketch = self.redo_stack.pop()
        self.selection.clear()
        self.result = solve(self.sketch)


def _parameter(e, p):
    p = np.asarray(p)
    if e["kind"] == "line":
        a,b = np.array(e["points"]); d = b-a
        return float(np.dot(p-a,d)/np.dot(d,d))
    angle = math.atan2(*(p-np.array(e["center"]))[::-1])
    start = e.get("start",0.)
    offset=(angle-start)%TAU
    return start if TAU-offset < 1e-9 else offset+start


def _on(e, p):
    t = _parameter(e,p)
    return -DIST_TOL <= t <= 1+DIST_TOL if e["kind"] == "line" else e["kind"] == "circle" or e["start"]-DIST_TOL <= t <= e["end"]+DIST_TOL


def intersections(a,b):
    """Finite analytic intersections. Coincident supports have no trim cuts."""
    if a["kind"] == b["kind"] == "line":
        (x, y), (xx, yy) = a["points"]
        (u, v), (uu, vv) = b["points"]
        first, second, offset = (xx-x, yy-y), (uu-u, vv-v), (u-x, v-y)
        den = _cross(first, second)
        if abs(den) < 1e-12:
            return []
        t, s = _cross(offset, second)/den, _cross(offset, first)/den
        if -DIST_TOL <= t <= 1+DIST_TOL and -DIST_TOL <= s <= 1+DIST_TOL:
            return [np.array([x+t*first[0], y+t*first[1]])]
        return []
    elif a["kind"] == "line" or b["kind"] == "line":
        line,circ = (a,b) if a["kind"] == "line" else (b,a)
        p = np.array(line["points"][0])
        u = _unit(line)
        foot = p + np.dot(circ["center"]-p, u)*u
        distance = math.dist(foot, circ["center"])
        radius = circ["radius"]
        if distance > radius + DIST_TOL:
            return []
        offset = math.sqrt(max(0., (radius-distance)*(radius+distance)))
        candidates = [foot - offset*u, foot + offset*u]
    else:
        ca,cb = np.array(a["center"]),np.array(b["center"])
        d = np.linalg.norm(cb-ca); ra,rb = a["radius"],b["radius"]
        if d < DIST_TOL or d > ra+rb+DIST_TOL or d < abs(ra-rb)-DIST_TOL:
            return []
        x = (ra*ra-rb*rb+d*d)/(2*d); u = (cb-ca)/d
        h = math.sqrt(max(0.,ra*ra-x*x)); v = np.array([-u[1],u[0]])
        candidates = [ca+x*u+h*v,ca+x*u-h*v]
    unique = []
    for p in candidates:
        if _on(a,p) and _on(b,p) and not any(np.linalg.norm(p-q)<DIST_TOL for q in unique):
            unique.append(p)
    return unique


def _trim_cuts(sketch, e):
    """Unique interior cuts with the reference that should own each new endpoint."""
    cuts = []
    for other in materialize(sketch):
        if other["id"] == e["id"] or other["kind"] == "point":
            continue
        ref = ("e", other["id"])
        for p in intersections(e, other):
            t = _parameter(e, p)
            if e["kind"] != "circle" and not e.get("start", 0.)+DIST_TOL < t < e.get("end", 1.)-DIST_TOL:
                continue
            target = next((r for r in endpoints(sketch, ref)
                           if math.dist(position(sketch, r), p) < DIST_TOL), ref)
            cuts.append((t, p, target))
    unique = []
    for cut in sorted(cuts, key=lambda c: c[0]):
        if unique and math.dist(cut[1], unique[-1][1]) < DIST_TOL:
            # An existing shared endpoint is more specific than its support.
            if unique[-1][2][0] == "e":
                unique[-1] = cut
        else:
            unique.append(cut)
    return unique


def trim_intersections(sketch, ref):
    return [p.tolist() for _, p, _ in _trim_cuts(sketch, curve(sketch, ref))]


def trim(sketch, ref, xy):
    """Return a candidate, removed preview curve and removed constraint IDs."""
    candidate = deepcopy(sketch)
    original = entity(candidate,ref)
    e = curve(candidate,ref)
    if e["kind"] not in ("line","circle","arc"):
        raise SketchError("Select a line, circle or arc to trim.")
    contacts = _trim_cuts(candidate, e)
    cuts = [t for t, _, _ in contacts]
    lo,hi = (0.,1.) if e["kind"] == "line" else (e.get("start",0.),e.get("end",TAU))
    clicked = _parameter(e,xy)
    if e["kind"] == "circle":
        if len(cuts) < 2:
            left,right = 0.,TAU; intervals=[]
        else:
            left = max((t for t in cuts if t <= clicked),default=cuts[-1]-TAU)
            right = min((t for t in cuts if t > clicked),default=cuts[0]+TAU)
            intervals = [(right,left+TAU)]
    else:
        clicked = min(hi-2e-9, max(lo, clicked))
        bounds = [lo]+cuts+[hi]
        left = max(t for t in bounds if t <= clicked+1e-9)
        right = min((t for t in bounds if t > clicked+1e-9),default=hi)
        intervals = [(a,b) for a,b in ((lo,left),(right,hi)) if b-a > DIST_TOL]
    removed = deepcopy(e)
    if e["kind"] == "line":
        a,b = np.array(e["points"]); delta=b-a
        removed["points"] = [(a+left*delta).tolist(),(a+right*delta).tolist()]
    elif right-left < TAU-1e-7:
        removed.update(kind="arc",start=left,end=right)
    original_index=candidate["entities"].index(original)
    candidate["entities"].remove(original)
    replacements=[]
    retained_points=set()
    for index,(a,b) in enumerate(intervals):
        new = deepcopy(original)
        if index:
            new["id"] = allocate(candidate)
        if e["kind"] == "line":
            for key,t in (("p1",a),("p2",b)):
                if abs(t-(0 if key == "p1" else 1)) < DIST_TOL:
                    retained_points.add(new[key])
                else:
                    new[key] = point(candidate,np.array(e["points"][0])+t*np.subtract(e["points"][1],e["points"][0]))[1]
        else:
            new.update(kind="arc", start=a,end=b)
            retained_points.add(new["center"])
        candidate["entities"].insert(original_index+index,new); replacements.append(new)
    old_points = {original[k] for k in ("p1","p2","center") if k in original}
    endpoint_map={}
    if e["kind"] == "arc":
        for key in ("start","end"):
            old_ref=(key,ref[1]); p=position(sketch,old_ref)
            match=next((new_ref for new in replacements for new_ref in endpoints(candidate,("e",new["id"]))
                        if np.linalg.norm(position(candidate,new_ref)-p)<DIST_TOL),None)
            endpoint_map[old_ref]=match
    pieces = [("e", replacement["id"]) for replacement in replacements]
    if ref in candidate.get("appearance", {}):
        for piece in pieces[1:]:
            candidate["appearance"][piece] = deepcopy(candidate["appearance"][ref])
    for old_ref, new_ref in endpoint_map.items():
        if old_ref in candidate.get("appearance", {}):
            properties = candidate["appearance"].pop(old_ref)
            if new_ref:
                candidate["appearance"][new_ref] = properties
    links = []
    for piece in pieces:
        for endpoint in endpoints(candidate, piece):
            p = position(candidate, endpoint)
            target = next((r for _, cut, r in contacts if math.dist(p, cut) < DIST_TOL), None)
            if target is not None:
                links.append([endpoint, target])
    removed_ids=[]; kept=[]
    for c in candidate["constraints"]:
        endpoint_refs=[tuple(r) for r in c["refs"] if tuple(r) in endpoint_map]
        if endpoint_refs:
            if any(endpoint_map[r] is None for r in endpoint_refs):
                removed_ids.append(c["id"]); continue
            c=deepcopy(c)
            c["refs"]=[endpoint_map.get(tuple(r),tuple(r)) for r in c["refs"]]
            if not any(r[0] == "e" and r[1] == ref[1] or r[0] == "p" and r[1] in old_points-retained_points for r in c["refs"]):
                kept.append(c); continue
        references_original = any(r[1] == ref[1] and r[0] in ("e","start","end") or r[0] == "p" and r[1] in old_points-retained_points for r in c["refs"])
        if not references_original:
            kept.append(c); continue
        # Contacts belong to the particular surviving piece containing them.
        # Trimming both sides of a crossing upgrades a point-on-curve link to
        # one shared pair of endpoints while preserving its constraint ID.
        if pieces and ref in c["refs"] and c["kind"] in ("coincident", "tangent"):
            other = next(r for r in c["refs"] if r != ref)
            contact = None
            if c["kind"] == "tangent":
                tangent = _tangent_contacts(sketch, c)
                if tangent:
                    contact = tangent[0][1]
            elif is_point(candidate, other):
                link = next((pair for pair in links if pair[1] == other), None)
                if link:
                    links.remove(link)
                    kept.append({**c, "refs": link})
                    continue
                contact = position(candidate, other)
            if contact is not None:
                owner = next((r for r in pieces if _on(curve(candidate, r), contact)), None)
                if owner is not None:
                    kept.append({**c, "refs": [owner if r == ref else r for r in c["refs"]]})
                    continue
        safe = replacements and c["kind"] in {"horizontal","vertical","parallel","perpendicular","angle","radius","diameter","concentric","equal"}
        if safe and not (c["kind"] == "equal" and e["kind"] == "line"):
            for replacement in replacements:
                copied=deepcopy(c)
                if replacement is not replacements[0]:
                    copied["id"]=allocate(candidate)
                copied["refs"]=[(r[0],replacement["id"]) if r[0] == "e" and r[1] == ref[1] else r for r in c["refs"]]
                kept.append(copied)
        else:
            removed_ids.append(c["id"])
    candidate["constraints"] = kept
    for link in links:
        add_constraint(candidate, "coincident", link)
    prune_points(candidate)
    if candidate.get("appearance"):
        from .graphics import prune_sketch_appearance
        prune_sketch_appearance(candidate)
    return candidate,removed,removed_ids


def prune_points(sketch):
    used={e[k] for e in sketch["entities"] for k in ("p1","p2","center","point") if k in e}
    for c in sketch["constraints"]:
        used.update(r[1] for r in c["refs"] if r[0] == "p")
    sketch["points"]={key:p for key,p in sketch["points"].items() if key in used}


def remove_elements(sketch, refs):
    """Remove selected curves, parent curves of selected points and attached constraints."""
    from .external import prune
    from .graphics import prune_sketch_appearance

    candidate = deepcopy(sketch)
    ids = {i for k, i in refs if k in ("e", "start", "end")}
    points = {i for k, i in refs if k == "p"}
    point_keys = ("p1", "p2", "center", "point")
    for e in candidate["entities"]:
        if any(e.get(k) in points for k in point_keys):
            ids.add(e["id"])
    removed = {e[k] for e in candidate["entities"] if e["id"] in ids for k in point_keys if k in e}
    candidate["entities"] = [e for e in candidate["entities"] if e["id"] not in ids]
    candidate["constraints"] = [
        c for c in candidate["constraints"] if ("c", c["id"]) not in refs
        and not any(i in (removed if k == "p" else ids)
                    for k, i in c["refs"] if k in ("p", "start", "end", "e"))]
    prune_points(candidate)
    prune(candidate)
    prune_sketch_appearance(candidate)
    return candidate


def closed_profiles(sketch):
    """Extract ordered exact curves, rejecting unused open/branching geometry."""
    validate(sketch)
    curves=[e for e in materialize(sketch) if not e.get("construction") and e["kind"] != "point"]
    if not curves:
        raise SketchError("Draw a closed profile before creating a feature.")
    nodes=[]; incidence={}; ends={}
    def node(p):
        match=next((i for i,q in enumerate(nodes) if np.linalg.norm(p-q)<EPS),None)
        if match is None:
            match=len(nodes); nodes.append(np.array(p)); incidence[match]=[]
        return match
    for e in curves:
        if e["kind"] == "circle":
            continue
        pp=samples(e)
        a,b=node(pp[0]),node(pp[-1]); ends[e["id"]]=(a,b)
        incidence[a].append(e["id"]); incidence[b].append(e["id"])
    bad=[key for key,value in incidence.items() if len(value)!=2]
    if bad:
        raise SketchError("The profile has gaps or branches. Close its endpoints or mark unused geometry as construction.",
                          {i for key in bad for i in incidence[key]})
    # Exact intersections distinguish legitimate shared endpoints from crossing,
    # touching or duplicated profile boundaries.
    for i,a in enumerate(curves):
        for b in curves[i+1:]:
            if a["kind"] == b["kind"] == "line":
                u,v = _unit(a),_unit(b)
                if abs(_cross(u,v))<1e-8 and abs(_signed_distance(a["points"][0],b))<DIST_TOL:
                    ts=sorted(_parameter(a,p) for p in b["points"])
                    if min(1.,ts[1])-max(0.,ts[0])>DIST_TOL:
                        raise SketchError("Profile boundaries overlap.",[a["id"],b["id"]])
            if a["kind"] in ("circle","arc") and b["kind"] in ("circle","arc") and np.linalg.norm(np.subtract(a["center"],b["center"]))<DIST_TOL and abs(a["radius"]-b["radius"])<DIST_TOL:
                if a["kind"] == "circle" or b["kind"] == "circle":
                    raise SketchError("Profile boundaries overlap.",[a["id"],b["id"]])
                for shift in (-TAU,0,TAU):
                    if min(a["end"],b["end"]+shift)-max(a["start"],b["start"]+shift)>DIST_TOL:
                        raise SketchError("Profile boundaries overlap.",[a["id"],b["id"]])
            for p in intersections(a,b):
                shared = set(ends.get(a["id"],())) & set(ends.get(b["id"],()))
                if not any(np.linalg.norm(p-nodes[key])<EPS for key in shared):
                    raise SketchError("Profile boundaries intersect or touch.",[a["id"],b["id"]])
    table={e["id"]:e for e in curves}; unused=set(ends); ordered=[e for e in curves if e["kind"] == "circle"]
    while unused:
        identifier=min(unused); start,current=ends[identifier]
        loop=[]
        while True:
            unused.remove(identifier); e=deepcopy(table[identifier]); a,b=ends[identifier]
            reverse = a != start if not loop else a != current
            # The first curve starts at its stored start node.
            if not loop:
                reverse=False; current=a
            next_node=a if reverse else b
            if reverse:
                if e["kind"] == "line":
                    e["points"]=e["points"][::-1]
                else:
                    e["reverse"]=True
            loop.append(e); current=next_node
            if current == start:
                break
            identifier=next(i for i in incidence[current] if i in unused)
        area=0.
        for e in loop:
            if e["kind"] == "line":
                a,b=e["points"]; area+=_cross(a,b)/2
            else:
                a,b=e["start"],e["end"]; x,y=e["center"]; r=e["radius"]
                segment=(r*x*(math.sin(b)-math.sin(a))-r*y*(math.cos(b)-math.cos(a))+r*r*(b-a))/2
                area+=-segment if e.get("reverse") else segment
        if abs(area)<EPS**2:
            raise SketchError("The profile must enclose an area.",[e["id"] for e in loop])
        ordered.extend(loop)
    return ordered
