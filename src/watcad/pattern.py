"""Associative circular repetitions of a Pad or Pocket."""

from copy import deepcopy
import math

import numpy as np

from .references import DIST_TOL, LINEAR, _line, _local_points, prepare_reference


def spacing(feature):
    """Signed angle in degrees between adjacent instances, including the seed."""
    count, mode, angle = feature["instances"], feature["mode"], feature["angle"]
    if type(count) is not int or not 2 <= count <= 360:
        raise ValueError("Choose 2 to 360 instances, including the original.")
    if type(angle) not in (int, float) or not math.isfinite(angle) or type(feature["reverse"]) is not bool:
        raise ValueError("Invalid pattern parameters.")
    if mode == "complete":
        step = 360. / count
    elif mode == "spacing":
        step = angle
    elif mode == "total":
        step = angle / (count - 1)
    else:
        raise ValueError("Choose a circular pattern mode.")
    if (mode == "total" and angle >= 360) or not 0 < step * (count - 1) < 360:
        raise ValueError("Use a positive span below 360° or choose a complete crown.")
    return -step if feature["reverse"] else step


def _sketch_center(sketch, eid):
    e = next((e for e in sketch["entities"] if e["id"] == eid), None)
    if not e or e["kind"] not in ("circle", "arc"):
        raise ValueError("Choose a sketch circle or arc.")
    if sketch.get("version") == 2:
        from .sketch import curve
        e = curve(sketch, ("e", eid))
    return e["center"]


def prepare_pattern(document, feature, seen, ranks):
    seed = next((f for f in document.features if f["id"] == feature["seed_id"]), None)
    if (not seed or seed["id"] not in seen or seed["kind"] not in LINEAR
            or seed.get("body_id", 0) != feature["body_id"]):
        raise ValueError("Choose an earlier Pad or Pocket from this body.")
    ref = deepcopy(feature["axis_ref"])
    if not isinstance(ref, dict) or ref.get("kind") not in (
            "global", "line", "geometry", "edge", "isolated", "sketch_circle", "center_axis"):
        raise ValueError("Select an axis, straight line, circular edge or cylindrical face.")
    if ref["kind"] == "geometry":
        # Part decoding validates links before the ShapeSet replay resolves
        # this reference to the local axis of the current construction.
        item = next((g for g in document.geometry_features if g["id"] == ref["geometry"]), None)
        if (not item or item["kind"] not in ("Line", "Circle", "Arc")
                or ranks[item["id"]] >= ranks[feature["id"]]):
            raise ValueError("Select an earlier line, circle or arc.")
    elif ref["kind"] == "center_axis":
        target = ref["target"]
        shape, roles = target.get("key", ("", []))
        expected = {"face": ("face", 1), "arc": ("edge", 2), "circle": ("edge", 2)}
        owners = {f["id"]: f.get("body_id", 0) for f in document.features}
        if (expected.get(shape) != (target["kind"], len(roles))
                or any(fid not in seen or owners[fid] != target["body"] or role <= 0 for fid, role in roles)):
            raise ValueError("Select an earlier circular edge or cylindrical face with a unique reference.")
    elif ref["kind"] == "sketch_circle":
        sid = ref["sketch_id"]
        if ranks.get(sid, math.inf) >= ranks[feature["id"]]:
            raise ValueError("Select a circle or arc from an earlier sketch.")
        ref["center"] = _sketch_center(document.sketch(sid), ref["entity_id"])
    else:
        ref = prepare_reference(document, feature, seen, ranks=ranks)
    return dict(feature, spacing=spacing(feature), axis_ref=ref)


def axis_geometry(document, snapshot, axis_ref):
    """Return world origin and direction for a candidate axis in the input snapshot."""
    if not axis_ref:
        raise ValueError("Select a rotation axis.")
    ref = deepcopy(axis_ref)
    if ref["kind"] == "center_axis":
        from .measurement import geometry
        g = geometry(document, snapshot, ref["target"])
        if g["kind"] not in ("circle", "arc", "cylinder"):
            raise ValueError("Select a circular edge or cylindrical face.")
        origin = np.asarray(g["center"], float)
        direction = np.asarray(g["axis" if g["kind"] == "cylinder" else "normal"], float)
        if direction[np.argmax(np.abs(direction))] < 0:
            direction = -direction
    elif ref["kind"] == "sketch_circle":
        sid = ref["sketch_id"]
        sketch = snapshot.get("resolved_sketches", {}).get(sid, document.sketch(sid))
        frame = snapshot["frames"][sid]
        x, y = _sketch_center(sketch, ref["entity_id"])
        u, v = np.asarray(frame["u"]), np.asarray(frame["v"])
        origin, direction = np.asarray(frame["o"]) + x*u + y*v, np.cross(u, v)
    else:
        if ref["kind"] == "geometry":
            from .geohistory import axis
            ref = axis(snapshot["geometries"], ref, False, pattern=True)
        elif ref["kind"] == "line":
            sid = ref["sketch_id"]
            sketch = snapshot.get("resolved_sketches", {}).get(sid, document.sketch(sid))
            ref["points"] = _local_points(sketch, ref)
        origin, direction = _line(snapshot, ref, None)
    size = np.linalg.norm(direction)
    if not np.isfinite(size) or size < DIST_TOL:
        raise ValueError("Select a valid rotation axis.")
    return origin, direction / size
