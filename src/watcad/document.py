"""CAD definitions and transactions. No Qt, VTK, or native handles here."""

from copy import deepcopy
from dataclasses import dataclass, field
import math

import numpy as np

from .references import LINEAR, check_profile_side, fixed_frame, prepare_reference, resolve_geometry
from .session import DocumentSession

TOL = 1e-5
KINDS = ("Pad", "Pocket", "Shaft", "Groove")
DRESS_UP_KINDS = ("EdgeFillet", "Chamfer")


def rectangle(x, y, width, height):
    if width <= TOL or height <= TOL:
        raise ValueError("Width and height must be positive.")
    return {"kind": "rectangle", "points": [[x, y], [x + width, y], [x + width, y + height], [x, y + height]]}


def circle(x, y, diameter):
    return {"kind": "circle", "center": [x, y], "radius": diameter / 2}


def profile(points):
    return {"kind": "profile", "points": [list(point) for point in points]}


def outline(entity, samples=72):
    if entity["kind"] in ("line", "arc", "point"):
        from .sketch import samples as sample_curve
        return sample_curve(entity, samples)
    if entity["kind"] == "circle":
        angles = np.linspace(0, 2 * math.pi, samples + 1)
        return np.array(entity["center"]) + entity["radius"] * np.column_stack((np.cos(angles), np.sin(angles)))
    points = np.array(entity["points"], dtype=float)
    return np.vstack((points, points[0]))


def _intersects(a, b, c, d):
    def orient(p, q, r):
        v, w = q - p, r - p
        return v[0] * w[1] - v[1] * w[0]
    values = [orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)]
    if values[0] * values[1] < 0 and values[2] * values[3] < 0:
        return True
    return any(abs(v) < TOL and np.all(p >= np.minimum(u, w) - TOL)
               and np.all(p <= np.maximum(u, w) + TOL)
               for v, p, u, w in ((values[0], c, a, b), (values[1], d, a, b),
                                  (values[2], a, c, d), (values[3], b, c, d)))


def validate_entities(entities):
    for entity in entities:
        if entity["kind"] == "circle":
            values = [*entity["center"], entity["radius"]]
            if entity["radius"] <= TOL:
                raise ValueError("Circle diameter must be positive.")
        else:
            points = np.array(entity["points"], dtype=float)
            if points.ndim != 2 or points.shape[1] != 2 or len(points) < 3:
                raise ValueError("A closed profile needs at least three vertices.")
            values = points.ravel()
            if np.any(np.linalg.norm(points - np.roll(points, 1, axis=0), axis=1) < TOL):
                raise ValueError("Remove coincident profile vertices.")
            area = sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(points, np.roll(points, -1, axis=0)))
            if abs(area) < TOL ** 2:
                raise ValueError("The profile must enclose an area.")
            for i in range(len(points)):
                for j in range(i + 1, len(points)):
                    if j == i + 1 or (i == 0 and j == len(points) - 1):
                        continue
                    if _intersects(points[i], points[(i + 1) % len(points)], points[j], points[(j + 1) % len(points)]):
                        raise ValueError("The profile intersects itself.")
        if not np.isfinite(values).all():
            raise ValueError("Coordinates and dimensions must be finite numbers.")
    for i, first in enumerate(entities):
        for second in entities[i + 1:]:
            if first["kind"] == second["kind"] == "circle":
                d = np.linalg.norm(np.array(first["center"]) - second["center"])
                if abs(first["radius"] - second["radius"]) - TOL <= d <= first["radius"] + second["radius"] + TOL:
                    raise ValueError("Profiles must not intersect or touch.")
            elif first["kind"] == "circle" or second["kind"] == "circle":
                circ, polygon = (first, second) if first["kind"] == "circle" else (second, first)
                points = outline(polygon)
                for a, b in zip(points[:-1], points[1:]):
                    delta = b - a
                    start = a - circ["center"]
                    roots = np.roots([np.dot(delta, delta), 2 * np.dot(start, delta),
                                      np.dot(start, start) - circ["radius"] ** 2])
                    if any(abs(t.imag) < TOL and -TOL <= t.real <= 1 + TOL for t in roots):
                        raise ValueError("Profiles must not intersect or touch.")
            else:
                a, b = outline(first), outline(second)
                if any(_intersects(p, q, r, s) for p, q in zip(a[:-1], a[1:]) for r, s in zip(b[:-1], b[1:])):
                    raise ValueError("Profiles must not intersect or touch.")


@dataclass
class PartDocument:
    name: str = "Part1"
    sketches: list[dict] = field(default_factory=list)
    features: list[dict] = field(default_factory=list)
    next_id: int = 1
    bodies: list[dict] = field(default_factory=lambda: [{"id": 0, "name": "PartBody"}])
    name_counters: dict[str, int] = field(default_factory=lambda: {"Body": 1})
    appearance: dict[tuple, dict] = field(default_factory=dict)
    # Immutable SMB payloads are shared between revisions. Operations refer
    # to their digest, so copying a solid does not duplicate its bytes.
    solids: dict[str, bytes] = field(default_factory=dict)

    def clone(self):
        return deepcopy(self)

    def allocate(self):
        # Document IDs are also the creation order across all bodies. Editing
        # keeps that position, and deleting never renumbers surviving inputs.
        value = self.next_id
        self.next_id += 1
        return value

    def sketch(self, identifier):
        return next(s for s in self.sketches if s["id"] == identifier)

    def body(self, identifier):
        return next(b for b in self.bodies if b["id"] == identifier)

    def _name(self, kind):
        number = self.name_counters.get(kind, 0) + 1
        names = {item["name"] for item in (*self.bodies, *self.features, *self.sketches)}
        while f"{kind}.{number}" in names:
            number += 1
        self.name_counters[kind] = number
        return f"{kind}.{number}"

    def add_body(self):
        body = {"id": self.allocate(), "name": self._name("Body")}
        self.bodies.append(body)
        return body

    def add_sketch(self, support, entities, axis=None, *, body_id=0):
        sketch = {"id": self.allocate(), "name": self._name("Sketch"), "body_id": body_id,
                  "support": deepcopy(support), "entities": deepcopy(entities), "axis": axis}
        self.assign_entity_ids(sketch)
        self.sketches.append(sketch)
        return sketch

    def assign_entity_ids(self, sketch):
        for entity in sketch["entities"]:
            if "id" not in entity:
                entity["id"] = self.allocate()

    def add_feature(self, kind, sketch_id, *, body_id=None, **parameters):
        if body_id is None:
            body_id = next((s.get("body_id", 0) for s in self.sketches if s["id"] == sketch_id), 0)
        feature = {"id": self.allocate(), "name": self._name(kind), "body_id": body_id,
                   "kind": kind, "sketch_id": sketch_id, "length": 10., "angle": 360.,
                   "reverse": False, "through_all": False, "axis_mode": "V"}
        feature.update(parameters)
        self.features.append(feature)
        return feature

    def add_dress_up(self, kind, targets=(), *, body_id=0, **parameters):
        """Store the selected objects. Resolve the actual perimeter at each rebuild."""
        if kind not in DRESS_UP_KINDS:
            raise ValueError("Choose Edge Fillet or Chamfer.")
        feature = {"id": self.allocate(), "name": self._name(kind), "body_id": body_id,
                   "kind": kind, "targets": deepcopy(list(targets)), "tangent": True,
                   "reverse": False, "flipped": [], "radius": 1., "length1": 1.,
                   "length2": 1., "angle": 45., "mode": "angle"}
        feature.update(parameters)
        self.features.append(feature)
        return feature

    def before_feature(self, identifier):
        """Replay all bodies up to, but excluding, the edited feature."""
        previous = self.clone()
        previous.features = [f for f in previous.features if f["id"] < identifier]
        previous.sketches = [s for s in previous.sketches if s["id"] < identifier]
        previous.bodies = [b for b in previous.bodies if b["id"] < identifier]
        return previous

    def before_sketch(self, identifier):
        """A sketch may only reference topology created before its own step."""
        return self.before_feature(identifier)

    def payload(self):
        seen = set()
        bodies = {b["id"] for b in self.bodies}
        if 0 not in bodies:
            raise ValueError("PartBody must exist.")
        pending = {b["id"] for b in self.bodies if "pending" in b}
        if 0 in pending:
            raise ValueError("PartBody cannot be a pending paste.")
        ids = [e["id"] for e in (*self.bodies, *self.sketches, *self.features)]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate document identifiers.")
        for item in (*self.sketches, *self.features):
            owner = item.get("body_id", 0)
            if owner in pending:
                raise ValueError("Resolve the pasted body's references before using it.")
            if owner not in bodies or owner >= item["id"]:
                raise ValueError(f"{item['name']}: Select an existing earlier body.")
        feature_ids = {f["id"]: f.get("body_id", 0) for f in self.features}
        for sketch in self.sketches:
            if sketch.get("external_refs"):
                from .external import validate_sources
                validate_sources(sketch, feature_ids)
            support = sketch["support"]
            if fixed_frame(support) is None:
                source = support.get("feature")
                if source not in feature_ids or source >= sketch["id"] or "role" not in support:
                    raise ValueError(f"{sketch['name']}: Sketch support is missing or creates a dependency cycle.")
            if sketch.get("version") == 2:
                from .sketch import validate, constraint_residual, ANGLE_TOL, DIST_TOL
                validate(sketch)
                for c in sketch["constraints"]:
                    if c.get("reference"):
                        continue
                    tolerance = ANGLE_TOL if c["kind"] in ("parallel", "perpendicular", "angle") else DIST_TOL
                    if np.max(np.abs(constraint_residual(sketch, c))) > tolerance:
                        raise ValueError("Solve the sketch constraints before building the model.")
            else:
                validate_entities(sketch["entities"])
            if sketch["axis"] is not None:
                axis = np.asarray(sketch["axis"], dtype=float)
                if axis.shape != (2, 2) or not np.isfinite(axis).all() or np.linalg.norm(axis[1]-axis[0]) < TOL:
                    raise ValueError("An axis needs two finite, different points.")
        features = []
        for feature in sorted(self.features, key=lambda f: f["id"]):
            if feature["kind"] == "Solid":
                if any(feature_ids[fid] == feature["body_id"] for fid in seen):
                    raise ValueError("A result solid must be the first operation in its body.")
                data = self.solids.get(feature["solid_id"])
                if not data:
                    raise ValueError("Missing result solid data.")
                features.append({**feature, "data": data})
                seen.add(feature["id"])
                continue
            if feature["kind"] in DRESS_UP_KINDS:
                if not feature["targets"]:
                    raise ValueError(f"{feature['name']}: Select an edge or a face.")
                owner = feature["body_id"]
                for target in feature["targets"]:
                    kind, body, _, roles = target["key"]
                    if (kind not in ("edge", "face") or body != owner or not roles
                            or any(fid not in seen or feature_ids[fid] != owner for fid, _ in roles)):
                        raise ValueError(f"{feature['name']}: Select earlier geometry in the target body.")
                features.append(deepcopy(feature))
                seen.add(feature["id"])
                continue
            if feature["kind"] not in KINDS:
                raise ValueError("Unknown feature type.")
            try:
                sketch = self.sketch(feature["sketch_id"])
            except StopIteration:
                raise ValueError("Select a valid profile sketch.") from None
            if sketch["id"] >= feature["id"]:
                raise ValueError("Choose an earlier profile sketch to avoid a dependency cycle.")
            if sketch.get("body_id", 0) != feature.get("body_id", 0):
                raise ValueError("Select a profile in the target body.")
            native_sketch = deepcopy(sketch)
            if sketch.get("version") == 2:
                from .sketch import closed_profiles
                native_sketch["entities"] = closed_profiles(sketch)
            support = sketch["support"]
            if "feature" in support and support["feature"] not in seen:
                raise ValueError("Sketch support is missing or creates a dependency cycle.")
            if not sketch["entities"]:
                raise ValueError("Draw a closed profile before creating a feature.")
            if not math.isfinite(feature["length"]) or feature["length"] <= TOL:
                raise ValueError("Length must be a positive finite number.")
            if not math.isfinite(feature["angle"]) or not 0 < feature["angle"] <= 360:
                raise ValueError("Angle must be greater than 0 and no greater than 360 degrees.")
            linear = feature["kind"] in LINEAR
            field_name = "direction_ref" if linear else "axis_ref"
            ref = prepare_reference(self, feature, seen)
            local = ref.get("sketch_id") == sketch["id"]
            # Validate references whose frames are known without consulting
            # the solid. The native resolver checks every step again after
            # rebuilding its support, including moving faces and edges.
            if local:
                if linear:
                    raise ValueError("The extrusion direction is parallel to the sketch plane.")
                check_profile_side(native_sketch["entities"], *ref["points"])
            elif (fixed_frame(support) is not None and ref["kind"] not in ("face", "edge")
                  and ("support" not in ref or fixed_frame(ref["support"]) is not None)):
                frames = {sketch["id"]: fixed_frame(support)}
                if "support" in ref:
                    frames[ref["sketch_id"]] = fixed_frame(ref["support"])
                resolve_geometry({"frames": frames}, feature, ref, native_sketch["entities"])
            features.append({**feature, "sketch": native_sketch, field_name: ref,
                             "axis": ref["points"] if local else [[0, 0], [0, 1]]})
            seen.add(feature["id"])
        return features, deepcopy(self.sketches)


def sample_document():
    document = PartDocument()
    sketch = document.add_sketch({"plane": "XY"}, [rectangle(0, 0, 100, 60)])
    pad = document.add_feature("Pad", sketch["id"])
    holes = document.add_sketch({"feature": pad["id"], "role": 2},
                                [circle(x, y, 6) for x, y in ((10, 10), (10, 50), (90, 10), (90, 50))])
    document.add_feature("Pocket", holes["id"], through_all=True)
    from .sketch import normalize, add_constraint, solve, ORIGIN
    document.sketches = [normalize(s) for s in document.sketches]
    base, holes = document.sketches
    for e, value in zip(base["entities"][:2], (100, 60)):
        add_constraint(base, "length", [("e", e["id"])], value)
    for e in holes["entities"]:
        center = e["center"]
        for kind, value in zip(("dx", "dy"), holes["points"][center]):
            add_constraint(holes, kind, [ORIGIN, ("p", center)], value)
        add_constraint(holes, "diameter", [("e", e["id"])], 6)
    document.sketches = [solve(s).sketch for s in document.sketches]
    return document


def evaluate(document, *, recovery_for=None, export_bodies=()):
    """Validate the complete draft, including later consumers of rebuilt faces."""
    from .dependencies import DependencyGraph
    from .rebuild import RebuildFailure, recovery_options, verify_properties
    try:
        snapshot = _evaluate_document(document, export_bodies)
        verify_properties(document, snapshot)
        if diagnostics := snapshot.get("rebuild_diagnostics"):
            graph = DependencyGraph(document)
            snapshot["rebuild_diagnostics"] = {fid: report.with_dependents(graph)
                                               for fid, report in diagnostics.items()}
        return snapshot
    except RebuildFailure as error:
        error.diagnostic = error.diagnostic.with_dependents(DependencyGraph(document))
        if error.diagnostic.feature_id == recovery_for:
            # Only the active edit can propose a parameter change. Trial
            # evaluations never request further proposals.
            error.options = recovery_options(document, error, evaluate)
        raise


def _evaluate_document(document, export_bodies=()):
    """Resolve projections in history order before building their consumers."""
    linked = sorted(s["id"] for s in document.sketches if s.get("external_refs"))
    if not linked:
        return _evaluate_native(document, export_bodies)
    from .external import resolve, validate_sources
    draft = document.clone()
    owners = {f["id"]: f.get("body_id", 0) for f in draft.features}
    resolved = {}
    previous_step = None
    for sid in linked:
        sketch = draft.sketch(sid)
        validate_sources(sketch, owners)
        if not any(ref.get("key") for ref in sketch["external_refs"].values()):
            continue
        # Adjacent sketches can share a source BRep. Resolving each new
        # prefix after solving earlier sketches also updates any sweep axes.
        step = max(fid for fid in owners if fid < sid)
        if step != previous_step:
            prefix = _evaluate_native(draft.before_sketch(sid))
            previous_step = step
        resolved[sid] = resolve(sketch, prefix)
        sketch.update(resolved[sid])
    snapshot = _evaluate_native(draft, export_bodies)
    snapshot["resolved_sketches"] = resolved
    return snapshot


def _evaluate_native(document, export_bodies=()):
    from . import _watcad_native
    from .rebuild import rebuild
    from .viewdata import DisplayData, assemble_snapshot
    features, sketches = document.payload()
    build = rebuild if any(f["kind"] in DRESS_UP_KINDS for f in features) else _watcad_native.evaluate_document
    snapshot = build(features, sketches, **({"export_bodies": tuple(export_bodies)} if export_bodies else {}))
    # The UI can write the producing kernel version without importing SMLib.
    snapshot["kernel_commit"] = _watcad_native.kernel_commit
    native = snapshot["bodies"]
    snapshot["bodies"] = {
        b["id"]: native.get(b["id"], {"mesh": None, "metrics": None, "faces": [], "edge_refs": []})
        for b in document.bodies
    }
    # Keep the original single-body interface. A sum of volumes would double
    # count overlapping bodies and is not a volume of the part.
    snapshot["metrics"] = snapshot["bodies"][0]["metrics"] if len(document.bodies) == 1 else None
    snapshot = assemble_snapshot(snapshot)
    if snapshot["mesh"]:
        data = DisplayData.from_snapshot(snapshot)
        if (not np.isfinite(data.points).all() or not np.isfinite(data.normals).all()
                or not all(np.isfinite(edge).all() for edge in data.edges)
                or data.triangles.min() < 0 or data.triangles.max() >= len(data.points)
                or set(data.face_ids) != set(range(len(snapshot["faces"])))):
            raise ValueError("The model did not produce a complete finite display mesh.")
    return snapshot


def _resolved_document(document, snapshot):
    """Clone the actual solved revision including positions from the worker."""
    draft = document.clone()
    for sid, resolved in snapshot.get("resolved_sketches", {}).items():
        sketch = draft.sketch(sid)
        for field_name in ("points", "entities", "external_refs", "constraints"):
            sketch[field_name] = deepcopy(resolved[field_name])
    from .graphics import prune_appearance
    prune_appearance(draft, snapshot)
    if draft.solids:
        from .partcodec import prune_solids
        prune_solids(draft)
    return draft


class History:
    """Only validated documents can enter the global undo stack."""
    def __init__(self, document, snapshot):
        self.document, self.snapshot = _resolved_document(document, snapshot), snapshot
        self.initial = self.document.clone()
        self.session = DocumentSession()
        self.session.remember_ids(self.document)
        self.undo_stack, self.redo_stack = [], []
        self.active_body_id = 0
        self.hidden_bodies = set()
        self.revision = 0

    @property
    def dirty(self):
        return self.document != self.initial

    def draft(self):
        """Create an editable revision without reusing IDs from an undone branch."""
        draft = self.document.clone()
        draft.next_id = self.session.next_id
        for sketch in draft.sketches:
            if "next" in sketch:
                sketch["next"] = self.session.sketch_next[sketch["id"]]
        return draft

    def _entry(self):
        return (self.document, self.snapshot, self.active_body_id,
                self.hidden_bodies.copy(), self.session.model_revision)

    def commit(self, document, snapshot, *, activate=None):
        bodies = {b["id"] for b in document.bodies if "pending" not in b}
        if activate is not None and activate not in bodies:
            raise ValueError("The requested work body does not exist.")
        resolved = _resolved_document(document, snapshot)
        entry = self._entry()
        self.session.record("commit", self.document, resolved)
        self.session.remember_ids(resolved)
        self.undo_stack.append(entry)
        self.document, self.snapshot = resolved, snapshot
        if activate is not None:
            self.active_body_id = activate
        elif self.active_body_id not in bodies:
            self.active_body_id = 0
        self.hidden_bodies.intersection_update(bodies)
        self.redo_stack.clear()
        self.revision += 1

    def _restore(self, action, source, destination):
        if not source:
            return False
        entry = self._entry()
        old_ids = {b["id"] for b in self.document.bodies if "pending" not in b}
        document, snapshot, active, hidden, model_revision = source[-1]
        self.session.record(action, self.document, document, model_revision)
        destination.append(entry)
        source.pop()
        # A Save As changes the name of the entire part, including earlier edits.
        document.name = self.document.name
        self.document, self.snapshot = document, snapshot
        new_ids = {b["id"] for b in self.document.bodies if "pending" not in b}
        # Restore the work object when crossing a body insertion/deletion.
        # Ordinary feature edits leave the user's view choices alone.
        if old_ids != new_ids:
            self.active_body_id = active
            self.hidden_bodies.intersection_update(new_ids)
            self.hidden_bodies.update(hidden - old_ids)
        self.revision += 1
        return True

    def undo(self):
        return self._restore("undo", self.undo_stack, self.redo_stack)

    def redo(self):
        return self._restore("redo", self.redo_stack, self.undo_stack)
