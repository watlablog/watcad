"""Linear sweep limits. Plane identities are the same as sketch supports."""

import math

import numpy as np

from .references import ANGLE_TOL, DIST_TOL, LINEAR, fixed_frame, profile_extents


SIDES = ("first", "second")


def issue_slot(issue):
    """A sweep may lose each limit and its direction independently."""
    return issue["target"], issue["kind"] if issue["kind"] in SIDES else issue["projection"]


def sides(feature):
    yield "first", feature
    if "second_limit" in feature:
        yield "second", feature["second_limit"]


def planes(feature):
    for side, limit in sides(feature):
        if "limit_plane" in limit:
            yield side, limit["limit_plane"]


def set_plane(feature, side, support):
    limit = feature if side == "first" else feature["second_limit"]
    limit["limit_plane"] = support


def validate_limits(feature, seen, ranks, positive_stock):
    """Reject invalid combinations before handing a history step to SMLib."""
    linear = feature["kind"] in LINEAR
    for side, limit in sides(feature):
        label = f"{feature['name']}: {side.title()} Limit"
        if side == "second" and (not linear or not isinstance(limit, dict)
                                 or not {"length", "through_all"} <= limit.keys()
                                 or limit.keys() - {"length", "through_all", "limit_plane"}):
            raise ValueError(f"{label} requires a Pad or Pocket and a complete limit.")
        length = limit["length"]
        if type(length) not in (int, float) or not math.isfinite(length) or length <= DIST_TOL:
            raise ValueError(f"{label}: Length must be a positive finite number.")
        if type(limit["through_all"]) is not bool:
            raise ValueError(f"{label}: Invalid Through All flag.")
        if limit["through_all"] and (feature["kind"] != "Pocket" or not positive_stock):
            raise ValueError(f"{label}: Through All requires a Pocket cutting an existing positive solid.")
        if "limit_plane" not in limit:
            continue
        ref = limit["limit_plane"]
        if not linear or limit["through_all"] or not isinstance(ref, dict):
            raise ValueError(f"{label}: Choose one limit type for a Pad or Pocket.")
        if ref.keys() in ({"plane"}, {"isolated"}):
            fixed_frame(ref)
        elif ref.keys() == {"geometry"}:
            if type(ref["geometry"]) is not int or ranks.get(ref["geometry"], math.inf) >= ranks[feature["id"]]:
                raise ValueError(f"{label}: Choose an earlier ShapeSet plane.")
        elif (ref.keys() != {"feature", "role"} or type(ref["feature"]) is not int
              or ref["feature"] not in seen or type(ref["role"]) is not int or ref["role"] <= 0):
            raise ValueError(f"{label}: Select a unique planar face from an earlier feature.")


def _sweep_plane(snapshot, support, direction):
    from .external import support_frame
    try:
        frame = support_frame(snapshot, support)
    except ValueError:
        raise ValueError("Select a unique, earlier plane or planar face.") from None
    normal = np.cross(frame["u"], frame["v"])
    dot = float(normal @ direction)
    if abs(dot) <= ANGLE_TOL:
        raise ValueError("The direction is parallel to the limit plane.")
    return np.asarray(frame["o"]), normal / dot


def plane_offsets(snapshot, support, direction, points):
    """Signed sweep distances at world points, for guide lines."""
    origin, gradient = _sweep_plane(snapshot, support, direction)
    return (origin - points) @ gradient


def profile_offsets(snapshot, support, direction, sketch_id, entities):
    """Extrema of the sweep distance over the entire profile, including curved edges."""
    frame = snapshot["frames"][sketch_id]
    origin, gradient = _sweep_plane(snapshot, support, direction)
    distance = (origin - frame["o"]) @ gradient
    local = -np.asarray([frame["u"], frame["v"]]) @ gradient
    bounds = profile_extents(entities, (0., 0.), local)
    if not np.isfinite(bounds).all():
        raise ValueError("Choose a closed profile first.")
    return distance + np.asarray(bounds)


def needs_reverse(offsets, *, allow_reverse=False):
    """Only a new, explicitly picked single limit may flip the common direction."""
    if np.min(offsets) > DIST_TOL:
        return False
    if np.max(offsets) < -DIST_TOL:
        if allow_reverse:
            return True
        raise ValueError("The plane is on the opposite side. Reverse Direction or choose another plane.")
    raise ValueError("The plane touches or crosses the profile. Choose a plane beyond the whole profile.")
