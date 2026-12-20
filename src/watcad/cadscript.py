"""Execute validated WATCAD commands on an isolated, editable Part revision.

The operations below deliberately use the same Sketcher, history and topology
identities as manual commands. The caller alone can commit or save a result.
"""

import math
import re

import numpy as np

from . import external, sketch as sk
from .cadscript_api import parse, reference
from .document import evaluate
from .dressup import candidate
from .references import PLANES

__all__ = ["parse", "reference", "execute"]

_SWEEPS = {"pad": "Pad", "pocket": "Pocket", "shaft": "Shaft", "groove": "Groove"}
_DIMS = {"dx", "dy", "distance", "length", "angle", "radius", "diameter"}
_RELATIONS = {"horizontal", "vertical", "parallel", "perpendicular", "tangent", "equal",
              "concentric", "coincident", "symmetry", "midpoint", "fix"}
_FIELDS = {"Pad": {"length": "length"}, "Pocket": {"length": "length"},
           "Shaft": {"angle": "angle"}, "Groove": {"angle": "angle"},
           "EdgeFillet": {"radius": "radius"}, "Chamfer": {"length": "length1", "angle": "angle"}}


def _edit_field(feature, args):
    name = next(k for k in ("length", "angle", "radius") if args[k] is not None)
    field = _FIELDS.get(feature["kind"], {}).get(name)
    if not field or feature.get("through_all") or (field == "angle" and feature.get("mode") == "lengths"):
        raise ValueError(f"{name} is not a driving parameter of {feature['name']}.")
    return field, args[name]


def _driving(sketch, ident):
    c = next((c for c in sketch["constraints"] if c["id"] == ident), None)
    if not c or c.get("reference") or c["kind"] not in _DIMS:
        raise ValueError(f"Missing or read-only dimension d{ident} in {sketch['name']}.")
    return c


def _rectangle_edges(snapshot, support):
    """Match real perimeter edges in the face frame, independent of enumeration and sense."""
    frame = external.support_frame(snapshot, support)
    side = support["feature"], support["role"]
    sides = [[], []]
    for i, key in enumerate(snapshot["topology_keys"]["edge"]):
        if not key or side not in key[3] or key[2] != "line":
            continue
        projection = external.external_candidate(snapshot, frame, "edge", i)
        p, q = projection["geometry"]["points"]
        fixed = [j for j in (0, 1) if abs(p[j] - q[j]) < sk.DIST_TOL]
        if len(fixed) != 1:
            raise ValueError("Corner holes need a rectangular face aligned with its sketch axes.")
        axis = fixed[0]
        sides[axis].append((p[axis], projection))
    if any(len(pair) != 2 for pair in sides):
        raise ValueError("Select one rectangular face with four straight outer edges.")
    for pair in sides:
        pair.sort(key=lambda entry: entry[0])
    for axis in (0, 1):
        for _, projection in sides[1 - axis]:
            ends = sorted(p[axis] for p in projection["geometry"]["points"])
            if any(abs(a - b) > sk.EPS for a, (b, _) in zip(ends, sides[axis])):
                raise ValueError("The four edges do not form a complete rectangle.")
    return sides


class _Builder:
    def __init__(self, doc, body, selection, evaluator):
        self.doc, self.body, self.selection, self.evaluator = doc, body, selection, evaluator
        self.current = self.prefix = None
        self.bindings = []
        self.dofs = {}
        self.changed = set()
        self.line = 1
        if not any(b["id"] == body and "pending" not in b for b in doc.bodies):
            raise ValueError("Choose a valid work body.")

    def bind(self, kind, item, role):
        self.bindings.append(dict(line=self.line, kind=kind, id=item["id"], role=role))

    def geometry(self):
        if self.prefix is None:
            # A cache entry must not point at a draft that is about to mutate.
            self.prefix = self.evaluator(self.doc.work_prefix(self.body).clone())
        return self.prefix

    def pick(self, name, *kinds):
        if not re.fullmatch(r"s[1-9][0-9]*", name) or int(name[1:]) > len(self.selection):
            raise ValueError(f"Selection {name} is unavailable.")
        key, side, _ = self.selection[int(name[1:]) - 1]
        if not key or key[0] not in kinds:
            raise ValueError(f"Select a {' or '.join(kinds)} for {name}.")
        return key, side

    def existing(self, kind, name):
        if name.startswith("s"):
            key, _ = self.pick(name, kind)
            ident = key[1]
        elif re.fullmatch(("f" if kind == "feature" else "k") + r"[1-9][0-9]*", name):
            ident = int(name[1:])
        else:
            raise ValueError(f"Expected a {kind} ID or selection.")
        return self.by_id(kind, ident)

    def by_id(self, kind, ident):
        table = self.doc.features if kind == "feature" else self.doc.sketches
        item = next((e for e in table if e["id"] == ident), None)
        if not item or item.get("body_id", 0) != self.body:
            raise ValueError(f"The target {kind} is missing or belongs to another body.")
        if kind == "sketch" and item.get("version") != 2:
            raise ValueError("Open this legacy sketch in Sketcher before editing its dimensions.")
        return item

    def support(self, name):
        if name in PLANES:
            return {"plane": name}
        if name == "top":
            snap = self.geometry()
            metrics = snap["bodies"][self.body]["metrics"]
            candidates = [f for i, f in enumerate(snap["faces"])
                          if f["body_id"] == self.body and f["planar"] and metrics
                          and snap["topology_keys"]["face"][i]
                          and np.cross(f["frame"]["u"], f["frame"]["v"])[2] > 1 - 1e-8
                          and abs(f["frame"]["o"][2] - metrics["bounds"][1][2]) < sk.EPS]
            if len(candidates) != 1:
                raise ValueError("No unique top face. Select a planar face and use its selection ID.")
            return {k: candidates[0][k] for k in ("feature", "role")}
        key, _ = self.pick(name, "face", "plane")
        if key[0] == "plane":
            return {"plane": key[1]}
        if key[1] != self.body or key not in self.geometry()["topology_keys"]["face"]:
            raise ValueError("Select a unique face in the work body.")
        (fid, role), = key[3]
        support = {"feature": fid, "role": role}
        external.support_frame(self.geometry(), support)
        return support

    def begin(self, support, role="profile"):
        if self.current is not None:
            raise ValueError("Finish the previous sketch with a feature first.")
        item = self.doc.add_sketch(self.support(support), [], body_id=self.body)
        item.update(sk.normalize(item))
        self.bind("sketch", item, role)
        self.current = item
        return item

    def solve(self, item):
        if not item["entities"]:
            raise ValueError("Draw at least one sketch element.")
        result = sk.solve(item)
        if not result.success:
            raise ValueError(result.message or "Sketch constraints could not be solved.")
        item.update(result.sketch)
        self.dofs[item["id"]] = result.dof

    def dimension(self, role, kind, refs, value):
        c = sk.add_constraint(self.current, kind, refs, value)
        self.bind("sketch", self.current, f"{role}:{c['id']}")

    def sweep(self, kind, *, sketch=None, **options):
        item = self.current
        if sketch is not None:
            if item is not None:
                raise ValueError("Use the current sketch or an existing sketch, not both.")
            item = self.existing("sketch", sketch)
        if not item:
            raise ValueError("Start a sketch or specify its ID.")
        self.solve(item)
        feature = self.doc.add_feature(kind, item["id"], **options)
        self.bind("feature", feature, kind.lower())
        self.prefix = self.current = None

    def reference(self, text):
        if text in ("O", "H", "V"):
            return {"O": sk.ORIGIN, "H": sk.H_AXIS, "V": sk.V_AXIS}[text]
        if text.startswith("s"):
            name = text.removesuffix(".center")
            key, _ = self.pick(name, "edge", "point")
            snap = self.geometry()
            frame = external.support_frame(snap, self.current["support"])
            index = snap["topology_keys"][key[0]].index(key)
            source = external.external_candidate(snap, frame, key[0], index, center=text != name)
            return external.attach(self.current, source)
        match = re.fullmatch(r"e([1-9][0-9]*)(?:\.(start|end|center))?", text)
        if not match or int(match[1]) > len(self.current["entities"]):
            raise ValueError(f"Unknown sketch reference {text}.")
        entity = self.current["entities"][int(match[1]) - 1]
        ref = ("e", entity["id"])
        if match[2] is None:
            return ref
        if match[2] == "center" and "center" in entity:
            return "p", entity["center"]
        if match[2] in ("start", "end") and entity["kind"] in ("line", "arc"):
            return sk.endpoints(self.current, ref)[int(match[2] == "end")]
        raise ValueError(f"{text} is not a point on this entity.")

    def sketch_command(self, name, a):
        item = self.current
        if not item:
            raise ValueError("Start a sketch first.")
        if name == "line":
            ref = sk.add_line(item, (a["x1"], a["y1"]), (a["x2"], a["y2"]), a["construction"], auto=False)
        elif name == "rectangle":
            x, y = a["x"], a["y"]
            ref = sk.add_rectangle(item, (x, y), (x + a["width"], y + a["height"]), auto=False)[0]
        elif name == "circle":
            ref = sk.add_circle(item, (a["x"], a["y"]), a["d"] / 2)
        elif name == "arc":
            ref = sk.add_arc(item, (a["x"], a["y"]), a["r"], math.radians(a["start"]), math.radians(a["end"]))
        else:
            kind = a.get("kind", name)
            if kind not in (_DIMS if name == "dimension" else _RELATIONS):
                raise ValueError("Unknown dimension or constraint.")
            refs = [self.reference(r) for r in a.get("refs", a.values())]
            if name == "dimension":
                self.dimension("dimension", kind, refs, a["value"])
            else:
                c = sk.add_constraint(item, kind, refs)
                self.bind("sketch", item, f"constraint:{c['id']}")
            return
        self.bind("sketch", item, f"{name}:{ref[1]}")

    def polygon(self, points):
        """A closed rectilinear sketch, anchored at (0,0)."""
        item = self.begin("XY")
        refs = [sk.add_line(item, a, b, auto=False) for a, b in zip(points, points[1:] + points[:1])]
        for i, ref in enumerate(refs):
            prev = sk.endpoints(item, refs[i-1])[1]
            vertex = sk.endpoints(item, ref)[0]
            sk.add_constraint(item, "coincident", [prev, vertex])
            horizontal = points[i][1] == points[(i+1) % len(points)][1]
            sk.add_constraint(item, "horizontal" if horizontal else "vertical", [ref])
        sk.add_constraint(item, "coincident", [sk.endpoints(item, refs[0])[0], sk.ORIGIN])
        return refs

    def primitive(self, name, a):
        if any(f.get("body_id", 0) == self.body for f in self.doc.features):
            raise ValueError(f"{name} needs an empty body.")
        if name == "stepped_shaft":
            points = [(0, 0)]
            x = 0
            for d, length in a["sections"]:
                points.extend([(x, d/2), (x + length, d/2)])
                x += length
            refs = self.polygon(points + [(x, 0)])
            for i, (d, length) in enumerate(a["sections"]):
                ref = refs[2*i + 1]
                self.dimension(f"length{i}", "length", [ref], length)
                self.dimension(f"radius{i}", "dy", [sk.ORIGIN, sk.endpoints(self.current, ref)[0]], d/2)
            self.sweep("Shaft", axis_mode="H")
            return
        w, h, t = a["width"], a["height"], a["thickness"]
        if name == "plate":
            refs = self.polygon([(0, 0), (w, 0), (w, h), (0, h)])
        else:
            if min(w, h) <= t:
                raise ValueError("Bracket thickness must be smaller than both legs.")
            refs = self.polygon([(0, 0), (w, 0), (w, t), (t, t), (t, h), (0, h)])
            self.dimension("thickness", "length", [refs[1]], t)
            sk.add_constraint(self.current, "equal", [refs[1], refs[4]])
        self.dimension("width", "length", [refs[0]], w)
        self.dimension("height", "length", [refs[-1]], h)
        self.sweep("Pad", length=a.get("depth", t))

    def holes(self, name, a):
        if a.get("body") not in (None, f"b{self.body}"):
            raise ValueError("The supplied body does not match the work body.")
        item = self.begin(a["support"], "holes")
        if "feature" not in item["support"]:
            raise ValueError("Choose an existing planar face for the holes.")
        linked = name == "corner_holes"
        if linked:
            sides = _rectangle_edges(self.geometry(), item["support"])
            offset = a["offset"]
            if offset <= a["d"]/2 or any(pair[1][0] - pair[0][0] <= 2*offset + a["d"] for pair in sides):
                raise ValueError("Corner holes need clearance from each other and both edges.")
            corners = [(i, j) for i in range(2) for j in range(2)]
            centers = [tuple(sides[k][index][0] + (1 - 2*index)*offset for k, index in enumerate(c))
                       for c in corners]
        else:
            centers = a["centers"]
        for i, center in enumerate(centers):
            ref = sk.add_circle(item, center, a["d"]/2)
            p = sk.endpoints(item, ref)[0]
            if not i:
                first = ref
                self.dimension("diameter", "diameter", [ref], a["d"])
            else:
                sk.add_constraint(item, "equal", [first, ref])
            for j, label in enumerate(("x", "y")):
                if linked:
                    edge = external.attach(item, sides[j][corners[i][j]][1])
                    self.dimension(f"{label}{i}", "distance", [p, edge], offset)
                else:
                    self.dimension(f"{label}{i}", "d" + label, [sk.ORIGIN, p], center[j])
        self.sweep("Pocket", length=a.get("depth") or 10., through_all=a.get("depth") is None)

    def dress(self, name, a):
        snap = self.geometry()
        kind = "EdgeFillet" if name == "fillet" else "Chamfer"
        params = (dict(radius=a["radius"]) if name == "fillet" else
                  dict(length1=a["length"], angle=a["angle"], reverse=a["reverse"]))
        feature = self.doc.add_dress_up(kind, body_id=self.body, tangent=a["tangent"], **params)
        for text in a["targets"]:
            if text in ("top", "top_outer"):
                support = self.support("top")
                side = (support["feature"], support["role"])
                if text == "top":
                    keys = [("face", self.body, "face", (side,))]
                else:
                    keys = [edge["key"] for pair in _rectangle_edges(snap, support) for _, edge in pair]
            else:
                key, side = self.pick(text, "edge", "face")
                keys = [key]
            for key in keys:
                index = snap["topology_keys"][key[0]].index(key)
                target = candidate(snap, feature, key[0], index, side)
                if target not in feature["targets"]:
                    feature["targets"].append(target)
        self.bind("feature", feature, name)
        self.prefix = None

    def command(self, call):
        name, a = call.name, call.args
        if name in ("plate", "bracket", "stepped_shaft"):
            self.primitive(name, a)
        elif name in ("corner_holes", "hole_pattern"):
            self.holes(name, a)
        elif name == "sketch":
            self.begin(a["support"])
        elif name in _SWEEPS:
            params = {"reverse": a["reverse"]}
            if name in ("shaft", "groove"):
                axis = a["axis"]
                if axis in ("X", "Y", "Z"):
                    params["axis_ref"] = {"kind": "global", "axis": axis}
                elif axis in ("H", "V"):
                    params["axis_mode"] = axis
                else:
                    raise ValueError("Select an H, V, X, Y or Z axis.")
                params["angle"] = a["angle"]
            else:
                params["length"] = a.get("length") or a.get("depth") or 10.
                params["through_all"] = name == "pocket" and a["depth"] is None
            self.sweep(_SWEEPS[name], sketch=a["sketch"], **params)
        elif name in ("set_parameter", "set_dimension", "fillet", "chamfer"):
            if self.current:
                raise ValueError("Finish the sketch with a feature first.")
            if name == "set_parameter":
                feature = self.existing("feature", a["feature"])
                field, value = _edit_field(feature, a)
                feature[field] = value
                self.changed.add(f"f{feature['id']}.{field}")
                self.bind("feature", feature, "parameter")
            elif name == "set_dimension":
                item = self.existing("sketch", a["sketch"])
                ident = int(str(a["dimension"]).removeprefix("d"))
                _driving(item, ident)["value"] = a["value"]
                self.solve(item)
                self.changed.add(f"k{item['id']}.d{ident}")
                self.bind("sketch", item, f"dimension:{ident}")
            else:
                self.dress(name, a)
            self.prefix = None
        else:
            self.sketch_command(name, a)


def execute(document, code, *, body_id=0, selection=(), evaluator=evaluate, rebuild=None):
    """Return a verified draft and its exact preview. Never mutate the active document."""
    from .cadscript_verify import verify
    calls = parse(code)
    engine = _Builder(document.clone(), body_id, selection, evaluator)
    try:
        if rebuild is not None:
            from .cadscript_rebuild import update
            update(engine, parse(rebuild["code"]), calls, rebuild["bindings"])
        else:
            for call in calls:
                engine.line = call.line
                engine.command(call)
            if engine.current is not None:
                engine.solve(engine.current)
        snapshot = evaluator(engine.doc)
        if rebuild or any(c.name != "set_parameter" for c in calls):
            for sid, solved in snapshot.get("resolved_sketches", {}).items():
                engine.doc.sketch(sid).update(solved)
        report = verify(engine, calls, snapshot)
        return engine.doc, snapshot, engine.bindings, report
    except (ValueError, RuntimeError, KeyError, IndexError, TypeError, StopIteration, ArithmeticError) as exc:
        message = str(exc) or "The required feature or reference is unavailable."
        raise ValueError(f"Line {engine.line}: {message}") from exc
