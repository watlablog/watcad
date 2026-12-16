"""CAD definitions and transactions. No Qt, VTK, or native handles here."""

from copy import deepcopy
from dataclasses import dataclass, field
import math

import numpy as np

TOL = 1e-5
KINDS = ("Pad", "Pocket", "Shaft", "Groove")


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

    def clone(self):
        return deepcopy(self)

    def allocate(self):
        value = self.next_id
        self.next_id += 1
        return value

    def sketch(self, identifier):
        return next(s for s in self.sketches if s["id"] == identifier)

    def add_sketch(self, support, entities, axis=None):
        sketch = {"id": self.allocate(), "name": f"Sketch.{len(self.sketches) + 1}",
                  "support": deepcopy(support), "entities": deepcopy(entities), "axis": axis}
        self.assign_entity_ids(sketch)
        self.sketches.append(sketch)
        return sketch

    def assign_entity_ids(self, sketch):
        for entity in sketch["entities"]:
            if "id" not in entity:
                entity["id"] = self.allocate()

    def add_feature(self, kind, sketch_id, **parameters):
        feature = {"id": self.allocate(), "name": f"{kind}.{1 + sum(f['kind'] == kind for f in self.features)}",
                   "kind": kind, "sketch_id": sketch_id, "length": 10., "angle": 360.,
                   "reverse": False, "through_all": False, "axis_mode": "V"}
        feature.update(parameters)
        self.features.append(feature)
        return feature

    def payload(self):
        seen = set()
        ids = [s["id"] for s in self.sketches] + [f["id"] for f in self.features]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate document identifiers.")
        for sketch in self.sketches:
            if sketch.get("version") == 2:
                from .sketch import validate, constraint_residual, ANGLE_TOL, DIST_TOL
                validate(sketch)
                for c in sketch["constraints"]:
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
        for feature in self.features:
            if feature["kind"] not in KINDS:
                raise ValueError("Unknown feature type.")
            sketch = self.sketch(feature["sketch_id"])
            native_sketch = deepcopy(sketch)
            if sketch.get("version") == 2:
                from .sketch import closed_profiles
                native_sketch["entities"] = closed_profiles(sketch)
                axes = [e for e in sketch["entities"] if e["kind"] == "line" and e.get("axis") and e.get("construction")]
                if not axes:
                    axes = [e for e in sketch["entities"] if e["kind"] == "line" and e.get("construction")]
                if feature["axis_mode"] == "construction" and len(axes)>1:
                    raise ValueError("Keep one Construction Axis for this revolution sketch.")
                if axes:
                    from .sketch import curve
                    native_sketch["axis"] = curve(sketch, ("e", axes[0]["id"]))["points"]
            support = sketch["support"]
            if "feature" in support and support["feature"] not in seen:
                raise ValueError("Sketch support is missing or creates a dependency cycle.")
            if not sketch["entities"]:
                raise ValueError("Draw a closed profile before creating a feature.")
            if not math.isfinite(feature["length"]) or feature["length"] <= TOL:
                raise ValueError("Length must be a positive finite number.")
            if not math.isfinite(feature["angle"]) or not 0 < feature["angle"] <= 360:
                raise ValueError("Angle must be greater than 0 and no greater than 360 degrees.")
            axis = {"H": [[0., 0.], [1., 0.]], "V": [[0., 0.], [0., 1.]]}.get(feature["axis_mode"], native_sketch["axis"])
            if feature["kind"] in ("Shaft", "Groove"):
                if axis is None or not np.isfinite(axis).all() or np.linalg.norm(np.subtract(axis[1], axis[0])) < TOL:
                    raise ValueError("Select a valid sketch axis.")
                normal = np.array([-(axis[1][1] - axis[0][1]), axis[1][0] - axis[0][0]], dtype=float)
                normal /= np.linalg.norm(normal)
                minimum, maximum = float("inf"), -float("inf")
                for entity in native_sketch["entities"]:
                    if entity["kind"] == "circle":
                        d = np.dot(np.subtract(entity["center"], axis[0]), normal)
                        low, high = d - entity["radius"], d + entity["radius"]
                    elif entity["kind"] == "arc":
                        theta = math.atan2(normal[1], normal[0])
                        angles = [entity["start"], entity["end"]]
                        for a in (theta, theta + math.pi):
                            a = (a - entity["start"]) % (2 * math.pi) + entity["start"]
                            if a <= entity["end"]:
                                angles.append(a)
                        pts = np.array(entity["center"]) + entity["radius"] * np.column_stack((np.cos(angles), np.sin(angles)))
                        values = (pts - axis[0]) @ normal
                        low, high = values.min(), values.max()
                    else:
                        values = (np.asarray(entity["points"]) - axis[0]) @ normal
                        low, high = values.min(), values.max()
                    minimum, maximum = min(minimum, low), max(maximum, high)
                if minimum < -TOL and maximum > TOL:
                    raise ValueError("The profile must stay on one side of the rotation axis.")
            features.append({**feature, "sketch": native_sketch, "axis": axis or [[0, 0], [0, 1]]})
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


def evaluate(document):
    from . import _watcad_native
    from .viewdata import DisplayData
    features, sketches = document.payload()
    snapshot = _watcad_native.evaluate_document(features, sketches)
    if snapshot["mesh"]:
        data = DisplayData.from_snapshot(snapshot)
        if (not np.isfinite(data.points).all() or not np.isfinite(data.normals).all()
                or not all(np.isfinite(edge).all() for edge in data.edges)
                or data.triangles.min() < 0 or data.triangles.max() >= len(data.points)
                or set(data.face_ids) != set(range(len(snapshot["faces"])))):
            raise ValueError("The model did not produce a complete finite display mesh.")
    return snapshot


class History:
    """Only validated documents can enter the global undo stack."""
    def __init__(self, document, snapshot):
        self.document, self.snapshot = document.clone(), snapshot
        self.initial = document.clone()
        self.undo_stack, self.redo_stack = [], []
        self.revision = 0

    @property
    def dirty(self):
        return self.document != self.initial

    def commit(self, document, snapshot):
        self.undo_stack.append((self.document, self.snapshot))
        self.document, self.snapshot = document.clone(), snapshot
        self.redo_stack.clear()
        self.revision += 1

    def undo(self):
        if not self.undo_stack:
            return False
        self.redo_stack.append((self.document, self.snapshot))
        self.document, self.snapshot = self.undo_stack.pop()
        self.revision += 1
        return True

    def redo(self):
        if not self.redo_stack:
            return False
        self.undo_stack.append((self.document, self.snapshot))
        self.document, self.snapshot = self.redo_stack.pop()
        self.revision += 1
        return True
