"""Measure the produced BRep, independently of sketch solver success."""

import math

import numpy as np

from . import sketch as sk


def _check(actual, expected, what, *, relative=0.):
    if not np.allclose(actual, expected, rtol=relative, atol=sk.EPS):
        raise ValueError(f"Geometry check failed: {what}.")


def _holes(feature, item, snapshot, count):
    """Each center must have its own complete cylindrical wall and two real circular rims."""
    fid = feature["id"]
    body = snapshot["bodies"][feature["body_id"]]
    circles = [e for e in sk.materialize(item) if e["kind"] == "circle" and not e.get("construction")]
    if len(circles) != count or not circles:
        raise ValueError("The number of hole circles has changed.")
    walls = {}
    for face, props in zip(body["faces"], body["measure_items"]["face"], strict=True):
        if face["feature"] == fid and props["kind"] == "cylinder":
            walls[face["role"]] = props
    if len(walls) != count:
        raise ValueError("Some holes miss the solid, overlap, or do not form separate cylindrical walls.")
    frame = snapshot["frames"][item["id"]]
    uv = np.array([frame["u"], frame["v"]])
    normal = np.cross(*uv)
    for circle in circles:
        center = frame["o"] + np.asarray(circle["center"]) @ uv
        radius = circle["radius"]
        if abs(radius - circles[0]["radius"]) > sk.EPS:
            raise ValueError("The hole diameters are no longer equal.")
        hits = [role for role, props in walls.items()
                if abs(radius - props["radius"]) < sk.EPS
                and abs(abs(normal @ props["axis"]) - 1) < sk.EPS
                and np.linalg.norm(uv @ (props["center"] - center)) < sk.EPS]
        if len(hits) != 1:
            raise ValueError("A hole location, direction or radius could not be confirmed.")
        role, = hits
        del walls[role]
        rims = [r for r in body["boundary_refs"] if r and r["kind"] == "circle"
                and [fid, role] in r["faces"] and abs(r["radius"] - radius) < sk.EPS]
        if len(rims) != 2:
            raise ValueError("Each hole must have two complete circular boundaries inside the material.")
        entry, exit_ = sorted(rims, key=lambda rim: math.dist(rim["center"], center))
        _check(entry["center"], center, "hole entrance")
        depth = (center - exit_["center"]) @ normal
        if depth <= sk.EPS:
            raise ValueError("Hole must extend into the solid.")
        _check(exit_["center"], center - normal * depth, "hole axis")
        bottom = [fid, 2] in exit_["faces"]
        if feature["through_all"]:
            if bottom:
                raise ValueError("A through hole has a closed bottom.")
        else:
            if not bottom:
                raise ValueError("The blind hole breaks through the opposite face.")
            _check(depth, feature["length"], "blind depth")
    style = "through" if feature["through_all"] else f"blind, {feature['length']:g} mm deep"
    locations = ", ".join(f"({x:g}, {y:g})" for x, y in (c["center"] for c in circles))
    return f"{count} × Ø{2*circles[0]['radius']:g} mm {style} · UV {locations}"


def _primitive(kind, item, feature, metrics, check_volume):
    edges = sk.materialize(item)
    if kind == "stepped_shaft":
        sections = [(float(np.linalg.norm(np.subtract(*e["points"]))), e["points"][0][1])
                    for e in edges[1:-1:2]]
        length = sum(x for x, r in sections)
        radius = max(r for x, r in sections)
        volume = sum(math.pi * r**2 * x for x, r in sections)
        lo, hi = [0, -radius, -radius], [length, radius, radius]
        summary = f"{len(sections)} shaft sections · length {length:g} mm · max Ø{2*radius:g} mm"
    else:
        w, h, depth = edges[0]["points"][1][0], edges[-1]["points"][0][1], feature["length"]
        if kind == "bracket":
            thickness = edges[1]["points"][1][1]
            if not 0 < thickness < min(w, h):
                raise ValueError("Invalid bracket thickness.")
            volume = (w + h - thickness) * thickness * depth
        else:
            volume = w * h * depth
        lo, hi = [0, 0, 0], [w, h, depth]
        summary = f"{kind.title()} · {w:g} × {h:g} × {depth:g} mm"
    _check(metrics["bounds"], [lo, hi], "overall dimensions")
    if check_volume:
        _check(metrics["volume"], volume, "volume", relative=1e-6)
    return summary


def verify(engine, calls, snapshot):
    doc = engine.doc
    checks, unverified = [], []
    for owner in sorted(engine.owners | {engine.body}):
        metrics = snapshot["bodies"][owner].get("metrics")
        if not metrics:
            continue
        if (not metrics["valid"] or not metrics["manifold"] or not math.isfinite(metrics["volume"])
                or metrics["volume"] <= 0 or metrics["solid_count"] < 1):
            raise ValueError("Expected a valid, closed solid of positive volume.")
        count = metrics["solid_count"]
        checks.append(f"{doc.body(owner)['name']} · {count} valid solid{'s' if count != 1 else ''} · {metrics['volume']:.6g} mm³")
    for ident in dict.fromkeys(b["id"] for b in engine.bindings if b["kind"] == "geometry"):
        name = doc.geometry(ident)["name"]
        value = snapshot["geometries"][ident]
        size = next((f" · {value[k]:.6g} {unit}" for k, unit in (("length", "mm"), ("area", "mm²"))
                     if k in value), "")
        checks.append(f"{name} rebuilt{size}")
    by_id = {f["id"]: f for f in doc.features}
    for call in calls:
        engine.line = call.line
        items = [b for b in engine.bindings if b["kind"] == "feature" and b["line"] == call.line]
        for binding in items:
            feature = by_id[binding["id"]]
            owner = feature["body_id"]
            features = [f for f in doc.features if f["body_id"] == owner]
            metrics = snapshot["bodies"][owner]["metrics"]
            if not metrics and "tool_body_id" not in feature:
                raise ValueError("The target body has no solid.")
            fid = feature["id"]
            later = [f for f in features if doc.ranks()[f["id"]] > doc.ranks()[fid]]
            if call.name in ("corner_holes", "hole_pattern"):
                count = 4 if call.name == "corner_holes" else len(call.args["centers"])
                sid = feature["sketch_id"]
                item = snapshot.get("resolved_sketches", {}).get(sid, doc.sketch(sid))
                try:
                    checks.append(_holes(feature, item, snapshot, count))
                except ValueError:
                    if not later:
                        raise
                    step = engine.evaluator(doc.through_feature(fid))
                    checks.append(_holes(feature, item, step, count) + " before later operations")
                    unverified.append("Check final hole edges after subsequent operations.")
            elif call.name in ("plate", "bracket", "stepped_shaft"):
                # A following boss may expand the final bounds. Validate the original step in that case.
                stock = metrics
                if any(f["kind"] not in ("Pocket", "EdgeFillet", "Chamfer") for f in later):
                    stock = engine.evaluator(doc.through_feature(fid))["bodies"][owner]["metrics"]
                checks.append(_primitive(call.name, doc.sketch(feature["sketch_id"]), feature,
                                         stock, not later or stock is not metrics))
            elif feature["kind"] in ("EdgeFillet", "Chamfer"):
                size = f"R{feature['radius']:g}" if feature["kind"] == "EdgeFillet" else f"{feature['length1']:g}"
                count = len(feature["targets"])
                checks.append(f"{feature['name']} · {size} mm · {count} target{'s' if count != 1 else ''}")
            else:
                checks.append(f"{feature['name']} rebuilt")
    if engine.dofs:
        count = len(engine.dofs)
        checks.append(f"{count} sketch{'es' if count != 1 else ''} solved")
    dof = sum(engine.dofs.values())
    if dof:
        unverified.append(f"Sketches have {dof} remaining degrees of freedom.")
    return {"calls": [call.name for call in calls],
            "checks": checks, "unverified": unverified, "dof": dof, "solved": len(engine.dofs),
            "changed": sorted(engine.changed)}
