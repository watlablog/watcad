"""Non-driving Part measurements. No Qt, display indices or native handles in kept results."""

from copy import deepcopy
from itertools import product
import math

import numpy as np

from .external import topology_key
from .materials import density_for
from .measuregeom import ROUNDS, analytic, approximate, unit
from .references import PLANES
from .sketch import curve, position, samples
from .viewdata import assemble_snapshot

MISSING = "The measured element is missing or ambiguous. Select it again."


def solid_target(snapshot, kind, index):
    """Capture a stable key. Only a temporary, same-generation pick may use a local index."""
    owners = ([f["body_id"] for f in snapshot["faces"]] if kind == "face"
              else snapshot[kind+"_body_ids"])
    owner = owners[index]
    target = dict(kind=kind, body=owner)
    key = topology_key(snapshot, kind, index)
    if key:
        target["key"] = [key[2], [list(pair) for pair in key[3]]]
    else:
        target["index"] = owners[:index].count(owner)
    return target


def display_index(snapshot, target):
    kind, body = target["kind"], target["body"]
    if "key" in target:
        shape, roles = target["key"]
        key = (kind, body, shape, tuple(map(tuple, roles)))
        try:
            return snapshot["topology_keys"][kind].index(key)
        except ValueError:
            raise ValueError(MISSING) from None
    if "index" not in target:
        raise ValueError(MISSING)
    owners = ([f["body_id"] for f in snapshot["faces"]] if kind == "face"
              else snapshot[kind+"_body_ids"])
    indices = [i for i, owner in enumerate(owners) if owner == body]
    if target["index"] >= len(indices):
        raise ValueError(MISSING)
    return indices[target["index"]]


def _world(frame, xy):
    return np.asarray(frame["o"])+np.asarray(xy) @ np.array([frame["u"], frame["v"]])


def _sketch_item(doc, snapshot, target):
    sid, ref = target["id"], target["ref"]
    frame = snapshot["frames"][sid]
    sketch = snapshot.get("resolved_sketches", {}).get(sid, doc.sketch(sid))
    if ref[0] != "e":
        return dict(kind="point", point=_world(frame, position(sketch, ref)).tolist())
    entity = curve(sketch, tuple(ref))
    kind = entity["kind"]
    if kind == "point":
        return dict(kind="point", point=_world(frame, entity["points"][0]).tolist())
    path = _world(frame, samples(entity, 360))
    g = dict(kind=kind, polyline=path)
    if kind == "line":
        g.update(points=path.tolist(), length=math.dist(*path))
    elif kind in ROUNDS:
        start, stop = (0., math.tau) if kind == "circle" else (entity["start"], entity["end"])
        angles = np.linspace(start, stop, 3)
        c, r = np.asarray(entity["center"]), entity["radius"]
        points = _world(frame, c+r*np.column_stack((np.cos(angles), np.sin(angles))))
        tangents = np.column_stack((-np.sin(angles), np.cos(angles))) @ np.array([frame["u"], frame["v"]])
        g.update(points=points.tolist(), center=_world(frame, c).tolist(), radius=r, length=r*abs(stop-start),
                 normal=np.cross(frame["u"], frame["v"]).tolist())
        if kind == "arc":
            g["tangents"] = (tangents[[0, 2]]*np.sign(stop-start)).tolist()
    else:
        raise ValueError("Select one sketch curve or point.")
    return g


def geometry(doc, snapshot, target):
    """Resolve one actual entity. The polyline/triangles are solely for fallback."""
    kind = target["kind"]
    try:
        if kind == "geometry":
            from .geohistory import SURFACES, projection, sheet_signature
            value = snapshot["geometries"][target["id"]]
            if "signature" in target and target["signature"] != sheet_signature(value, target):
                raise ValueError(MISSING)
            if "face" in target:
                i = target["face"]
                if type(i) is not int or i < 0 or value["kind"] not in SURFACES:
                    raise ValueError(MISSING)
                face, mesh = value["faces"][i], value["mesh"]
                # Keep the kernel's area/centroid. Restrict distance fallback
                # to this patch too, even when its siblings touch the probe.
                ids = np.asarray(mesh["triangle_face_ids"])
                mask = ids == i
                if not mask.any():
                    raise ValueError(MISSING)
                value = dict(face, kind=value["kind"], faces=[face],
                             mesh=dict(points=mesh["points"], triangles=np.asarray(mesh["triangles"])[mask],
                                       triangle_face_ids=ids[mask]))
            if "component" in target:
                matches = [c for c in value.get("components", ()) if c["key"] == target["component"]]
                if len(matches) != 1:
                    raise ValueError(MISSING)
                value = matches[0]
            if "edge" in target:
                i = target["edge"]
                if type(i) is not int or i < 0 or not value["edge_items"][i]:
                    raise ValueError(MISSING)
                edge = value["edge_items"][i]
                if "role" in target:
                    return dict(kind="point", point=edge["points"][0 if target["role"] == "start" else -1])
                return dict(edge, polyline=value["edges"][i])
            if value["kind"] == "Composite":
                paths = [s["points"] for s in value["parts"] if "points" in s]
                if len(paths) != len(value["parts"]):
                    raise ValueError("Select a single point from the result.")
                path = paths[len(paths)//2]
                return dict(kind="curve", length=value["length"], paths=paths, polyline=path,
                            points=[paths[0][0], path[len(path)//2], paths[-1][-1]])
            if value["kind"] == "Point":
                return dict(kind="point", point=value["point"])
            if value["kind"] == "Plane":
                f = value["frame"]
                n = np.cross(f["u"], f["v"]).tolist()
                return dict(kind="plane", normal=n, origin=f["o"], direction=n)
            if value["kind"] in SURFACES:
                mesh = value["mesh"]
                g = dict(kind="surface", face_mesh=mesh, area=value["area"])
                if len(value["faces"]) == 1:
                    face = value["faces"][0]
                    if face["kind"] in ("cylinder", "sphere", "torus"):
                        g["kind"] = face["kind"]
                        for key in ("center", "axis", "radius", "major_radius"):
                            if key in face:
                                g[key] = face[key]
                    if "perimeter" in face:
                        g["perimeter"] = face["perimeter"]
                if "centroid" in value:
                    g["centroid"] = value["centroid"]
                else:
                    triangles = np.asarray(mesh["points"])[np.asarray(mesh["triangles"])]
                    a, b, c = triangles.transpose(1, 0, 2)
                    weights = np.linalg.norm(np.cross(b-a, c-a), axis=1)
                    g["centroid"] = np.average(triangles.mean(axis=1), axis=0, weights=weights).tolist()
                    g["notes"] = ["Centroid estimated from the display mesh."]
                if value.get("frame"):
                    f = value["frame"]
                    g["normal"] = np.cross(f["u"], f["v"]).tolist()
                return g
            path = value["points"]
            g = (dict(kind="curve", points=[path[0], path[len(path)//2], path[-1]])
                 if value["kind"] == "Spline" else projection(value))
            return dict(g, polyline=path, length=value["length"])
        if kind == "plane":
            f = PLANES[target["name"]]
            n = np.cross(f["u"], f["v"]).tolist()
            return dict(kind="plane", normal=n, origin=f["o"], direction=n)
        if kind == "sketch":
            return _sketch_item(doc, snapshot, target)
        index = display_index(snapshot, target)
        if kind == "point":
            return dict(kind="point", point=list(snapshot["mesh"]["corner_points"][index]))
        owners = ([f["body_id"] for f in snapshot["faces"]] if kind == "face" else snapshot["edge_body_ids"])
        local = owners[:index].count(target["body"])
        body = snapshot["bodies"][target["body"]]
        mesh = body["mesh"]
        g = dict(body["measure_items"][kind][local])
        if not g:
            raise ValueError("Cannot measure this element.")
        g["native"] = dict(kind=kind, body=target["body"], index=local)
        if kind == "edge":
            g["polyline"] = mesh["edges"][local]
        else:
            g["face_mesh"] = mesh
        return g
    except (StopIteration, KeyError, IndexError):
        raise ValueError(MISSING) from None


def _interpret(g, target, mode, between):
    kind = g["kind"]
    edge = kind in ("line", "circle", "arc", "curve")
    if ((mode == "point" and kind != "point") or (mode == "edge" and not edge)
            or (mode == "surface" and (edge or kind == "point"))
            or (mode == "center" and kind not in ROUNDS)
            or (mode == "axis" and kind != "cylinder")):
        raise ValueError("Select an element matching the selection mode.")
    if not between:
        return [g]
    if mode in ("any", "center") and kind in ROUNDS:
        return [dict(kind="point", point=g["center"])]
    if mode in ("any", "axis") and kind == "cylinder":
        return [dict(kind="axis", origin=g["center"], direction=g["axis"])]
    if mode == "pick":
        if "hit" not in target:
            raise ValueError("Click a position on the geometry in the 3D view.")
        hit = np.asarray(target["hit"])
        if kind == "point":
            return [g]
        if "native" in g:
            # A tessellated pick can fall just inside a hole or off a curved
            # face. The worker projects it back onto the actual boundary.
            return [dict(kind="point", point=hit.tolist(), sampled=not target.get("projected"))]
        if kind == "plane":
            n = unit(g["normal"])
            hit = hit-((hit-g["origin"])@n)*n
        elif kind in (*ROUNDS, "line"):
            hit = analytic(dict(kind="point", point=hit), g)[1]
        else:
            return [dict(kind="point", point=hit.tolist(), sampled=True)]
        return [dict(kind="point", point=hit.tolist())]
    if mode == "infinite":
        if kind == "line":
            p, q = g["points"]
            return [dict(kind="axis", origin=p, direction=unit(np.subtract(q, p)).tolist())]
        if kind == "plane":
            return [dict(kind="plane", origin=g["origin"], direction=g["normal"])]
        if kind == "surface" and "normal" in g:
            return [dict(kind="plane", origin=g["centroid"], direction=g["normal"])]
        if kind in ("arc", "curve") and "tangents" in g:
            return [g, dict(kind="ray", origin=g["points"][0], direction=(-unit(g["tangents"][0])).tolist()),
                    dict(kind="ray", origin=g["points"][-1], direction=unit(g["tangents"][1]).tolist())]
    return [g]


def resolve(doc, snapshot, target, mode, between=True):
    return _interpret(geometry(doc, snapshot, target), target, mode, between)


def _item(g, exact):
    kind = g["kind"]
    result = {k: v for k, v in g.items() if k not in ("native", "face_mesh", "polyline", "paths", "tangents")}
    if kind == "point":
        result["anchor"] = g["point"]
    elif "polyline" in g:
        p = g["points"]
        result["anchor"] = np.mean(p, axis=0).tolist() if kind == "line" else p[1]
        if "length" not in g:
            if exact:
                raise ValueError("Exact curve length unavailable.")
            result.update(approx=True, length=float(np.linalg.norm(np.diff(g["polyline"], axis=0), axis=1).sum()))
        if kind == "line":
            result["direction"] = unit(np.subtract(p[-1], p[0])).tolist()
        if kind == "arc":
            result["angle"] = math.degrees(result["length"]/g["radius"])
    elif "face_mesh" in g:
        if "area" not in g or "centroid" not in g:
            if exact:
                raise ValueError("Exact trimmed surface properties unavailable.")
            mesh = g["face_mesh"]
            mask = np.asarray(mesh["triangle_face_ids"]) == g["native"]["index"]
            a, b, c = np.asarray(mesh["points"])[np.asarray(mesh["triangles"])[mask]].transpose(1, 0, 2)
            areas = np.linalg.norm(np.cross(b-a, c-a), axis=1)/2
            result.update(approx=True, area=float(areas.sum()),
                          centroid=np.average((a+b+c)/3, axis=0, weights=areas).tolist())
        result["anchor"] = result["centroid"]
    else:
        result["anchor"] = g["origin"]
    return result


def inertia(doc, snapshot, targets, density=None):
    """Combine unit-density centroidal tensors via the parallel axis theorem."""
    if density is None:
        density = density_for(doc)
    if type(density) not in (int, float) or not 0 < density < math.inf:
        raise ValueError("Enter a positive density.")
    all_part = targets == [{"kind": "part"}]
    bodies = {b["id"]: b for b in doc.bodies}
    ids = set(bodies) if all_part else {t["id"] for t in targets}
    if ids - bodies.keys():
        raise ValueError("A measured body was deleted. Select a replacement.")
    skip = set()
    for owner in ids:
        consumer = doc.consumer(owner)
        while consumer:
            if consumer["body_id"] in ids:
                skip.add(owner)
                break
            consumer = doc.consumer(consumer["body_id"])
    notes, metrics, included = [], [], []
    if skip:
        notes.append("Consumed tool bodies are excluded from the total.")
    for i in sorted(ids - skip):
        m = snapshot["bodies"].get(i, {}).get("metrics")
        if m and m["volume"] > 0:
            metrics.append(m)
            included.append(i)
        else:
            reason = "unresolved" if "pending" in bodies[i] else "empty"
            notes.append(f'{bodies[i]["name"]} is {reason} and was skipped.')
    if not metrics:
        raise ValueError("No measurable solids. " + " ".join(notes))
    if len(metrics) > 1:
        notes.append("Independent bodies are summed. Overlapping volumes count separately.")
    if density != density_for(doc):
        notes.append("Trial density. The Part material is unchanged.")
    elif doc.material is None:
        notes.append(f"No material assigned. Using a provisional density of {density:g} kg/m³.")
    volumes = np.array([m["volume"] for m in metrics])
    c = np.average([m["centroid"] for m in metrics], weights=volumes, axis=0)
    tensor = np.zeros((3, 3))
    for m in metrics:
        d = m["centroid"]-c
        if "inertia" not in m:
            raise ValueError("The inertia matrix is unavailable. Rebuild the native module.")
        tensor += np.asarray(m["inertia"])+m["volume"]*(np.eye(3)*(d@d)-np.outer(d, d))
    with np.errstate(over="ignore", invalid="ignore"):
        tensor *= density*1e-9
        mass = float(volumes.sum() * (density*1e-9))
    if not np.isfinite(tensor).all() or not 0 < mass < math.inf:
        raise ValueError("Density is outside the supported range for this shape.")
    return dict(anchor=c.tolist(), centroid=c.tolist(), volume=float(volumes.sum()),
                area=sum(m["area"] for m in metrics), density=density,
                mass=mass, inertia=tensor.tolist(),
                principal=np.linalg.eigvalsh(tensor).tolist(), notes=notes, bodies=included)


def _planar(g):
    return g["kind"] == "plane" or g["kind"] == "surface" and "normal" in g


def _angle_direction(g, p, intersects):
    if _planar(g):
        return unit(g["normal"] if "normal" in g else g["direction"])
    if g["kind"] in ("axis", "ray"):
        return unit(g["direction"])
    if g["kind"] == "line":
        return unit(np.subtract(g["points"][-1], g["points"][0]))
    if intersects and g["kind"] in ROUNDS:
        return unit(np.cross(g["normal"], np.subtract(p, g["center"])))


def _between(a, b, pair, approx, supplement):
    x, y = np.asarray(pair, float)
    if not np.isfinite([x, y]).all() or np.max(np.abs([x, y])) > 1e12:
        raise ValueError("No finite distance is available.")
    distance = math.dist(x, y)
    result = dict(anchor=((x+y)*.5).tolist(), distance=distance, delta=(y-x).tolist(),
                  points=[x.tolist(), y.tolist()], approx=approx)
    u = _angle_direction(a, x, distance < 1e-6)
    v = _angle_direction(b, y, distance < 1e-6)
    if u is not None and v is not None:
        if _planar(a) != _planar(b):
            # A plane's angle to a line is measured to the line's projection.
            if _planar(b):
                u, v = v, u
            projection = v-u*(u@v)
            u = unit(projection) if np.linalg.norm(projection) > 1e-9 else unit(np.cross(v, np.eye(3)[abs(v).argmin()]))
        if u@v < 0:
            v = -v
        angle = math.degrees(math.acos(np.clip(u@v, -1., 1.)))
        if supplement:
            angle, v = 180. - angle, -v
        result.update(angle=angle, first=u.tolist(), second=v.tolist())
    return result


def _request(g):
    if "native" in g:
        return g["native"]
    return {k: v for k, v in g.items() if k != "polyline"}


class MeasureBatch:
    """Resolve all linked measurements against one successful final BRep build."""

    def __init__(self, doc, records, geometries=None):
        self.geometries = geometries or {}
        self.doc = doc
        self.records = records
        self.pending = {}
        self.results = {}
        self.queries = []

    def __call__(self, raw):
        self.prepare(dict(assemble_snapshot(raw), geometries=self.geometries))
        return self.queries

    def prepare(self, snapshot):
        for m in self.records:
            mid = m["id"]
            try:
                kind = m["kind"]
                if kind == "inertia":
                    self.results[mid] = inertia(self.doc, snapshot, m["targets"])
                elif kind == "item":
                    g = resolve(self.doc, snapshot, m["targets"][0], m["modes"][0], False)[0]
                    self.results[mid] = _item(g, m["exact"])
                else:
                    choices = [resolve(self.doc, snapshot, t, mode)
                               for t, mode in zip(m["targets"], m["modes"])]
                    pairs = []
                    for a, b in product(*choices):
                        pair = analytic(a, b)
                        if (pair is None and ("native" in a or "native" in b)
                                and not any("native" not in g and ("face_mesh" in g or g["kind"] == "curve")
                                            for g in (a, b))):
                            pair = len(self.queries)
                            self.queries.append([_request(a), _request(b)])
                        pairs.append((a, b, pair))
                    self.pending[mid] = m, pairs
            except (ValueError, ArithmeticError, TypeError, IndexError, KeyError, StopIteration) as exc:
                self.results[mid] = str(exc) or MISSING

    def finish(self, answers=()):
        for mid, (m, pairs) in self.pending.items():
            try:
                candidates = []
                approx = False
                for a, b, solution in pairs:
                    if isinstance(solution, int):
                        solution = answers[solution] if solution < len(answers) else None
                    approx |= solution is None or a.get("sampled", False) or b.get("sampled", False)
                    if approx and (m["exact"] or m.get("result") and not m["result"].get("approx")):
                        raise ValueError("Exact distance unavailable. Try Exact else approximate.")
                    if solution is None:
                        solution = approximate(a, b)
                    candidates.append((math.dist(*solution), a, b, solution))
                _, a, b, solution = min(candidates, key=lambda entry: entry[0])
                self.results[mid] = _between(a, b, solution, approx, m["supplement"])
            except (ValueError, ArithmeticError, TypeError, IndexError, KeyError) as exc:
                self.results[mid] = str(exc) or MISSING
        return self.results


def update_measures(doc, snapshot):
    for record in doc.measures:
        result = snapshot.get("measure_results", {}).get(record["id"])
        if record["fixed"] or result is None:
            continue
        if isinstance(result, str):
            record["error"] = result
        elif record["result"] and result.get("approx") and not record["result"].get("approx"):
            record["error"] = "An exact measurement is no longer available."
        else:
            record.update(result=deepcopy(result), error="")


def direct(doc, snapshot, record):
    """Fast path for properties and analytic pairs. None requests a worker BRep query."""
    if _unprojected(record):
        return None
    batch = MeasureBatch(doc, [record])
    batch.prepare(snapshot)
    if batch.queries or any(pair is None for _, pairs in batch.pending.values() for _, _, pair in pairs):
        return None
    answer = batch.finish()[record["id"]]
    if isinstance(answer, str):
        raise ValueError(answer)
    return answer


def _unprojected(record):
    return [t for t, mode in zip(record["targets"], record["modes"])
            if mode == "pick" and t["kind"] in ("face", "edge") and "projected" not in t]


def measure_query(doc, query, *, snapshot=None, context=None):
    """Project picks and compute distances on the exact same BRep generation."""
    if context is None:
        from . import _watcad_native
        from .document import evaluate
        context = _watcad_native.MeasureContext()
        snapshot = evaluate(doc, measure_context=context)
    # Projected hits belong only to this request, never to saved targets.
    query = deepcopy(query)
    picks = _unprojected(query)
    if picks:
        projections = [[geometry(doc, snapshot, t)["native"], dict(kind="point", point=t["hit"])]
                       for t in picks]
        for target, pair in zip(picks, context.solve_pairs(projections), strict=True):
            target["projected"] = pair is not None
            if pair is not None:
                target["hit"] = pair[0]
    batch = MeasureBatch(doc, [query])
    batch.prepare(snapshot)
    answers = context.solve_pairs(batch.queries) if batch.queries else ()
    return batch.finish(answers)[query["id"]]
