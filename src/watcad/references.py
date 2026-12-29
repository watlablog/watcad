"""Parametric sweep references and their world-space preview geometry.

Linked references carry identities and are resolved at their history step.
Isolated planes and axes instead store their last valid world coordinates.
"""

from copy import deepcopy
from itertools import product
import math

import numpy as np

PLANES = {
    "XY": {"o": [0, 0, 0], "u": [1, 0, 0], "v": [0, 1, 0]},
    "YZ": {"o": [0, 0, 0], "u": [0, 1, 0], "v": [0, 0, 1]},
    "ZX": {"o": [0, 0, 0], "u": [0, 0, 1], "v": [1, 0, 0]},
}
LINEAR = ("Pad", "Pocket")
DIST_TOL = 1e-5
ANGLE_TOL = 1e-6


def _vector(value):
    try:
        point = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        raise ValueError("An isolated reference needs finite 3D coordinates.") from None
    if point.shape != (3,) or not np.isfinite(point).all():
        raise ValueError("An isolated reference needs finite 3D coordinates.")
    return point


def fixed_frame(support):
    """Return a fixed sketch frame, or None for a linked face."""
    if "isolated" in support:
        frame = support["isolated"]
        if not isinstance(frame, dict) or "plane" in support or "feature" in support:
            raise ValueError("Invalid isolated sketch plane.")
        _vector(frame.get("o"))
        axes = np.array([_vector(frame.get(key)) for key in ("u", "v")])
        if not np.allclose(axes @ axes.T, np.eye(2), atol=ANGLE_TOL, rtol=0):
            raise ValueError("The isolated sketch plane needs perpendicular unit axes.")
        return frame
    if "plane" in support:
        if support["plane"] not in PLANES:
            raise ValueError("Unknown reference plane.")
        return PLANES[support["plane"]]
    return None


def object_name(document, item):
    """Qualify the source of a line, face or edge in a multi-body part."""
    if len(document.bodies) == 1:
        return item["name"]
    return document.body(item.get("body_id", 0))["name"] + " / " + item["name"]


def _sketch(document, sid):
    try:
        return document.sketch(sid)
    except StopIteration:
        raise ValueError("The referenced sketch is missing. Select a sketch again.") from None


def _sketch_axis(sid, axis):
    return {"kind": "sketch_axis", "sketch_id": sid, "axis": axis}


def default_axis(sketch):
    if not sketch:
        return None
    if sketch.get("version") != 2:
        return _sketch_axis(sketch["id"], "construction") if sketch.get("axis") else None
    axes = [e for e in sketch["entities"] if e.get("axis") and e.get("construction") and e["kind"] == "line"]
    if len(axes) == 1:
        return {"kind": "line", "sketch_id": sketch["id"], "entity_id": axes[0]["id"]}
    return None


def feature_reference(document, feature):
    """An explicit null selection is distinct from a legacy axis_mode."""
    if feature["kind"] in LINEAR:
        return feature.get("direction_ref", {"kind": "normal"})
    if "axis_ref" in feature:
        return feature["axis_ref"]
    sid = feature.get("sketch_id")
    if sid is None:
        return None
    mode = feature.get("axis_mode", "V")
    if mode == "construction":
        sketch = _sketch(document, sid)
        explicit = default_axis(sketch)
        if explicit:
            return explicit
        lines = [e for e in sketch["entities"] if e["kind"] == "line" and e.get("construction")]
        if len(lines) == 1:
            return {"kind": "line", "sketch_id": sid, "entity_id": lines[0]["id"]}
        if len(lines) > 1:
            raise ValueError("Keep one Construction Axis or select a specific line.")
        return None
    return _sketch_axis(sid, mode)


def reference_name(document, ref):
    if not ref:
        return "No selection"
    kind = ref["kind"]
    if kind == "geometry":
        return document.geometry(ref["geometry"])["name"]
    if kind == "isolated":
        return "Isolated"
    if kind == "global":
        return f'{ref["axis"]} Axis'
    if kind == "normal":
        return "Normal to profile"
    if kind == "plane":
        return f'{ref["plane"]} plane'
    if kind in ("sketch_axis", "line", "sketch_circle"):
        sketch = _sketch(document, ref["sketch_id"])
        if kind == "sketch_axis":
            label = "Construction Axis" if ref["axis"] == "construction" else f'{ref["axis"]} Direction'
        elif kind == "sketch_circle":
            eid = ref["entity_id"]
            curve = next((e["kind"] for e in sketch["entities"] if e["id"] == eid), "missing")
            label = f"{curve.title()}.{eid} axis"
        else:
            eid = ref["entity_id"]
            axis = any(e["id"] == eid and e.get("axis") for e in sketch["entities"])
            label = f'{"Axis" if axis else "Line"}.{eid}'
        return f'{object_name(document, sketch)} / {label}'

    def feature_name(fid):
        feature = next((f for f in document.features if f["id"] == fid), None)
        return object_name(document, feature) if feature else "Missing"

    def face_label(fid, role):
        feature = next((f for f in document.features if f["id"] == fid), None)
        if feature and feature.get("kind") == "CircularPattern":
            label = "Current Solid" if feature["seed_id"] is None else face_label(feature["seed_id"], role >> 9)
            return f'Instance {(role & 511) + 1} · {label}'
        # The native wall tag encodes the source curve and segment ordinal.
        if role >= 1100:
            curve, segment = divmod(role - 100, 1000)
            return f"Wall {curve}" + (f".{segment + 1}" if segment else "")
        return {1: "Start", 2: "End"}.get(role, f"Face {role}")

    if kind == "center_axis":
        shape, roles = ref["target"]["key"]
        label = "Cylinder" if shape == "face" else shape.title()
        source = feature_name(roles[0][0]) + " / " + " × ".join(face_label(*pair) for pair in roles)
        return f"{source} · {label} axis"
    if kind == "face":
        return f'{feature_name(ref["feature"])} / {face_label(ref["feature"], ref["role"])} face'
    if kind == "edge":
        (a, r), (b, s) = ref["faces"]
        first = feature_name(a)
        second = "" if a == b else feature_name(b) + " / "
        return f"Edge {first} / {face_label(a, r)} × {second}{face_label(b, s)}"
    return "Unknown reference"


def _local_points(sketch, ref):
    if ref["kind"] == "line":
        eid = ref.get("entity_id")
        entity = next((e for e in sketch["entities"] if e["id"] == eid), None)
        if entity is None or entity["kind"] != "line":
            raise ValueError("The reference line is missing. Select another line.")
        if sketch.get("version") == 2:
            from .sketch import curve
            return curve(sketch, ("e", eid))["points"]
        return entity["points"]
    axis = ref.get("axis")
    if axis in ("H", "V"):
        return [[0., 0.], [1., 0.] if axis == "H" else [0., 1.]]
    if axis == "construction" and sketch.get("axis") is not None:
        return sketch["axis"]
    raise ValueError("Select a valid sketch axis.")


def prepare_reference(document, feature, seen, *, ranks=None):
    """Bind sketch entities and check dependencies before entering SMLib."""
    if ranks is None:
        earlier = document.predecessors(feature)
    else:
        earlier = None

    def precedes(identifier):
        if earlier is not None:
            return identifier in earlier
        return ranks[identifier] < ranks[feature["id"]]

    linear = feature["kind"] in LINEAR
    ref = deepcopy(feature_reference(document, feature))
    if not isinstance(ref, dict):
        raise ValueError("Select an extrusion direction." if linear else "Select a rotation axis.")
    kind = ref.get("kind")
    if kind in ("normal", "plane", "face") and not linear:
        raise ValueError("A rotation axis must be a straight line.")
    dependencies = []
    if kind == "geometry":
        item = next((g for g in document.geometry_features if g["id"] == ref.get("geometry")), None)
        if not item or not precedes(item["id"]):
            raise ValueError("Choose an earlier construction line or plane.")
        if item["kind"] != "Line" and not linear:
            raise ValueError("A rotation axis must be a straight line.")
    elif kind == "isolated":
        _vector(ref.get("o"))
        direction = _vector(ref.get("d"))
        size = np.linalg.norm(direction)
        if not np.isfinite(size) or size < DIST_TOL:
            raise ValueError("The isolated direction is undefined.")
        ref["d"] = (direction / size).tolist()
    elif kind == "global":
        if ref.get("axis") not in ("X", "Y", "Z"):
            raise ValueError("Select X, Y or Z Axis.")
    elif kind == "plane":
        if ref.get("plane") not in PLANES:
            raise ValueError("Select a reference plane.")
    elif kind in ("sketch_axis", "line"):
        sketch = _sketch(document, ref.get("sketch_id"))
        if not precedes(sketch["id"]):
            raise ValueError("This reference points forward in history or creates a cycle. Choose an earlier sketch.")
        if kind == "sketch_axis" and (linear or sketch["id"] != feature["sketch_id"]):
            raise ValueError("Choose an axis from the profile sketch.")
        ref["points"] = _local_points(sketch, ref)
        points = np.asarray(ref["points"], dtype=float)
        if points.shape != (2, 2) or not np.isfinite(points).all() or math.dist(*points) < DIST_TOL:
            raise ValueError("A reference line needs two different points.")
        ref["support"] = deepcopy(sketch["support"])
        if "feature" in ref["support"]:
            dependencies.append(ref["support"]["feature"])
    elif kind in ("face", "edge"):
        faces = [[ref.get("feature"), ref.get("role")]] if kind == "face" else ref.get("faces", [])
        if (not isinstance(faces, (list, tuple)) or len(faces) != (1 if kind == "face" else 2)
                or not all(isinstance(pair, (list, tuple)) and len(pair) == 2
                           and all(isinstance(v, int) and v > 0 for v in pair) for pair in faces)):
            raise ValueError("This reference has no unique face identity. Select another element.")
        dependencies.extend(pair[0] for pair in faces)
        if kind == "edge":
            ref["faces"] = sorted(map(list, faces))
            if ref["faces"][0] == ref["faces"][1]:
                raise ValueError("This edge is ambiguous. Select another edge.")
            owners = {f.get("body_id", 0) for f in document.features if f["id"] in dependencies}
            if len(owners) > 1:
                raise ValueError("Both faces of a straight edge must belong to the same body.")
    elif kind != "normal":
        raise ValueError("Unknown direction or axis reference.")
    if any(fid not in seen or not precedes(fid) for fid in dependencies):
        raise ValueError("The reference is missing or creates a dependency cycle. Choose an earlier feature.")
    return ref


def _normal(frame):
    return np.cross(frame["u"], frame["v"]).astype(float)


def through_distance(bounds, frame, direction):
    n = _normal(frame)
    projection = np.dot(n, direction)
    if abs(projection) <= ANGLE_TOL:
        raise ValueError("The extrusion direction is parallel to the sketch plane.")
    corners = np.asarray(list(product(*zip(*bounds))))
    return max(0., float(np.max(((corners - frame["o"]) @ n) / projection))) + 1.


def _line(snapshot, ref, frame):
    kind = ref["kind"]
    if kind == "geometry":
        from .geohistory import axis
        ref = axis(snapshot.get("geometries", {}), ref, True)
        kind = ref["kind"]
    if kind == "isolated":
        return _vector(ref.get("o")), _vector(ref.get("d"))
    if kind == "global":
        return np.zeros(3), np.eye(3)["XYZ".index(ref["axis"])]
    if kind == "normal":
        return np.asarray(frame["o"]), _normal(frame)
    if kind == "plane":
        return np.zeros(3), _normal(PLANES[ref["plane"]])
    if kind == "face":
        faces = [f for f in snapshot["faces"] if (f["feature"], f["role"]) == (ref["feature"], ref["role"])]
        if len(faces) != 1 or not faces[0]["planar"]:
            raise ValueError("The face is missing, split or not planar. Select a unique planar face.")
        other = faces[0]["frame"]
        return np.asarray(other["o"]), _normal(other)
    if kind == "edge":
        matches = [e for e in snapshot.get("edge_refs", ()) if e and e["faces"] == ref["faces"]]
        if len(matches) != 1:
            raise ValueError("The straight edge is missing or ambiguous. Select another edge.")
        a, b = np.asarray(matches[0]["points"], dtype=float)
    else:
        other = snapshot["frames"].get(ref["sketch_id"])
        if other is None:
            raise ValueError("Choose a sketch available before this feature.")
        a, b = np.asarray(other["o"]) + np.asarray(ref["points"]) @ np.asarray([other["u"], other["v"]])
    return a, b-a


def check_profile_side(entities, a, b, *, off_plane=False):
    """Use exact extrema along the normal to the projected rotation axis."""
    normal = np.array([a[1]-b[1], b[0]-a[0]], dtype=float)
    size = np.linalg.norm(normal)
    if size <= ANGLE_TOL:
        raise ValueError("A rotation axis perpendicular to the sketch cannot sweep a solid.")
    minimum, maximum = profile_extents(entities, a, normal / size)
    if minimum < -DIST_TOL and maximum > DIST_TOL:
        raise ValueError("The profile must stay on one side of the rotation axis.")
    if off_plane and minimum <= DIST_TOL and maximum >= -DIST_TOL:
        raise ValueError("The profile must stay clear of the projected off-plane axis.")


def profile_extents(entities, a, normal):
    """Exact range of (point - a) dot normal, including extrema inside arcs."""
    scale = np.linalg.norm(normal)
    minimum, maximum = math.inf, -math.inf
    for entity in entities:
        if entity.get("construction") or entity["kind"] == "point":
            continue
        if entity["kind"] == "circle":
            d = np.dot(np.subtract(entity["center"], a), normal)
            radius = entity["radius"] * scale
            low, high = d-radius, d+radius
        else:
            if entity["kind"] == "arc":
                angles = [entity["start"], entity["end"]]
                theta = math.atan2(normal[1], normal[0])
                for t in (theta, theta+math.pi):
                    t = (t-entity["start"]) % math.tau + entity["start"]
                    if t <= entity["end"]:
                        angles.append(t)
                points = np.array(entity["center"]) + entity["radius"] * np.column_stack((np.cos(angles), np.sin(angles)))
            else:
                points = entity["points"]
            values = np.subtract(points, a) @ normal
            low, high = values.min(), values.max()
        minimum, maximum = min(minimum, low), max(maximum, high)
    return minimum, maximum


def resolve_geometry(snapshot, feature, ref, entities):
    """Resolve an already prepared reference using the pre-feature snapshot."""
    frame = snapshot["frames"].get(feature["sketch_id"])
    if frame is None:
        raise ValueError("Choose a profile available before this feature.")
    origin = np.asarray(frame["o"], dtype=float)
    n = _normal(frame)
    a, d = _line(snapshot, ref, frame)
    size = np.linalg.norm(d)
    if not np.isfinite(size) or size < DIST_TOL:
        raise ValueError("The reference direction is undefined.")
    d = d/size
    projection = float(np.dot(n, d))
    if feature["kind"] in LINEAR:
        if abs(projection) <= ANGLE_TOL:
            raise ValueError("The extrusion direction is parallel to the sketch plane.")
        if (projection < 0) != (feature["kind"] == "Pocket"):
            d = -d
        a = origin
    else:
        basis = np.array([frame["u"], frame["v"]])
        start = basis @ (a-origin)
        off_plane = abs(projection) > ANGLE_TOL or abs(np.dot(n, a-origin)) > DIST_TOL
        check_profile_side(entities, start, start + basis @ d, off_plane=off_plane)
    return a, -d if feature["reverse"] else d
