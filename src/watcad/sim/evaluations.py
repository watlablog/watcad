"""Study annotations refer to positions in the original, undeformed Part frame."""
from __future__ import annotations

from math import isfinite

import numpy as np

MAX_POINTS = 4097
SHAPES = ("line", "circle", "arc", "points")
_KEYS = {
    "probe": {"point"},
    "line": {"start", "end", "samples"},
    "points": {"points"},
    "circle": {"center", "normal", "radius", "samples", "surface"},
    "arc": {"center", "normal", "radius", "samples", "surface", "start_deg", "end_deg"},
}


def _finite(x):
    return type(x) in (int, float) and abs(x) <= 1.e12 and isfinite(x)


def _xyz(point):
    return isinstance(point, list) and len(point) == 3 and all(map(_finite, point))


def validate(item):
    """Validate data, never evaluate expressions loaded from disk."""
    from .probe import CYLINDRICAL, FIELDS

    kind = item.get("type")
    shape = item.get("shape") if kind == "path" else kind
    if kind not in ("probe", "path") or kind == "path" and shape not in SHAPES:
        raise ValueError("Unknown result evaluation.")
    keys = {"type", "id", "name", "field", "visible", "axes"} | _KEYS[shape]
    if kind == "path":
        keys.add("shape")
    if (set(item) != keys or type(item["visible"]) is not bool or
            not isinstance(item["name"], str) or not item["name"].strip()):
        raise ValueError("Specify a valid result evaluation name and properties.")
    cylindrical = shape in ("circle", "arc")
    if item["field"] not in FIELDS and not (cylindrical and item["field"] in CYLINDRICAL):
        raise ValueError("Select a compatible result field.")
    axes = item["axes"]
    if axes is not None:
        if (not isinstance(axes, list) or len(axes) != 3 or not all(map(_xyz, axes))
                or not np.allclose(np.array(axes) @ np.transpose(axes), np.eye(3), atol=1e-9, rtol=0)
                or np.linalg.det(axes) < 0):
            raise ValueError("Enter right-handed orthonormal local axes.")
    if "samples" in item and (type(item["samples"]) is not int or
                              not (4 if shape == "circle" else 2) <= item["samples"] <= MAX_POINTS):
        raise ValueError("Choose a valid number of sample points.")
    for key in ("point", "start", "end", "center", "normal"):
        if key in item and not _xyz(item[key]):
            raise ValueError("Enter three finite coordinates.")
    if shape == "line" and item["start"] == item["end"]:
        raise ValueError("Choose two different points.")
    if shape == "points":
        points = item["points"]
        if not (isinstance(points, list) and 2 <= len(points) <= MAX_POINTS
                and all(map(_xyz, points)) and all(a != b for a, b in zip(points, points[1:]))):
            raise ValueError(f"Enter 2–{MAX_POINTS} points, one per line. Avoid consecutive duplicates.")
    if cylindrical:
        if (not _finite(item["radius"]) or item["radius"] <= 0 or
                np.linalg.norm(item["normal"]) < 1.e-12 or type(item["surface"]) is not bool):
            raise ValueError("Specify a positive radius and a nonzero normal.")
        if shape == "arc" and (not _finite(item["start_deg"]) or not _finite(item["end_deg"])
                               or not 0 < abs(item["end_deg"]-item["start_deg"]) <= 360):
            raise ValueError("An arc must span more than 0° and at most 360°.")


def evaluate(result, item, *, element=None):
    """Return the same table as the Python API, also for a single probe."""
    validate(item)
    shape = item.get("shape", "probe")
    if shape == "probe":
        path = result.path.points([item["point"]])
    else:
        path = getattr(result.path, shape)(**{k: item[k] for k in _KEYS[shape]})
    return path.evaluate(item["field"], axes=item["axes"], element=element)


def unit(field):
    return "mm" if field.startswith("displacement") else "mm/mm" if field.startswith("strain") else "MPa"
