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
    return ref[0] in ("p", "o", "start", "end") or (ref[0] == "e" and entity(sketch, ref)["kind"] == "point")


def curve(sketch, ref):
    if ref == H_AXIS:
        return {"kind": "line", "points": [[0., 0.], [1., 0.]], "construction": True}
    if ref == V_AXIS:
        return {"kind": "line", "points": [[0., 0.], [0., 1.]], "construction": True}
    e = deepcopy(entity(sketch, ref))
    if e["kind"] == "line":
        e["points"] = [list(position(sketch, ("p", e[k]))) for k in ("p1", "p2")]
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


def add_rectangle(sketch, a, b, dimensions=False):
    x, y = a; xx, yy = b
    if min(abs(xx-x), abs(yy-y)) < EPS:
        raise SketchError("Width and height must be positive.")
    corners = [[x,y], [xx,y], [xx,yy], [x,yy]]
    refs = [add_line(sketch, corners[i], corners[(i+1)%4], auto=True) for i in range(4)]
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
            ap = [position(sketch, (k,refs[0][1])) for k in ("start","end")]
            bp = [position(sketch, (k,refs[1][1])) for k in ("end","start")]
            residual += np.concatenate([reflect(p)-q for p,q in zip(ap,bp)]).tolist()
        return residual
    if kind == "drag":
        return position(sketch,refs[0])-c["target"]
    raise SketchError(f"Unknown constraint: {kind}.")


def add_constraint(sketch, kind, refs, value=None, label=None):
    refs = [tuple(r) for r in refs]
    one = {"horizontal", "vertical", "fix", "length", "radius", "diameter"}
    expected = 1 if kind in one else 3 if kind == "symmetry" else 2
    if len(refs) != expected:
        raise SketchError(f"Select {expected} element(s) for {kind}.")
    pts = [is_point(sketch,r) for r in refs]
    kinds = ["point" if p else curve(sketch,r)["kind"] for r,p in zip(refs,pts)]
    round_kinds = {"circle", "arc"}
    valid = True
    if kind in ("horizontal", "vertical", "length"):
        valid = kinds == ["line"]
    elif kind in ("radius", "diameter"):
        valid = kinds[0] in round_kinds
    elif kind in ("parallel", "perpendicular", "angle"):
        valid = kinds == ["line", "line"]
    elif kind in ("dx", "dy"):
        valid = all(pts)
    elif kind == "concentric":
        valid = all(k in round_kinds for k in kinds)
    elif kind == "equal":
        valid = kinds == ["line", "line"] or all(k in round_kinds for k in kinds)
    elif kind == "coincident":
        valid = all(pts) or any(pts) or kinds == ["line","line"] or kinds == ["circle","circle"]
    elif kind == "distance":
        valid = all(pts) or (any(pts) and "line" in kinds) or kinds == ["line","line"]
    elif kind == "tangent":
        valid = not any(pts) and any(k in round_kinds for k in kinds) and all(k in round_kinds | {"line"} for k in kinds)
    elif kind == "symmetry":
        valid = kinds[2] == "line" and (all(pts[:2]) or kinds[0] == kinds[1] and kinds[0] in round_kinds | {"line"})
    if not valid:
        raise SketchError(f"Unsupported selection for {kind}. Select compatible points or curves.")
    if len(set(refs)) != len(refs):
        raise SketchError("Select different elements.")
    dimensions = {"length", "distance", "radius", "diameter", "dx", "dy", "angle"}
    if kind in dimensions and (value is None or not math.isfinite(value) or kind in {"length","radius","diameter"} and value <= EPS or kind == "distance" and value < 0):
        raise SketchError("Enter a valid finite dimension.")
    c = {"id": allocate(sketch), "kind": kind, "refs": refs}
    if value is not None:
        c["value"] = float(value)
    if label is not None:
        c["label"] = list(label)
    if kind == "fix":
        c["fixed"] = list(_geometry_values(sketch,refs[0]))
    if kind == "distance" and not all(pts):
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
    if any(old["kind"] == kind and old["refs"] == refs for old in sketch["constraints"]):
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


def solve(sketch, drag=None, timeout=2.):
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
    constraints = deepcopy(result["constraints"])
    if drag:
        for index,(ref,target) in enumerate(drag if isinstance(drag,list) else [drag]):
            constraints.append({"id":-1-index,"kind":"drag","refs":[tuple(ref)],"target":target})
    angular = {"parallel", "perpendicular", "angle"}
    scale = max(1., float(np.max(np.abs(initial))) if initial else 1.)
    def residual(x):
        update(x)
        values = []
        for c in constraints:
            values.extend(np.atleast_1d(constraint_residual(result,c)) * (scale if c["kind"] in angular else 1))
        return np.array(values, dtype=float)
    started = time.monotonic()
    def callback(_):
        if time.monotonic()-started > timeout:
            raise StopIteration
    try:
        validate(result)
        if not initial or not constraints:
            return SolveResult(result, True, len(initial), free=[e["id"] for e in result["entities"]])
        lower, upper = np.full(len(initial),-np.inf), np.full(len(initial),np.inf)
        for i, (_,_,key) in enumerate(variables):
            if key == "radius":
                lower[i] = EPS * 1.001
        options={}
        if len(initial)>60:
            # Constraint locality limits numerical differentiation to a few
            # graph colors rather than two residual calls per coordinate.
            def dependencies(ref):
                kind,identifier=ref
                if kind == "p":
                    return {i for i,(t,key,_) in enumerate(variables) if t == "point" and key == identifier}
                if kind in ("o","h","v"):
                    return set()
                e=table[identifier]
                keys={e[k] for k in ("p1","p2","center","point") if k in e}
                return {i for i,(t,key,_) in enumerate(variables) if t == "point" and key in keys or t == "entity" and key == identifier}
            counts=[len(np.atleast_1d(constraint_residual(result,c))) for c in constraints]
            sparsity=lil_matrix((sum(counts),len(initial)),dtype=int); row=0
            for c,count in zip(constraints,counts):
                columns=sorted(set().union(*(dependencies(r) for r in c["refs"])))
                sparsity[row:row+count,columns]=1; row+=count
            options={"jac_sparsity":sparsity.tocsr(),"tr_solver":"lsmr"}
        solution = least_squares(residual, initial, bounds=(lower,upper), method="trf", jac="3-point",
                                 ftol=1e-11, xtol=1e-11, gtol=1e-11, max_nfev=120, callback=callback, **options)
        update(solution.x)
        validate(result)
        errors = {c["id"]:float(np.max(np.abs(constraint_residual(result,c)))) for c in constraints}
        failed = [c["id"] for c in constraints if errors[c["id"]] > (ANGLE_TOL if c["kind"] in angular else DIST_TOL)]
        if failed:
            return SolveResult(deepcopy(sketch),False,errors=errors,problem=failed,
                               message="Constraints could not be satisfied. Check the highlighted constraints." if solution.status != -2 else "Sketch solving timed out. Reduce the edit and try again.")
        for c in constraints:
            if c["kind"] == "coincident":
                refs=c["refs"]
                points=[is_point(result,r) for r in refs]
                if any(points) and not all(points):
                    p,e=(position(result,refs[0]),curve(result,refs[1])) if points[0] else (position(result,refs[1]),curve(result,refs[0]))
                    if e["kind"] == "arc" and not _on(e,p):
                        return SolveResult(deepcopy(sketch),False,problem=[c["id"]],message="The coincident point lies outside the arc. Adjust its sweep first.")
            if c["kind"] == "tangent":
                a,b=[curve(result,r) for r in c["refs"]]
                if a["kind"] == "line" or b["kind"] == "line":
                    line,circ=(a,b) if a["kind"] == "line" else (b,a)
                    center=np.array(circ["center"]); u=_unit(line)
                    contact=np.array(line["points"][0])+np.dot(center-line["points"][0],u)*u
                    contacts=[(circ,contact)]
                else:
                    delta=np.subtract(b["center"],a["center"]); d=np.linalg.norm(delta)
                    if d<DIST_TOL:
                        return SolveResult(deepcopy(sketch),False,problem=[c["id"]],message="Identical circles do not define a tangent contact.")
                    u=delta/d
                    side_a,side_b=(1,-1) if c["branch"] == "external" else (c["side"],c["side"])
                    contacts=[(a,np.array(a["center"])+side_a*a["radius"]*u),(b,np.array(b["center"])+side_b*b["radius"]*u)]
                if any(e["kind"] == "arc" and not _on(e,p) for e,p in contacts):
                    return SolveResult(deepcopy(sketch),False,problem=[c["id"]],message="The tangent contact lies outside the arc. Adjust its sweep first.")
        # Diagnose the persistent system, excluding the temporary mouse target.
        persistent_rows = sum(len(np.atleast_1d(constraint_residual(result,c))) for c in result["constraints"])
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
        return SolveResult(result,True,len(initial)-rank,errors,free)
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
        p,q = np.array(a["points"]); r,s = np.array(b["points"])
        den = _cross(q-p,s-r)
        if abs(den) < 1e-12:
            return []
        candidates = [p + _cross(r-p,s-r)/den*(q-p)]
    elif a["kind"] == "line" or b["kind"] == "line":
        line,circ = (a,b) if a["kind"] == "line" else (b,a)
        p,q = np.array(line["points"]); d = q-p; f = p-circ["center"]
        roots = np.roots([np.dot(d,d),2*np.dot(f,d),np.dot(f,f)-circ["radius"]**2])
        candidates = [p+float(t.real)*d for t in roots if abs(t.imag) < 1e-9]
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


def trim(sketch, ref, xy):
    """Return a candidate, removed preview curve and removed constraint IDs."""
    candidate = deepcopy(sketch)
    original = entity(candidate,ref)
    e = curve(candidate,ref)
    if e["kind"] not in ("line","circle","arc"):
        raise SketchError("Select a line, circle or arc to trim.")
    cuts = []
    for other in materialize(candidate):
        if other["id"] != e["id"] and other["kind"] != "point":
            cuts += [_parameter(e,p) for p in intersections(e,other)]
    lo,hi = (0.,1.) if e["kind"] == "line" else (e.get("start",0.),e.get("end",TAU))
    cuts = sorted({round(t,10) for t in cuts if lo+DIST_TOL < t < hi-DIST_TOL})
    clicked = _parameter(e,xy)
    if e["kind"] == "circle":
        # Include the angle-zero intersection; it is not a circle endpoint.
        for other in materialize(candidate):
            if other["id"] != e["id"] and other["kind"] != "point":
                cuts += [_parameter(e,p) for p in intersections(e,other)]
        cuts = sorted({round(t%TAU,10) for t in cuts})
        if len(cuts) < 2:
            left,right = 0.,TAU; intervals=[]
        else:
            left = max((t for t in cuts if t <= clicked),default=cuts[-1]-TAU)
            right = min((t for t in cuts if t > clicked),default=cuts[0]+TAU)
            intervals = [(right,left+TAU)]
    else:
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
        safe = replacements and c["kind"] in {"horizontal","vertical","parallel","perpendicular","angle","radius","diameter","concentric","equal","tangent"}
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
    prune_points(candidate)
    return candidate,removed,removed_ids


def prune_points(sketch):
    used={e[k] for e in sketch["entities"] for k in ("p1","p2","center","point") if k in e}
    for c in sketch["constraints"]:
        used.update(r[1] for r in c["refs"] if r[0] == "p")
    sketch["points"]={key:p for key,p in sketch["points"].items() if key in used}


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
