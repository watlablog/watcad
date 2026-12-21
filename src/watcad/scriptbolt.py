"""Simple, editable two-Pad fasteners linked to a real cylindrical bore."""

import math

import numpy as np

from . import external, sketch as sk


def _seat(snapshot, key, reverse=False):
    """Resolve a wall or rim to an opening, keeping the original BRep references."""
    if not key or len(key) != 4 or key[0] not in ("edge", "face", "point"):
        raise ValueError("Select a cylindrical hole or its circular rim.")
    kind, owner, shape, roles = key
    if kind == "point" and shape == "circle-center":
        key = ("edge", owner, "circle", roles)
        kind = "edge"
    if (key not in snapshot["topology_keys"][kind] or kind == "point"
            or (kind == "edge" and key[2] != "circle")):
        raise ValueError("Select a unique hole wall or circular rim.")
    body = snapshot["bodies"][owner]
    cylinders = [(f["feature"], f["role"]) for f, g in
                 zip(body["faces"], body["measure_items"]["face"], strict=True)
                 if (f["feature"], f["role"]) in roles and g and g["kind"] == "cylinder"]
    if len(cylinders) != 1 or ("face", owner, "face", tuple(cylinders)) not in snapshot["topology_keys"]["face"]:
        raise ValueError("The selected element needs a unique cylindrical hole wall.")
    wall, = cylinders
    rims = []
    for i, edge in enumerate(snapshot["topology_keys"]["edge"]):
        if not edge or edge[1] != owner or edge[2] != "circle" or wall not in edge[3]:
            continue
        sides = [pair for pair in edge[3] if pair != wall]
        if len(sides) != 1:
            raise ValueError("The seat cannot be identified at this rim.")
        fid, role = sides[0]
        support = dict(feature=fid, role=role)
        frame = external.support_frame(snapshot, support)
        boundary = snapshot["boundary_refs"][i]
        center = np.asarray(boundary["center"])
        # At an opening, the ray on the seating face runs away from the
        # axis. A boss cap and the floor of a blind hole run towards it.
        side = snapshot["dressup_refs"][i]
        if not side or [fid, role] not in side["faces"]:
            raise ValueError("Cannot verify the material side at this rim.")
        radial = np.asarray(side["origin"]) - center
        ray = side["rays"][side["faces"].index([fid, role])]
        opening = radial @ ray > sk.DIST_TOL
        normal = np.cross(frame["u"], frame["v"])
        rims.append((edge, support, center, normal, boundary["radius"], opening))
    if len(rims) != 2 or not any(r[-1] for r in rims):
        raise ValueError("Choose an internal cylindrical hole with two complete circular boundaries.")

    # A selected rim takes precedence. For a wall use the positive end of
    # the dominant axis, independent of the kernel's cylinder orientation.
    dominant = abs(rims[0][3]).argmax()
    rims.sort(key=lambda r: (r[-1], r[0] == key, r[2][dominant]), reverse=True)
    if reverse:
        rims.reverse()
    edge, support, center, normal, radius, opening = rims[0]
    _, _, opposite, _, other_radius, through = rims[1]
    depth = math.dist(center, opposite)
    if not opening:
        raise ValueError("A blind hole only has one entry side.")
    if (depth < sk.EPS or abs(radius - other_radius) > sk.EPS
            or np.linalg.norm(center - opposite - depth * normal) > sk.EPS):
        raise ValueError("The hole must be straight and perpendicular to its seat.")
    return edge, support, dict(diameter=2 * radius, depth=depth, center=center.tolist(),
                               axis=(-normal).tolist(), through=bool(through))


def hole_info(snapshot, key, reverse=False):
    """JSON-safe exact dimensions, entry center and inward axis in world coordinates."""
    return _seat(snapshot, key, reverse)[2]


def _fit(hole, diameter, length, head_diameter):
    if diameter >= hole["diameter"] - sk.EPS:
        raise ValueError("The shank needs positive clearance inside the hole.")
    if head_diameter <= hole["diameter"] + sk.EPS:
        raise ValueError("The head diameter must exceed the hole diameter.")
    if not hole["through"] and length > hole["depth"] + sk.EPS:
        raise ValueError("The shank cannot extend beyond the bottom of a blind hole.")


def validate_bolt(snapshot, sketch, diameter, length, head_diameter, head_height, body_id):
    """Check the actual solid at the head Pad, including after a parameter rebuild."""
    refs = list(sketch.get("external_refs", {}).values())
    if len(refs) != 1 or not refs[0].get("key"):
        raise ValueError("The bolt sketch no longer has a unique link to its hole.")
    ref = refs[0]
    hole = hole_info(snapshot, ref["key"])
    _fit(hole, diameter, length, head_diameter)
    body = snapshot["bodies"][body_id]
    metrics = body["metrics"]
    expected = math.pi / 4 * (diameter**2 * length + head_diameter**2 * head_height)
    if (not metrics or metrics["solid_count"] != 1 or not metrics["valid"] or not metrics["manifold"]
            or not math.isclose(metrics["volume"], expected, rel_tol=1e-6, abs_tol=sk.EPS)):
        raise ValueError("The bolt does not form a valid solid with the specified dimensions.")
    rims = [r for r in body["boundary_refs"] if r and r["kind"] == "circle"]
    axis = np.asarray(hole["axis"])
    for size, offset in ((diameter, 0), (diameter, length), (head_diameter, 0), (head_diameter, -head_height)):
        expected_center = hole["center"] + offset * axis
        if not any(abs(r["radius"] * 2 - size) < sk.EPS
                   and math.dist(r["center"], expected_center) < sk.EPS
                   and abs(axis @ r["normal"]) > 1 - sk.ANGLE_TOL for r in rims):
            raise ValueError("Could not verify the bolt alignment, seat and insertion depth.")
    return [f"Concentric with Ø{hole['diameter']:g} mm hole · depth {hole['depth']:g} mm · seat aligned",
            f"Diametral clearance {hole['diameter'] - diameter:g} mm",
            f"Shank Ø{diameter:g} × {length:g} mm · head Ø{head_diameter:g} × {head_height:g} mm"]


def simple_bolt(engine, args):
    if engine.current or any(f["body_id"] == engine.body for f in engine.doc.features):
        raise ValueError("Start the bolt in a separate empty body.")
    key, _ = engine.pick(args["hole"], "face", "edge", "point")
    before = engine.geometry()
    rim, support, hole = _seat(before, key, args.get("reverse", False))
    size, depth = hole["diameter"], hole["depth"]
    suggested = dict(diameter=.95 * size, length=depth + size / 2 if hole["through"] else .9 * depth,
                     head_diameter=1.5 * size, head_height=.5 * size)
    dimensions = {}
    for name, value in suggested.items():
        dimensions[name] = args.get(name)
        if dimensions[name] is None:
            dimensions[name] = round(value, 6)
            engine.defaults.append(f"Suggested {name.replace('_', ' ')} {value:g} mm")
    engine.defaults.append("Simple unthreaded bolt with a cylindrical head.")
    if key[0] == "face" and hole["through"]:
        engine.defaults.append("Entry center (mm) " + ", ".join(f"{round(v, 6):g}" for v in hole["center"]))
    _fit(hole, dimensions["diameter"], dimensions["length"], dimensions["head_diameter"])
    owner = engine.body
    projected = external.external_candidate(before, external.support_frame(before, support),
                                            "edge", before["topology_keys"]["edge"].index(rim))
    # Both profiles use the same seat and projected rim, so moving the bore
    # updates both centers while their individual diameters stay editable.
    def pad(diam, distance, reverse):
        sketch = engine.doc.add_sketch(support, [], body_id=owner)
        sketch.update(sk.normalize(sketch))
        engine.current = sketch
        circle = sk.add_circle(sketch, projected["geometry"]["center"], dimensions[diam] / 2)
        sk.add_constraint(sketch, "concentric", [circle, external.attach(sketch, projected)])
        engine.dimension(diam, "diameter", [circle], dimensions[diam])
        engine.solve(sketch)
        feature = engine.doc.add_feature("Pad", sketch["id"], length=dimensions[distance], reverse=reverse)
        engine.bind("feature", feature, distance)
        engine.prefix = engine.current = None
        return sketch, feature

    stem, _ = pad("diameter", "length", True)
    _, head = pad("head_diameter", "head_height", False)
    source = before["bodies"][rim[1]]["metrics"]

    def check(snapshot):
        if engine.doc.step_ids()[-1] != head["id"]:
            snapshot = engine.evaluator(engine.doc.through_feature(head["id"]))
        current = snapshot["bodies"][rim[1]]["metrics"]
        if not current or any(not np.allclose(current[k], source[k], atol=sk.EPS, rtol=1e-7)
                              for k in ("volume", "area", "bounds", "centroid", "face_count")):
            raise ValueError("Creating the bolt changed the source solid.")
        engine.checks.extend(validate_bolt(snapshot, stem, **dimensions, body_id=owner))
        engine.bolts.append(dimensions)
        engine.checks.append(f"Bolt created in b{owner} · original body unchanged")

    engine.post_checks.append(check)
