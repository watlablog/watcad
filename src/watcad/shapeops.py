"""Associative operations on real BRep edges, curves and trimmed sheets.

Connected wires have an ordered list of exact segments. The sampled paths are
for picking and display only. Native curves stay in the modeling worker.
"""
from collections import Counter, OrderedDict, deque
from itertools import chain
import math

import numpy as np

from . import _watcad_native as native
from .construction import (_axes, _circular, _frame, _line, _normal, _number,
                           _sample, _sketch_curves, _unit, _xyz)
from .geohistory import CURVES, SURFACES
from .references import ANGLE_TOL, DIST_TOL

SHEETS = ("Face", *SURFACES)
SUPPORTS = ("Plane", "Solid", *SHEETS)


def display_results(values):
    """Share display arrays, keeping the exact definitions private to the worker."""
    seen = {}

    def visit(g):
        if id(g) in seen:
            return seen[id(g)]
        result = seen[id(g)] = g.copy()
        result.pop("spec", None)
        for name in ("parts", "components", "candidates"):
            if name in g:
                result[name] = [visit(element) for element in g[name]]
        if "regions" in g:
            result["regions"] = [dict(r, curve=visit(r["curve"])) if "curve" in r else r
                                 for r in g["regions"]]
        return result

    return {i: visit(g) for i, g in values.items()}


def parts(g):
    return g["parts"] if g["kind"] == "Composite" else [g]


def _curves(g):
    paths = parts(g)
    if not all(c["kind"] in CURVES for c in paths):
        raise ValueError("Select curves of the same type of geometry.")
    return paths


def profile(g):
    if g["kind"] == "Line":
        return dict(kind="Line", points=g["points"])
    if g["kind"] in ("Arc", "Circle"):
        return {k: g[k] for k in ("kind", "frame", "radius", "start", "end")}
    if g["kind"] != "Spline":
        raise ValueError("Select a curve.")
    return g["spec"]


def _decoded(raw):
    kind = raw["kind"]
    if kind == "Point":
        return dict(kind="Point", point=raw["point"])
    path = raw["points"]
    if kind == "Line":
        return _line(*path)
    if kind == "Arc":
        center, normal = map(_xyz, (raw["center"], raw["normal"]))
        u = _unit(path[0] - center)
        if np.cross(u, path[1] - center) @ normal < 0:
            normal = -normal
        frame = _frame(center, normal, u)
        closed = math.dist(path[0], path[-1]) < DIST_TOL
        span = 360. if closed else math.degrees(raw["length"]/raw["radius"])
        return _circular("Circle" if closed else "Arc", frame, raw["radius"], 0, span)
    return dict(kind="Spline", points=path, length=raw["length"],
                closed=math.dist(path[0], path[-1]) < DIST_TOL,
                spec=dict(kind="Spline", resolved=raw["resolved"]))


def _reverse(g):
    if g["kind"] == "Line":
        result = _line(*reversed(g["points"]))
    elif g["kind"] in ("Arc", "Circle"):
        result = _circular(g["kind"], g["frame"], g["radius"], g["end"], g["start"])
    else:
        result = _decoded(native.wire_piece(profile(g), None, None, True))
    if "origin_key" in g:
        result["origin_key"] = g["origin_key"]
    return result


def _combined(items):
    if len(items) == 1:
        return items[0]
    segments = list(chain.from_iterable(parts(x) for x in items))
    return dict(kind="Composite", parts=segments, length=sum(g.get("length", 0.) for g in segments))


def _chains(items, tol=DIST_TOL, *, manifold=False, tangent=False):
    """Order by endpoint adjacency, including reversed and closed segments."""
    paths = OrderedDict(enumerate(g for g in items if g["kind"] != "Point"))
    tree = None
    if manifold or len(paths) >= 32:
        ends = [p for c in paths.values() for p in (c["points"][0], c["points"][-1])]
        if len(paths) < 8:
            # A rectangle should not have to load scipy.spatial on first use.
            branched = any(sum(math.dist(p, q) <= tol for q in ends) > 2 for p in ends)
        else:
            from scipy.spatial import cKDTree
            ends = np.asarray(ends)
            tree = cKDTree(ends)
            branched = manifold and max(tree.query_ball_point(ends, tol, return_length=True)) > 2
        if branched:
            raise ValueError("More than two edges meet at a vertex. Check manifold.")

    def candidates(tip):
        if tree is None or len(paths) < 32:
            yield from paths
            return
        # Ordered contours normally match the first unused curve. Otherwise
        # use the spatial index, preserving selection order even at branches.
        first = next(iter(paths))
        yield first
        nearby = tree.query_ball_point(tip, math.nextafter(tol, math.inf))
        for i in sorted({end // 2 for end in nearby}):
            if i != first and i in paths:
                yield i

    wires = []
    while paths:
        ordered = deque([paths.popitem(last=False)[1]])
        for front in (False, True):
            while paths:
                a = ordered[0 if front else -1]
                tip = a["points"][0 if front else -1]
                if math.dist(ordered[0]["points"][0], ordered[-1]["points"][-1]) <= tol:
                    break
                for i in candidates(tip):
                    b = paths[i]
                    if math.dist(tip, b["points"][-1 if front else 0]) <= tol:
                        pass
                    elif math.dist(tip, b["points"][0 if front else -1]) <= tol:
                        b = _reverse(b)
                    else:
                        continue
                    if tangent and np.dot(_sample(a, int(not front))[1], _sample(b, int(front))[1]) < 1-ANGLE_TOL:
                        continue
                    if front:
                        ordered.appendleft(b)
                    else:
                        ordered.append(b)
                    del paths[i]
                    break
                else:
                    break
        wires.append(_combined(ordered))
    for item in items:
        if item["kind"] == "Point" and not any(
                x["kind"] == "Point" and math.dist(item["point"], x["point"]) < DIST_TOL for x in wires):
            wires.append(item)
    return wires


def _closest_gap(wires):
    ends = [parts(w)[i]["points"][i] for w in wires for i in (0, -1)]
    if len(wires) < 8:
        return min(math.dist(p, q) for i, p in enumerate(ends) for q in ends[(i // 2 + 1) * 2:])
    from scipy.spatial import cKDTree
    # Only two endpoints can belong to the same wire, even when it is closed.
    distances, neighbors = cKDTree(ends).query(ends, k=3)
    return distances[neighbors // 2 != np.arange(len(ends))[:, None] // 2].min()


def _extent(g):
    pts = np.array([p for s in parts(g) for p in (s["points"] if "points" in s else [s["point"]])])
    return pts.min(0), pts.max(0)


def _identity(g):
    # Source roles are invariant under hole edits and independent of loop order.
    source = sorted(set(c["origin_key"] for c in parts(g) if "origin_key" in c))
    if source:
        return g["kind"] + "-" + "_".join(source)
    return g["kind"]


def _location(g):
    a, b = _extent(g)
    return ",".join(f"{v:.6f}" for v in np.round((a+b)/2, 6)+0.)


def _component_keys(wires):
    keys = [_identity(w) for w in wires]
    counts = Counter(keys)
    for i, w in enumerate(wires):
        if counts[keys[i]] > 1:
            keys[i] += "@" + _location(w)
    # Concentric loops on a washer share both type and centre. Ordering by
    # radius binds inner/outer independently of kernel loop enumeration.
    for key, count in Counter(keys).items():
        if count == 1:
            continue
        ids = [i for i, k in enumerate(keys) if k == key]
        if all(wires[i]["kind"] == "Circle" for i in ids):
            ids.sort(key=lambda i: wires[i]["radius"])
            if all(wires[j]["radius"] - wires[i]["radius"] > DIST_TOL for i, j in zip(ids, ids[1:])):
                for rank, i in enumerate(ids, 1):
                    keys[i] += f"-radius{rank}of{count}"
                continue
        # A centre alone also cannot distinguish two crossing line segments.
        for i in ids:
            path = parts(wires[i])[0]
            if "points" in path:
                keys[i] += "-" + ",".join(f"{v:.6f}" for v in path["points"][0])
    if len(set(keys)) < len(keys):
        raise ValueError("Coincident or ambiguous results. Check the selected elements.")
    return keys


def _results(wires, selected=None, nearest=None):
    if not wires:
        raise ValueError("No usable result. Check the selected limits and directions.")
    candidates = [dict(w, key=key) for w, key in zip(wires, _component_keys(wires))]
    choices = candidates
    if selected:
        choices = []
        for key in dict.fromkeys(selected):
            hits = [c for c in candidates if c["key"] == key]
            if len(hits) != 1:
                raise ValueError("The selected result changed or is ambiguous. Select the component again.")
            choices.extend(hits)
    elif nearest:
        choices = [candidates[i] for i in nearest]
    result = dict(_combined(choices), components=choices)
    if len(candidates) > 1:
        result["candidates"] = candidates
    return result


def _role(snapshot, body, faces):
    info = snapshot["bodies"][body]["faces"]
    return "-".join(sorted(f'{info[i]["feature"]}r{info[i]["role"]}' for i in faces))


def _support(r, g):
    if g["kind"] == "Plane":
        return dict(kind="Plane", frame=g["frame"])
    if g["kind"] == "Solid":
        return g["spec"]
    spec = r._sheet_spec(g)
    if "patch" in g and len(g["faces"]) > 1:
        return dict(kind="Extract", source=spec, face=g["patch"])
    return spec


def _edges(r, g):
    if g["kind"] == "Face":
        spec = dict(kind="Solid", solid=r.snapshot["exports"][g["body"]]["data"])
    else:
        spec = g["spec"]
    if not hasattr(r, "edge_cache"):
        r.edge_cache = {}
    key = ("body", g["body"]) if "body" in g else id(spec)
    if key not in r.edge_cache:
        r.edge_cache[key] = native.wire_boundaries(spec)
    return r.edge_cache[key]


def _edge_curve(r, g, e):
    c = _decoded(e["curve"])
    if "body" in g:
        c["origin_key"] = _role(r.snapshot, g["body"], e["adjacent"])
    return c


def subelement(r, g, ref):
    if "component" in ref:
        hits = [c for c in g.get("components", []) if c["key"] == ref["component"]]
        if len(hits) != 1:
            raise ValueError("The component is missing or ambiguous. Replace the reference.")
        g = hits[0]
    if "edge" in ref:
        if type(ref["edge"]) is not int or ref["edge"] < 0:
            raise ValueError("Select a valid edge.")
        if g["kind"] in SHEETS:
            if ref.get("role") in ("start", "end"):
                index = ref["edge"]
                edge = g["edge_items"][index]
                if not edge:
                    raise ValueError("Select the endpoint of a boundary edge.")
                return dict(kind="Point", point=edge["points"][0 if ref["role"] == "start" else -1])
            e = next((e for e in _edges(r, g) if e["edge"] == ref["edge"]), None)
            if e is None:
                raise ValueError("Select a real surface edge.")
            g = _edge_curve(r, g, e)
        else:
            g = _curves(g)[ref["edge"]]
    if ref.get("role") in ("start", "end") and g["kind"] in CURVES:
        return dict(kind="Point", point=g["points"][0 if ref["role"] == "start" else -1])
    return g


def _inputs(r, refs):
    result = []
    for ref in refs:
        if isinstance(ref, dict) and "sketch" in ref:
            result.extend(_sketch_curves(r.snapshot, ref))
        else:
            result.extend(parts(r.get(ref)))
    if not result:
        raise ValueError("Select at least one input.")
    return result


def _solid_edge(r, ref):
    from .measurement import geometry
    body = ref["body"]
    spec = r.get({"solid": body})
    index = geometry(None, r.snapshot, ref)["native"]["index"]
    roles = r.snapshot["exports"][body]["edge_roles"][index]
    if not roles:
        raise ValueError("Select a non-seam edge.")
    hits = [e for e in _edges(r, spec) if [i+1 for i in e["adjacent"]] == roles]
    if len({e["edge"] for e in hits}) != 1:
        raise ValueError("Ambiguous boundary edge. Select a face or another edge.")
    # A solid edge has two possible support faces. Prefer the larger planar
    # face (e.g. the plate, not a hole wall), never kernel enumeration order.
    faces = r.snapshot["bodies"][body]["measure_items"]["face"]
    return spec, max(hits, key=lambda e: (faces[e["face"]]["kind"] == "plane",
                                          faces[e["face"]]["area"], -e["face"]))


def boundary(r, p):
    mode, ref = p.get("mode", "all"), p["source"]
    if mode not in ("all", "outer", "inner", "complete", "point", "tangent", "none"):
        raise ValueError("Choose a boundary propagation mode.")
    seed = None
    if isinstance(ref, dict) and "edge" in ref:
        g = r.get({"geometry": ref["geometry"]})
        if g["kind"] not in SHEETS or ref.get("role"):
            raise ValueError("Select an edge of a surface.")
        seed = next((e for e in _edges(r, g) if e["edge"] == ref["edge"]), None)
        if seed is None:
            raise ValueError("Select a real surface edge.")
    elif isinstance(ref, dict) and ref.get("kind") == "edge":
        g, seed = _solid_edge(r, ref)
    else:
        g = r.get(ref)
    if g["kind"] in SHEETS or seed:
        edges = _edges(r, g)
        face = seed["face"] if seed else g["spec"]["face"] if g["kind"] == "Face" else g.get("patch")
        records = [e for e in edges if (e["face"] == face if face is not None else len(e["adjacent"]) == 1)]
        if seed and mode in ("none", "complete", "point", "tangent"):
            records = [e for e in records if e["loop"] == seed["loop"]]
            if mode == "none":
                records = [seed]
        if mode in ("outer", "inner"):
            records = [e for e in records if (e["loop"] == 0) == (mode == "outer")]
        if mode == "none" and not seed:
            raise ValueError("Pick a single edge for No propagation.")
        if seed:
            records.sort(key=lambda e: e["edge"] != seed["edge"])
        wires = _chains([_edge_curve(r, g, e) for e in records], tangent=mode == "tangent")
        if seed and mode in ("complete", "point", "tangent"):
            wires = wires[:1]
    elif g["kind"] in (*CURVES, "Composite"):
        wires = g.get("components") or [g]
        if mode in ("outer", "inner"):
            if not all(math.dist(parts(w)[0]["points"][0], parts(w)[-1]["points"][-1]) <= DIST_TOL for w in wires):
                raise ValueError("Select closed contours.")
            # Determine nesting in the common plane, independent of winding.
            from .construction import _fit
            def contains(loop, point):
                x, y = point
                a, b = loop[:-1], loop[1:]
                cross = (a[:,1] > y) != (b[:,1] > y)
                a, b = a[cross], b[cross]
                at = a[:,0]+(y-a[:,1])*(b[:,0]-a[:,0])/(b[:,1]-a[:,1])
                return np.count_nonzero(x < at) % 2
            o, u, v = _axes(_fit([p for w in wires for c in parts(w) for p in c["points"]], strict=True))
            loops = [np.array([p for c in parts(w) for p in c["points"]])-o for w in wires]
            flat = [pts @ np.array([u,v]).T for pts in loops]
            wires = [w for i,w in enumerate(wires) if (sum(contains(path, flat[i][0])
                     for j, path in enumerate(flat) if j != i) % 2 == 0) == (mode == "outer")]
        else:
            result = []
            for w in wires:
                a, b = _curves(w)[0]["points"][0], _curves(w)[-1]["points"][-1]
                if math.dist(a, b) <= DIST_TOL:
                    result.append(w)
                else:
                    result.extend([dict(kind="Point", point=q) for q in (a,b)])
            wires = result
    else:
        raise ValueError("Choose a surface, a face or an open curve.")
    return _results(wires, p.get("selected"))


def _input(r, ref):
    if isinstance(ref, dict) and "sketch" in ref:
        values = _inputs(r, [ref])
        return _combined(values)
    return r.get(ref)


def _intersections(r, a, b):
    def rank(g):
        return {"Plane": 3, "Solid": 1}.get(g["kind"], 2 if g["kind"] in SHEETS else 0)

    if rank(a) > rank(b):
        a, b = b, a
    if a["kind"] == "Plane":
        n, m = _normal(a["frame"]), _normal(b["frame"])
        d = np.cross(n, m)
        if np.linalg.norm(d) < ANGLE_TOL:
            raise ValueError("Parallel planes have no unique intersection.")
        origin = np.linalg.solve([n, m, d], [n @ a["frame"]["o"], m @ b["frame"]["o"], 0])
        return [_line(origin-50*_unit(d), origin+50*_unit(d))]
    if a["kind"] == b["kind"] == "Solid":
        raise ValueError("Select a plane or surface to section the solid.")
    first = _support(r, a) if rank(a) else profile(a)
    second = _support(r, b) if rank(b) else profile(b)
    if not rank(a) and b["kind"] == "Plane":
        o = np.asarray(b["frame"]["o"])
        second["half"] = 2*max(np.linalg.norm(p-o) for p in a["points"])+1
    if a["kind"] == b["kind"] == "Line":
        from .construction import _line_pair
        u, v = (_sample(g, 0) for g in (a, b))
        normal = np.cross(u[1], v[1])
        delta = v[0] - u[0]
        if np.linalg.norm(normal) < ANGLE_TOL:
            if np.linalg.norm(np.cross(delta, u[1])) > DIST_TOL:
                return []
            ends = [float((p-u[0]) @ u[1]) for p in b["points"]]
            low, high = max(0., min(ends)), min(a["length"], max(ends))
            if high < low-DIST_TOL:
                return []
            if high-low > DIST_TOL:
                raise ValueError("The lines overlap. Choose a transverse crossing.")
            return [dict(kind="Point", point=(u[0]+low*u[1]).tolist())]
        if abs(delta @ _unit(normal)) > DIST_TOL:
            return []
        hit, _, _, _ = _line_pair([u, v])
        if all(-DIST_TOL <= (hit-x) @ d <= g["length"]+DIST_TOL
               for (x, d), g in ((u, a), (v, b))):
            return [dict(kind="Point", point=hit.tolist())]
        return []
    try:
        raw = native.wire_intersect(first, second)
    except RuntimeError as exc:
        if str(exc).startswith(("No curve intersection", "No intersection on support")) and "SmStatus=1" in str(exc):
            return []
        raise
    items = []
    for result in raw:
        g = _decoded(result)
        if result.get("supports"):
            g["origin_key"] = _role(r.snapshot, a["body"], result["supports"])
        items.append(g)
    return items


def intersection(r, p):
    first, second = (_input(r, p[key]) for key in ("first", "second"))
    items = [item for a in parts(first) for b in parts(second) for item in _intersections(r, a, b)]
    return _results(_chains(items), p.get("selected"))


def _project_point(r, x, support, d):
    if support["kind"] == "Plane":
        f = support["frame"]
        n = _normal(f)
        d = n if d is None else _unit(d)
        if abs(d @ n) < ANGLE_TOL:
            raise ValueError("Choose a direction crossing the support plane.")
        return [dict(kind="Point", point=(x+d*((f["o"]-x) @ n)/(n @ d)).tolist())]
    if d is None:
        sample = native.surface_sample(_support(r, support), point=x.tolist())
        n = _unit(sample["normal"])
        if np.linalg.norm(np.cross(x-sample["point"], n)) > DIST_TOL:
            raise ValueError("The projected point is outside the trimmed support.")
        return [dict(kind="Point", point=sample["point"])]
    mesh = support.get("mesh")
    if not mesh:
        mesh = native.surface3d(_support(r, support))["mesh"]
    half = max(np.linalg.norm(x-p) for p in mesh["points"])+1
    return _intersections(r, _line(x-half*d, x+half*d), support)


def _project_contour(r, contour, support, direction):
    results = []
    for g in parts(contour):
        if g["kind"] == "Point":
            projected = _project_point(r, _xyz(g["point"]), support, direction)
        else:
            projected = [_decoded(c) for c in native.wire_project(profile(g), _support(r, support), direction)]
        if not projected:
            raise ValueError("An input misses the support. Check the projection direction.")
        results.extend(projected)
    wires = _chains(results)
    if direction is not None and len(wires) > 1:
        # A projection through a cylinder has distinct near/far branches. Bind
        # them by depth, independent of kernel enumeration and edited radius.
        limits = []
        for i, w in enumerate(wires):
            depths = [float(direction @ q) for c in parts(w)
                      for q in (c["points"] if "points" in c else [c["point"]])]
            limits.append((min(depths), max(depths), i))
        limits.sort()
        if all(b + DIST_TOL < c for (_, b, _), (c, _, _) in zip(limits, limits[1:])):
            for rank, (_, _, i) in enumerate(limits):
                for c in parts(wires[i]):
                    c["origin_key"] = f"depth{rank+1}of{len(wires)}"
    return wires


def _nearest(contour, wires):
    """Compare branches of the same input, never discard another input."""
    if len(wires) == 1:
        return 0
    # Distances to line segments avoid penalizing long straight source
    # edges when the projected curve has many more samples.
    paths = [np.array(c["points"] if "points" in c else [c["point"], c["point"]])
             for c in parts(contour)]
    a = np.concatenate([p[:-1] for p in paths])
    d = np.concatenate([np.diff(p, axis=0) for p in paths])
    length2 = np.maximum(np.sum(d*d, axis=1), 1e-30)

    def gap(point):
        delta = point-a
        t = np.clip(np.sum(delta*d, axis=1)/length2, 0., 1.)
        return np.linalg.norm(delta-d*t[:, None], axis=1).min()

    distances = [max(gap(p) for c in parts(w)
                     for p in (c["points"] if "points" in c else [c["point"]])) for w in wires]
    indices = np.argsort(distances)
    if distances[indices[1]] - distances[indices[0]] <= DIST_TOL:
        raise ValueError("Two solutions are equally near. Select a result explicitly.")
    return int(indices[0])


def project(r, p):
    support = r.get(p["support"])
    if support["kind"] not in ("Plane", *SHEETS):
        raise ValueError("Select a plane or a surface for the projection.")
    direction = r.direction(p["direction"]) if "direction" in p else None
    inputs = _inputs(r, p["projected"])
    wires, nearest = [], []
    for contour in _chains(inputs):
        projections = _project_contour(r, contour, support, direction)
        if p.get("nearest"):
            nearest.append(len(wires) + _nearest(contour, projections))
        wires.extend(projections)
    return _results(wires, p.get("selected"), nearest)


def _sheet(r, spec, source_body=None):
    data = r.surface_data(spec, source_body)
    if _number(data["area"]) <= 0:
        raise ValueError("The operation produced an empty surface.")
    return dict(data, kind="Sheet", spec=spec)


def _expanded(r, g):
    """Walk tangent neighbors on the original, uncut topology."""
    base = g["spec"]
    if g["kind"] == "Face":
        source = {"solid": r.snapshot["exports"][g["body"]]["data"]}
        start = base["face"]
    elif "patch" in g:
        source = {"source": base}
        start = g["patch"]
    else:
        return [base]
    # Index tangent neighbors once. A reverse-ordered chain of fillets
    # otherwise needs a full sweep of the body's edges for each new face.
    neighbors = {}
    for edge in _edges(r, g):
        if edge["tangent"]:
            neighbors.setdefault(edge["face"], set()).update(edge["adjacent"])
    faces, pending = {start}, [start]
    while pending:
        for face in neighbors.get(pending.pop(), ()):
            if face not in faces:
                faces.add(face)
                pending.append(face)
    return [dict(kind="Extract", **source, face=i) for i in sorted(faces)]


def join_or_extract(r, p, extract):
    refs = p["elements"]
    items = _inputs(r, refs)
    if not extract and len(items) < 2:
        raise ValueError("Select at least two curves or surfaces to join.")
    if extract and p.get("propagation", "none") not in ("none", "tangent"):
        raise ValueError("Choose a propagation type.")
    tol = _number(p.get("tolerance", .001))
    if tol <= 0:
        raise ValueError("Enter a positive merging distance.")
    if all(g["kind"] in SHEETS for g in items):
        surfaces = []
        for g in items:
            for spec in (_expanded(r, g) if p.get("propagation") == "tangent" else [_support(r, g)]):
                if spec not in surfaces:
                    surfaces.append(spec)
        if len(surfaces) < 2 and not extract:
            raise ValueError("Choose two distinct surfaces.")
        spec = surfaces[0] if len(surfaces) == 1 else dict(
            kind="Join", surfaces=surfaces, tolerance=tol, connectivity=not extract and p.get("connectivity", True),
            tangency=p.get("tangency", False), manifold=p.get("manifold", True))
        source = None
        if extract and all(g["kind"] == "Face" and g["body"] == items[0]["body"] for g in items):
            source = items[0]["body"]
        return _sheet(r, spec, source)
    if extract and all(g["kind"] == "Point" for g in items):
        return _results(items)
    if not all(g["kind"] in CURVES for g in items):
        raise ValueError("Select only curves, only faces or only points.")
    if extract:
        return _results(items)
    wires = _chains(items, tol, manifold=p.get("manifold", True))
    if p.get("connectivity", True) and len(wires) != 1:
        gap = _closest_gap(wires)
        raise ValueError(f"Join has {len(wires)} disconnected curves. Closest gap: {gap:.6g} mm.")
    if p.get("tangency"):
        for wire in wires:
            spans = parts(wire)
            for c, d in zip(spans, spans[1:] + spans[:1]):
                if (math.dist(c["points"][-1], d["points"][0]) <= tol
                        and np.dot(_sample(c, 1)[1], _sample(d, 0)[1]) < 1-ANGLE_TOL):
                    raise ValueError("Join requires tangent connections. Check the selected ends.")
    return _results(wires)


def _curve_coordinate(c, point):
    from scipy.optimize import minimize_scalar
    x = _xyz(point)
    if c["kind"] == "Line":
        a, b = np.asarray(c["points"])
        d = b-a
        ratio = float(np.clip((x-a) @ d / (d @ d), 0, 1))
    else:
        def distance(t):
            return np.linalg.norm(_sample(c, t)[0]-x)
        ts = np.linspace(0, 1, 33)
        i = int(np.argmin([distance(t) for t in ts]))
        a, b = ts[max(0, i-1)], ts[min(len(ts)-1, i+1)]
        ratio = min((a, b, minimize_scalar(distance, bounds=(a,b), method="bounded",
                                         options={"xatol": 1e-12}).x), key=distance)
    return ratio, math.dist(_sample(c, ratio)[0], x)


def _portion(g, a, b):
    if a == 0 and b == 1:
        return g
    x, y = _sample(g, a)[0], _sample(g, b)[0]
    if g["kind"] == "Line":
        return _line(x, y)
    if g["kind"] in ("Circle", "Arc"):
        start = g["start"]
        span = g["end"] - start
        return _circular("Arc", g["frame"], g["radius"], start+span*a, start+span*b)
    return _decoded(native.wire_piece(profile(g), x if a else None, y if b < 1 else None, False))


def _cut_contour(r, contour, cutters):
    """Only intersections split a wire. A pre-existing joint is not a cut."""
    edges = _curves(contour)
    length = contour["length"]
    closed = math.dist(edges[0]["points"][0], edges[-1]["points"][-1]) <= DIST_TOL
    cuts = []
    offset = 0.
    for edge in edges:
        for tool in cutters:
            hits = [tool] if tool["kind"] == "Point" else _intersections(r, edge, tool)
            for hit in hits:
                if hit["kind"] != "Point":
                    raise ValueError("The curves overlap. Choose a crossing or a point.")
                t, gap = _curve_coordinate(edge, hit["point"])
                if gap > DIST_TOL:
                    continue
                d = offset + t * edge["length"]
                if d <= DIST_TOL or length-d <= DIST_TOL:
                    if not closed:
                        continue
                    d = 0.
                if all(abs(d-cut) > DIST_TOL for cut in cuts):
                    cuts.append(d)
        offset += edge["length"]
    if not cuts:
        raise ValueError("No interior crossing. Select a cutting element on the curve.")
    if closed and len(cuts) < 2:
        raise ValueError("A closed curve needs two cuts.")
    cuts.sort()

    def interval(a, b):
        # Preserve the original parametrization across the seam of a circle.
        if contour["kind"] == "Circle" and b > length:
            sweep = contour["end"] - contour["start"]
            start = contour["start"]
            return _circular("Arc", contour["frame"], contour["radius"],
                             start + sweep*(a/length-1), start + sweep*(b/length-1))
        pieces = []
        offset = 0.
        for edge in edges * (2 if b > length else 1):
            extent = edge["length"]
            low, high = max(0., a-offset), min(extent, b-offset)
            if high-low > DIST_TOL:
                pieces.append(_portion(edge, 0. if low < DIST_TOL else low/extent,
                                       1. if extent-high < DIST_TOL else high/extent))
            offset += extent
        return _combined(pieces)

    if closed and cuts[0] > 0.:
        return [interval(cuts[-1], length+cuts[0])] + [
            interval(a, b) for a, b in zip(cuts, cuts[1:])]
    stops = ([0.] if not closed else []) + cuts + [length]
    return [interval(a, b) for a, b in zip(stops, stops[1:])]


def _split_wire(r, first, second, p, trim):
    groups = [(first, second)]
    if trim:
        _curves(second)
        groups.append((second, first))
    regions = []
    for source, (g, tool) in enumerate(groups):
        if len(g.get("components", ())) > 1:
            raise ValueError("Select one continuous contour in the 3D view.")
        segments = _cut_contour(r, g, parts(tool))
        for i, segment in enumerate(segments):
            reverse = p.get("other2" if source else "other", False)
            selected = p.get("both", False) or i == (len(segments)-1 if reverse else 0)
            regions.append(dict(source=source, curve=segment, selected=selected,
                                point=_sample(segment, .5)[0].tolist(), length=segment["length"]))
    for mode in ("keep", "remove"):
        chosen = set()
        for point in p.get(mode, []):
            nearest = sorted((min(_curve_coordinate(c, point)[1] for c in parts(reg["curve"])), i)
                             for i, reg in enumerate(regions))
            if nearest[1][0]-nearest[0][0] < DIST_TOL:
                raise ValueError("Pick inside the desired segment, away from the crossing.")
            chosen.add(nearest[0][1])
        for i, reg in enumerate(regions):
            if any(reg["source"] == regions[j]["source"] for j in chosen):
                reg["selected"] = (i in chosen) == (mode == "keep")
    selected = [reg["curve"] for reg in regions if reg["selected"]]
    if trim and len({reg["source"] for reg in regions if reg["selected"]}) < 2:
        raise ValueError("Keep a curve from each input.")
    wires = _chains([c for w in selected for c in parts(w)]) if trim else selected
    return dict(_results(wires), regions=regions)


def split_or_trim(r, p, trim):
    if p.get("keep") and p.get("remove"):
        raise ValueError("Use either keep or remove, not both.")
    if p.get("both") and (p.get("keep") or p.get("remove")):
        raise ValueError("Choose both sides or select individual regions.")
    first, second = (_input(r, p[key]) for key in ("target", "cutter"))
    if first["kind"] in (*CURVES, "Composite"):
        return _split_wire(r, first, second, p, trim)
    if first["kind"] not in SHEETS:
        raise ValueError("Select a curve or a sheet to split. Solids are not modified.")
    if second["kind"] in (*CURVES, "Composite") and not trim:
        tool = dict(kind="Curves", curves=[profile(c) for c in _curves(second)])
    elif second["kind"] in SHEETS or second["kind"] == "Plane" and not trim:
        tool = _support(r, second)
    else:
        raise ValueError("Choose another sheet for Trim, or a cutting curve, plane or sheet for Split.")
    spec = dict(kind="Trim" if trim else "Split", target=_support(r, first), cutter=tool)
    spec.update({k: p[k] for k in ("other", "both", "other2", "keep", "remove") if k in p})
    return _sheet(r, spec)


def compute(r, kind, p):
    if kind == "Projection":
        return project(r, p)
    if kind == "Intersection":
        return intersection(r, p)
    if kind == "Boundary":
        return boundary(r, p)
    if kind in ("Extract", "Join"):
        return join_or_extract(r, p, kind == "Extract")
    return split_or_trim(r, p, kind == "Trim")
