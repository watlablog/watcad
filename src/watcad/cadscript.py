"""Execute validated WATCAD commands on an isolated, editable Part revision.

The operations below deliberately use the same Sketcher, history and topology
identities as manual commands. The caller alone can commit or save a result.
"""

import math
import re

import numpy as np

from . import external, sketch as sk, scriptops
from .cadscript_api import HANDLERS, parse, reference
from .document import evaluate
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
    if (not field or feature.get("through_all") or "limit_plane" in feature
            or field == "angle" and feature.get("mode") == "lengths"):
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
        self.aliases = {}
        self.candidates = {}
        self.overrides = {}
        self.measure_pair = None
        self.measurements = []
        self.bolts = []
        self.defaults = []
        self.checks = []
        self.post_checks = []
        self.owners = {body}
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
        if name in self.aliases:
            key = self.aliases[name]
            if key[0] not in kinds:
                raise ValueError(f"Expected a {' or '.join(kinds)} for {name}.")
            return key, None
        if not re.fullmatch(r"s[1-9][0-9]*", name) or int(name[1:]) > len(self.selection):
            raise ValueError(f"Selection {name} is unavailable.")
        key, side, _ = self.selection[int(name[1:]) - 1]
        if not key or key[0] not in kinds:
            raise ValueError(f"Select a {' or '.join(kinds)} for {name}.")
        return key, side

    def object_key(self, name):
        return scriptops.object_key(self, name)

    def body_id(self, name):
        key = self.object_key(name)
        if key[0] != "body" or "pending" in self.doc.body(key[1]):
            raise ValueError(f"{name} is not a usable Body.")
        return key[1]

    def activate(self, owner):
        self.body = owner
        self.owners.add(owner)
        self.prefix = None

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
        key = self.object_key(name)
        if key[0] == "geometry":
            return {"geometry": key[1]}
        if key[0] not in ("face", "plane"):
            raise ValueError("Choose a plane or planar face.")
        if key[0] == "plane":
            return {"plane": key[1]}
        if key not in self.geometry()["topology_keys"]["face"] or len(key[3]) != 1:
            raise ValueError("Select a unique face earlier in the modeling history.")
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
        if text not in self.aliases and re.fullmatch("p[1-9][0-9]*", text) and int(text[1:]) in self.current["points"]:
            return "p", int(text[1:])
        if hasattr(self, "draft_selection") and re.fullmatch(r"s[1-9][0-9]*(?:\.(start|end|center))?", text):
            from .scriptsketch import selection_ref
            name, _, suffix = text.partition(".")
            ref = selection_ref(self, name)
            if ref[0] == "c":
                raise ValueError("A constraint is not geometry.")
            if not suffix:
                return ref
            if ref[0] == "external" and suffix == "center":
                record = self.current["external_refs"][ref[1]]
                center = record["geometry"].get("center")
                if center is not None:
                    return external.attach(self.current, dict(record, center=True,
                        geometry={"kind": "point", "points": [center]}))
            if ref[0] != "e":
                raise ValueError("Select a curve for an endpoint or center.")
            text = f"eid{ref[1]}.{suffix}"
        if text.startswith("s") or re.fullmatch(r"g[1-9][0-9]*(?:\.center)?", text) or text.removesuffix(".center") in self.aliases:
            name = text.removesuffix(".center")
            key = self.object_key(name)
            if key[0] not in ("edge", "point", "geometry"):
                raise ValueError("Choose a projectable 3D point or curve.")
            snap = self.geometry()
            frame = external.support_frame(snap, self.current["support"])
            index = key[1] if key[0] == "geometry" else snap["topology_keys"][key[0]].index(key)
            source = external.external_candidate(snap, frame, key[0], index, center=text != name)
            return external.attach(self.current, source)
        match = re.fullmatch(r"e(?:id)?([1-9][0-9]*)(?:\.(start|end|center))?", text)
        if not match:
            raise ValueError(f"Unknown sketch reference {text}.")
        if text.startswith("eid"):
            entity = sk.entity(self.current, ("e", int(match[1])))
        elif int(match[1]) <= len(self.current["entities"]):
            entity = self.current["entities"][int(match[1]) - 1]
        else:
            raise ValueError(f"Unknown sketch reference {text}.")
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
            from .scriptsketch import relation
            relation(self, kind, refs, a.get("value"))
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

    def command(self, call):
        name, a = call.name, call.args
        if name in HANDLERS:
            HANDLERS[name].command(self, name, a)
        elif name in ("new_body", "use_body", "simple_bolt", "find_element", "appearance",
                      "reset_property", "edit_measure") or name.startswith("measure_"):
            if self.current is not None:
                raise ValueError("Finish the sketch before starting another operation.")
            if name == "new_body":
                body = self.doc.add_body()
                if a["alias"]:
                    scriptops.register(self, a["alias"], ("body", body["id"]))
                self.activate(body["id"])
                self.bind("body", body, "new_body")
            elif name == "use_body":
                self.activate(self.body_id(a["body"]))
            elif name == "simple_bolt":
                from .scriptbolt import simple_bolt
                simple_bolt(self, a)
            elif name == "find_element":
                scriptops.find_element(self, a)
            elif name == "edit_measure":
                scriptops.edit_measure(self, a)
            elif name.startswith("measure_"):
                scriptops.measure(self, name, a)
            else:
                scriptops.appearance(self, a)
        elif name in ("plate", "bracket", "stepped_shaft"):
            self.primitive(name, a)
        elif name in ("corner_holes", "hole_pattern"):
            self.holes(name, a)
        elif name == "sketch":
            self.begin(a["support"])
        elif name in ("set_parameter", "set_dimension"):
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
            self.prefix = None
        else:
            self.sketch_command(name, a)


def execute(document, code, *, body_id=0, selection=(), evaluator=evaluate, rebuild=None,
            overrides=None, measure_pair=None, initial_snapshot=None, documents=None):
    """Return a verified draft and its exact preview. Never mutate the active document."""
    from .cadscript_verify import verify
    calls = parse(code)
    engine = _Builder(document.clone(), body_id, selection, evaluator)
    engine.documents = documents or {}
    engine.overrides = overrides or {}
    engine.measure_pair = measure_pair
    try:
        query = all(c.name in ("find_element", "use_body", "parents_children") or
                    c.name.startswith("measure_") and not c.args.get("keep") for c in calls)
        if query and initial_snapshot is not None:
            engine.prefix = initial_snapshot
        if rebuild is not None:
            from .cadscript_rebuild import update
            update(engine, parse(rebuild["code"]), calls, rebuild["bindings"])
        else:
            for call in calls:
                engine.line = call.line
                engine.command(call)
            if engine.current is not None:
                engine.solve(engine.current)
        snapshot = engine.geometry() if query else evaluator(engine.doc)
        for check in engine.post_checks:
            check(snapshot)
        if rebuild and any(c.name == "simple_bolt" for c in calls):
            from .cadscript_rebuild import verify_bolts
            verify_bolts(engine, calls, snapshot)
        if not query and (rebuild or any(c.name != "set_parameter" for c in calls)):
            for sid, solved in snapshot.get("resolved_sketches", {}).items():
                engine.doc.sketch(sid).update(solved)
        report = verify(engine, calls, snapshot)
        report.update(region_preview=getattr(engine, "region_preview", None), owner=engine.body,
                      owners=sorted(engine.owners), aliases=engine.aliases, bolts=engine.bolts,
                      candidates=engine.candidates, measurements=engine.measurements, query=query,
                      defaults=engine.defaults)
        report["checks"].extend(engine.checks)
        return engine.doc, snapshot, engine.bindings, report
    except (ValueError, RuntimeError, KeyError, IndexError, TypeError, StopIteration, ArithmeticError) as exc:
        message = str(exc) or "The required feature or reference is unavailable."
        raise ValueError(f"Line {engine.line}: {message}") from exc
