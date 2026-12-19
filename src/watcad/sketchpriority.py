"""Initial placement for an explicit, ordered selection in Sketcher."""

from copy import deepcopy
import math

import numpy as np

from . import sketch as sk
from .sketchdrag import connected


def _normal(u):
    return np.array([-u[1], u[0]])


def _orient_line(sketch, a, b, moving, kinds, angle):
    """Rotate about the midpoint, including zero-gradient quarter turns."""
    u, v = sk._unit(a), sk._unit(b)
    if angle is not None:
        v = math.cos(angle) * u + math.sin(angle) * _normal(u)
    elif kinds & {"parallel", "perpendicular", "coincident", "distance"}:
        direction = _normal(u) if "perpendicular" in kinds else u
        v = direction if direction @ v >= 0 else -direction
    middle = sk.midpoint(b)
    length = math.dist(*(a if "equal" in kinds else b)["points"])
    half = v * (length / 2)
    for (_, key), p in zip(sk.endpoints(sketch, moving), (middle-half, middle+half)):
        sketch["points"][key] = p.tolist()


def _mirror(sketch, relation, base, moving):
    axis = relation["refs"][2]
    # Use the same endpoint pairing as the persistent symmetry equation.
    delta = np.asarray(sk.constraint_residual(sketch, {**relation, "refs": [base, moving, axis]}))
    if sk.is_point(sketch, moving):
        _translate(sketch, moving, delta)
        return
    target = sk.entity(sketch, moving)
    if target["kind"] == "line":
        ends = sk.endpoints(sketch, moving)
        if relation.get("flip"):
            ends.reverse()
        for ref, offset in zip(ends, delta.reshape(2, 2)):
            _translate(sketch, ref, offset)
        return
    _translate(sketch, moving, delta[:2])
    source = sk.curve(sketch, base)
    target["radius"] = source["radius"]
    if target["kind"] == "arc":
        # Reflection reverses winding. Keep the positive sweep, even across 0°.
        u = sk._unit(sk.curve(sketch, axis))
        start = 2 * math.atan2(u[1], u[0]) - source["end"]
        target["start"] = start + sk.TAU * round((target["start"] - start) / sk.TAU)
        target["end"] = target["start"] + (source["end"] - source["start"])


def _seed(sketch, relations, base, moving):
    """Provide a shape-preserving start. All previous equations still apply."""
    kinds = {c["kind"] for c in relations}
    if "symmetry" in kinds:
        return _mirror(sketch, relations[0], base, moving)
    a, b = (None if sk.is_point(sketch, r) else sk.curve(sketch, r) for r in (base, moving))
    if a and b:
        if a["kind"] == b["kind"] == "line":
            angle = next((math.radians(c["value"]) for c in relations if c["kind"] == "angle"), None)
            if angle is not None and base != relations[0]["refs"][0]:
                angle = -angle
            _orient_line(sketch, a, b, moving, kinds, angle)
        elif kinds & {"equal", "coincident"}:
            sk.entity(sketch, moving)["radius"] = a["radius"]
    for c in relations:
        kind = c["kind"]
        if kind not in ("coincident", "concentric", "distance", "tangent", "dx", "dy"):
            continue
        residual = np.asarray(sk.constraint_residual(sketch, c))
        if a is None and b is None:
            delta = sk.position(sketch, moving) - sk.position(sketch, base)
            if kind == "coincident":
                offset = -delta
            elif kind == "distance":
                offset = -residual[0] * _radial(delta)
            else:
                offset = np.zeros(2)
                offset[int(kind == "dy")] = -residual[0] if moving == c["refs"][1] else residual[0]
        elif a is None or b is None:
            point = sk.position(sketch, base if a is None else moving)
            curve = a or b
            offset = _project(point, curve, residual[0]) * (1 if a is None else -1)
        elif a["kind"] == b["kind"] == "line":
            # Signed distance is measured from the first pick to the second.
            normal = _normal(sk._unit(sk.curve(sketch, c["refs"][1])))
            offset = residual[-1] * normal * (1 if moving == c["refs"][1] else -1)
        elif kind != "tangent":
            offset = np.subtract(a["center"], b["center"])
        elif "line" in (a["kind"], b["kind"]):
            line = a if a["kind"] == "line" else b
            offset = residual[0] * _normal(sk._unit(line)) * (1 if b["kind"] == "line" else -1)
        else:
            offset = -residual[0] * _radial(np.subtract(b["center"], a["center"]))
        _translate(sketch, moving, offset)


def _radial(delta):
    length = np.linalg.norm(delta)
    return delta / length if length > sk.EPS else np.array([1., 0.])


def _project(point, curve, residual):
    if curve["kind"] == "line":
        return residual * _normal(sk._unit(curve))
    delta = point - curve["center"]
    unit = _radial(delta)
    if curve["kind"] == "arc" and not sk._on(curve, curve["center"] + unit * curve["radius"]):
        # A coincident point must land on the finite sweep.
        ends = [curve["center"] + curve["radius"] * np.array([math.cos(t), math.sin(t)])
                for t in (curve["start"], curve["end"])]
        return point - min(ends, key=lambda p: np.linalg.norm(point-p))
    return residual * unit


def _point_keys(sketch, ref):
    if ref[0] == "p":
        return [ref[1]]
    entity = sk.entity(sketch, ref)
    return [entity[k] for k in ("p1", "p2", "center", "point") if k in entity]


def _translate(sketch, ref, offset):
    for key in _point_keys(sketch, ref):
        sketch["points"][key] = (sketch["points"][key] + offset).tolist()


def _sizes(part):
    """Original sizes are placement preferences, never new driving dimensions."""
    for entity in part["entities"]:
        ref = ("e", entity["id"])
        if entity["kind"] == "line":
            yield {"kind": "length", "refs": [ref], "value": sk.measure(part, "length", [ref])}
        elif entity["kind"] in ("circle", "arc"):
            yield {"kind": "radius", "refs": [ref], "value": entity["radius"]}


def _center(sketch, ref):
    if sk.is_point(sketch, ref):
        return sk.position(sketch, ref)
    curve = sk.curve(sketch, ref)
    return sk.midpoint(curve) if curve["kind"] == "line" else np.array(curve["center"])


def _shift(part, trial, offset, placed=()):
    for key, point in part["points"].items():
        if key not in placed:
            trial["points"][key] = (point + offset).tolist()


def _center_pair(part, trial, refs, same_line):
    """Center a connected profile without stretching or reversing its edges."""
    first, second, axis = refs
    line = sk.curve(trial, axis)
    normal = _normal(sk._unit(line))
    a, b = _center(trial, first), _center(trial, second)
    midpoint = (a + b) / 2
    offset = -sk._signed_distance(midpoint, line) * normal
    _shift(part, trial, offset)
    # For the two endpoints of one line, symmetry also specifies its
    # orientation. Seed even a 90° turn, where the length gradient vanishes.
    if same_line:
        if (b-a) @ normal < 0:
            normal = -normal
        half = normal * np.linalg.norm(b-a) / 2
        trial["points"][first[1]] = (midpoint + offset - half).tolist()
        trial["points"][second[1]] = (midpoint + offset + half).tolist()


def _placement_sizes(sizes, kinds, sketch, base, moving):
    # Symmetry and equality match the entire curve to the reference.
    # Coincidence does this for two circles, but not for two straight lines.
    if kinds & {"equal", "symmetry"}:
        return [c for c in sizes if c["refs"] != [moving]]
    if "coincident" in kinds and not sk.is_point(sketch, base):
        return [c for c in sizes if c["refs"] != [moving] or c["kind"] != "radius"]
    return sizes


def solve_selected(sketch, relations, timeout=2.):
    """Keep sizes when possible, then prefer the first pick and the chosen axis.

    Only newly requested relations influence placement. Neither temporary
    sizes nor pose preferences are part of the sketch after this operation.
    """
    if not relations or relations[0]["kind"] == "fix":
        return sk.solve(sketch, timeout=timeout)
    refs = relations[0]["refs"]
    kinds = {c["kind"] for c in relations}
    sizes = list(_sizes(connected(sketch, refs)))
    if len(refs) == 1:
        if kinds & {"horizontal", "vertical"}:
            trial = deepcopy(sketch)
            direction = sk.H_AXIS if "horizontal" in kinds else sk.V_AXIS
            _orient_line(trial, sk.curve(sketch, direction), sk.curve(sketch, refs[0]),
                         refs[0], {"parallel"}, None)
            result = sk.solve(trial, timeout=timeout, placement=sizes)
            if result.success:
                return result
        return sk.solve(sketch, timeout=timeout)

    first, second, *axis = refs
    fixed = {c["refs"][0] for c in sketch["constraints"] if c["kind"] == "fix"}

    def movable(ref):
        return ref[0] in ("p", "e", "start", "end") and ref not in fixed

    def hold(picks):
        return [{"kind": "fix", "refs": [r], "fixed": sk._geometry_values(sketch, r)}
                for r in picks if movable(r)]

    # Find independently movable geometry before the new relation joins it.
    ids = {c["id"] for c in relations}
    before = dict(sketch, constraints=[c for c in sketch["constraints"] if c["id"] not in ids])
    same_line = (axis and first[0] == second[0] == "p" and any(
        {e["p1"], e["p2"]} == {first[1], second[1]}
        for e in sketch["entities"] if e["kind"] == "line"))
    relaxed = []
    centered = None
    for base, moving in ((first, second), (second, first)):
        if not movable(moving):
            continue
        part = connected(before, [moving])
        keys = set(part["points"]) | {e["id"] for e in part["entities"]}
        trial = deepcopy(sketch)
        _seed(trial, relations, base, moving)
        if base[1] not in keys and all(r[1] not in keys for r in axis):
            # Moving a handle should carry the rest of its profile with it.
            offset = _center(trial, moving) - _center(sketch, moving)
            _shift(part, trial, offset, _point_keys(trial, moving))
        elif axis and base[1] in keys and centered is None:
            centered = deepcopy(sketch)
            _center_pair(part, centered, refs, same_line)
        locks = hold([base, *axis])
        preserve = _placement_sizes(sizes, kinds, sketch, base, moving)
        if preserve:
            relaxed.append((trial, locks))
        # Both ends of a single line form one object. Anchoring either end
        # can reverse the line even when a simple translation would suffice.
        if same_line:
            break
        result = sk.solve(trial, timeout=timeout, placement=locks + preserve)
        if result.success:
            return result

    # Allow both picks to move before giving up any size. If a fixed endpoint
    # or another dimension requires resizing, retry without the size requests.
    if sizes:
        result = sk.solve(centered or sketch, timeout=timeout, placement=hold(axis) + sizes)
        if result.success:
            return result
        for trial, locks in relaxed:
            result = sk.solve(trial, timeout=timeout, placement=locks)
            if result.success:
                return result
    if axis and movable(axis[0]):
        # A free construction axis may itself be the only movable element.
        result = sk.solve(sketch, timeout=timeout, placement=sizes)
        if result.success:
            return result
    return sk.solve(sketch, timeout=timeout, placement=[])
