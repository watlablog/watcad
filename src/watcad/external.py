"""Stable BRep selections and their read-only projections in a sketch."""

from collections import Counter
from copy import deepcopy
import math

import numpy as np

from .references import ANGLE_TOL, DIST_TOL, fixed_frame


CIRCLE_POINTS = ("circle-center", "circle-u", "circle-v", "circle-minus-u", "circle-minus-v", "circle-seam")


def topology_keys(snapshot):
    """Index a display generation once. Ambiguous identities stay unavailable."""
    def key(kind, owner, shape, roles):
        faces = tuple(sorted(map(tuple, roles)))
        minimum = 2 if shape in CIRCLE_POINTS else {"face": 1, "edge": 2, "point": 3}[kind]
        if (len(faces) < minimum
                or len(set(faces)) != len(faces)
                or any(fid <= 0 or role <= 0 for fid, role in faces)):
            return None
        return kind, owner, shape, faces

    keys = {
        "face": [key("face", f["body_id"], "face", [(f["feature"], f["role"])])
                 for f in snapshot["faces"]],
        "edge": [key("edge", owner, e["kind"], e["faces"]) if e else None
                 for e, owner in zip(snapshot["boundary_refs"], snapshot["edge_body_ids"])],
        "point": [key("point", owner, shape, faces) if faces else None
                  for faces, owner, (shape, _) in zip(snapshot["corner_refs"], snapshot["point_body_ids"],
                                                      snapshot["point_sources"], strict=True)],
    }
    for kind, entries in keys.items():
        counts = Counter(entries)
        keys[kind] = tuple(k if counts[k] == 1 else None for k in entries)
    return keys


def topology_key(snapshot, kind, index):
    keys = snapshot.get("topology_keys", {}).get(kind, ())
    return keys[index] if 0 <= index < len(keys) else None


def source_geometry(snapshot, kind, index):
    """World geometry of one real 3D boundary or corner, never mesh samples."""
    if kind == "geometry":
        from .geohistory import projection
        return projection(snapshot["geometries"][index])
    if kind not in ("edge", "point") or topology_key(snapshot, kind, index) is None:
        raise ValueError("This element has no unique 3D reference.")
    if kind == "point":
        return {"kind": "point", "points": [list(snapshot["mesh"]["corner_points"][index])]}
    boundary = snapshot["boundary_refs"][index]
    if boundary["kind"] == "line" and snapshot["edge_refs"][index]:
        # Keep angular dimensions and signed offsets independent of BRep
        # edge orientation, using the existing oriented planar intersection.
        return {"kind": "line", "points": snapshot["edge_refs"][index]["points"]}
    if boundary["kind"] == "curve":
        raise ValueError("Select a straight or circular edge.")
    return {k: value for k, value in boundary.items() if k != "faces"}


def _project(frame, source, center):
    origin = np.asarray(frame["o"])
    basis = np.array([frame["u"], frame["v"]])

    def uv(p):
        return (np.asarray(p) - origin) @ basis.T

    kind = source["kind"]
    if kind in ("line", "point"):
        if center:
            raise ValueError("Select a circular edge for its center.")
        points = uv(source["points"]).tolist()
        if kind == "line" and math.dist(*points) < DIST_TOL:
            raise ValueError("This edge projects to a point. Select a vertex.")
        return {"kind": kind, "points": points}

    c = uv(source["center"])
    if center:
        return {"kind": "point", "points": [c.tolist()]}
    if np.linalg.norm(basis @ source["normal"]) > ANGLE_TOL:
        raise ValueError("This circular edge is tilted. Select its center or a parallel plane.")
    result = {"kind": kind, "center": c.tolist(), "radius": source["radius"]}
    if kind == "arc":
        # Decide which of the two arcs the trimmed BRep edge occupies even
        # when the sketch plane has the opposite normal to the circle.
        first, mid, last = (math.atan2(y, x) for x, y in uv(source["points"]) - c)
        if (mid-first) % math.tau > (last-first) % math.tau:
            first, last = last, first
        result.update(start=first, end=first + (last-first) % math.tau)
    return result


def external_candidate(snapshot, frame, kind, index, *, center=False):
    source = source_geometry(snapshot, kind, index)
    if kind == "geometry":
        return {"key": ("geometry", index), "center": center, "geometry": _project(frame, source, center)}
    return {"key": topology_key(snapshot, kind, index), "center": center,
            "geometry": _project(frame, source, center)}


def attach(sketch, candidate):
    """Return the same local reference on repeated picks of the same source."""
    from .sketch import allocate
    table = sketch.setdefault("external_refs", {})
    for identifier, record in table.items():
        if (record.get("key") == candidate["key"] and record["center"] == candidate["center"]
                and (candidate["key"] or record["geometry"] == candidate["geometry"])):
            return ("external", identifier)
    record = deepcopy(candidate)
    if record["center"] and "center" in record["geometry"]:
        record["geometry"] = {"kind": "point", "points": [record["geometry"]["center"]]}
    identifier = allocate(sketch)
    table[identifier] = record
    return ("external", identifier)


def prune(sketch):
    """Keep linked and isolated projections only while constraints use them."""
    if not sketch.get("external_refs"):
        return
    used = {i for c in sketch["constraints"] for kind, i in c["refs"] if kind == "external"}
    table = {i: ref for i, ref in sketch["external_refs"].items() if i in used}
    if table:
        sketch["external_refs"] = table
    else:
        sketch.pop("external_refs")


def feature_ids(record):
    """A single edge or vertex may have parents in several operations."""
    if record.get("key") and record["key"][0] == "geometry":
        return set()
    return {fid for fid, role in record["key"][3]} if record.get("key") else set()


def validate_sources(sketch, owners, ranks):
    for identifier, record in sketch.get("external_refs", {}).items():
        if record.get("isolated"):
            continue
        if record.get("key") and record["key"][0] == "geometry":
            if ranks.get(record["key"][1], len(ranks)) >= ranks[sketch["id"]]:
                raise ValueError("Choose an earlier construction element for projection.")
            continue
        ids = feature_ids(record)
        if (not ids or any(fid not in owners or ranks[fid] >= ranks[sketch["id"]]
                           or owners[fid] != record["key"][1] for fid in ids)):
            raise ValueError(f'{sketch["name"]}: External {identifier} needs an earlier feature '
                             'in the source body. Check for missing or circular references.')


def support_frame(snapshot, support):
    if "geometry" in support:
        from .geohistory import plane_frame
        return plane_frame(snapshot.get("geometries", {}), support)
    fixed = fixed_frame(support)
    if fixed is not None:
        return fixed
    matches = [f for f in snapshot["faces"] if f["feature"] == support["feature"]
               and f["role"] == support["role"]]
    if len(matches) != 1 or not matches[0]["planar"]:
        raise ValueError("Sketch support is missing or ambiguous. Select its face again.")
    return matches[0]["frame"]


def resolve(sketch, snapshot):
    """Reproject and solve against the BRep immediately before this sketch."""
    from .sketch import solve
    try:
        frame = support_frame(snapshot, sketch["support"])
        for identifier, record in sketch["external_refs"].items():
            if record.get("isolated"):
                continue
            key = record["key"]
            kind = key[0]
            if kind == "geometry":
                source = source_geometry(snapshot, kind, key[1])
                record["geometry"] = _project(frame, source, record["center"])
                continue
            keys = snapshot["topology_keys"][kind]
            if key not in keys:
                raise ValueError(f"External {identifier} is missing or ambiguous. Select it again.")
            try:
                source = source_geometry(snapshot, kind, keys.index(key))
                record["geometry"] = _project(frame, source, record["center"])
            except ValueError as error:
                raise ValueError(f"External {identifier} cannot be projected. {error}") from error
        solved = solve(sketch)
        if not solved.success:
            raise ValueError(solved.message)
        return solved.sketch
    except ValueError as error:
        raise ValueError(f'{sketch["name"]}: {error}') from error
