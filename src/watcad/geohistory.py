"""Associative wireframe and sheet history. Groups organize, steps compute."""
import numpy as np

from .references import PLANES, fixed_frame

CURVES = ("Line", "Circle", "Arc", "Spline")
SURFACES = ("Extrude", "Revolve", "Fill", "Extract")
KINDS = ("Point", "Plane", *CURVES, *SURFACES)


def references(params):
    """Yield dependency keys from scalar, ordered and inline point parameters."""
    if isinstance(params, (list, tuple)):
        for item in params:
            yield from references(item)
    elif isinstance(params, dict):
        if "key" in params and params.get("kind") in ("face", "point", "edge"):
            for fid, role in params["key"][1]:
                yield "feature", fid
        for k, value in params.items():
            if k in ("geometry", "sketch", "plane", "global") and isinstance(value, (str, int)):
                yield k, value
            else:
                yield from references(value)


def descendants(document, group_id):
    todo = [group_id]
    seen = set()
    while todo:
        gid = todo.pop()
        if gid in seen:
            raise ValueError("A ShapeSet cannot contain itself.")
        seen.add(gid)
        yield "group", gid
        todo.extend(g["id"] for g in document.geometry_groups if g["parent_id"] == gid)
        for item in document.geometry_features:
            if item["group_id"] == gid:
                yield "geometry", item["id"]


def ancestors(document, kind, identifier):
    if kind == "geometry":
        identifier = document.geometry(identifier)["group_id"]
    seen = set()
    while identifier is not None:
        if identifier in seen:
            raise ValueError("ShapeSets cannot form a cycle.")
        seen.add(identifier)
        yield identifier
        identifier = document.group(identifier)["parent_id"]


def group_body(doc, kind, identifier):
    """Only a ShapeSet directly under a Body stores the Body ID. Zero is PartBody."""
    for gid in ancestors(doc, kind, identifier):
        group = doc.group(gid)
        if group["parent_id"] is None:
            return group.get("body_id")
    return None


def group_roots(doc, ids):
    """Reduce ordered selections to independent ShapeSet roots without flattening children."""
    selected = dict.fromkeys(ids)
    groups = {g["id"]: g for g in doc.geometry_groups}
    if any(type(i) is not int or i not in groups for i in selected):
        raise ValueError("Select an existing ShapeSet.")
    return [i for i in selected if not any(p in selected for p in ancestors(doc, "group", groups[i]["parent_id"]))]


def check_destination(doc, parent_id, body_id):
    if parent_id is not None:
        if body_id is not None:
            raise ValueError("A ShapeSet can have only one parent.")
        if type(parent_id) is not int or not any(g["id"] == parent_id for g in doc.geometry_groups):
            raise ValueError("Select an existing parent ShapeSet.")
    elif body_id is not None and (type(body_id) is not int or not any(
            b["id"] == body_id and "pending" not in b for b in doc.bodies)):
        raise ValueError("Select an existing Body with no unresolved references.")


def validate(doc):
    groups = {g["id"] for g in doc.geometry_groups}
    if len({g["name"] for g in doc.geometry_groups}) != len(doc.geometry_groups):
        raise ValueError("Choose a unique name for each ShapeSet.")
    if doc.active_geometry_group_id not in groups and (groups or doc.active_geometry_group_id is not None):
        raise ValueError("Select an existing work ShapeSet.")
    for g in doc.geometry_groups:
        check_destination(doc, g["parent_id"], g.get("body_id"))
    roots = [g for g in doc.geometry_groups if g["parent_id"] is None]
    found = {i for g in roots for kind, i in descendants(doc, g["id"]) if kind == "group"}
    if groups != found:
        raise ValueError("ShapeSets cannot form a cycle.")
    ranks = doc.ranks()
    known = {("feature", f["id"]) for f in doc.features}
    known.update(("sketch", s["id"]) for s in doc.sketches)
    known.update(("plane", p) for p in PLANES)
    known.update(("global", a) for a in "XYZ")
    known.update(("geometry", g["id"]) for g in doc.geometry_features)
    for item in doc.geometry_features:
        if item["kind"] not in KINDS or item["group_id"] not in groups:
            raise ValueError("Unknown geometry type or ShapeSet.")
        for key in references(item["params"]):
            if key not in known or (key[0] not in ("plane", "global") and
                                    (type(key[1]) is not int or ranks[key[1]] >= ranks[item["id"]])):
                raise ValueError(f'{item["name"]}: Missing reference or dependency cycle. Choose an earlier element.')
    for item in (*doc.sketches, *doc.features):
        for field in ("support", "direction_ref", "axis_ref"):
            ref = item.get(field) or {}
            if "geometry" in ref and (("geometry", ref["geometry"]) not in known
                                      or ranks[ref["geometry"]] >= ranks[item["id"]]):
                raise ValueError(f'{item["name"]}: Choose earlier geometry for the {field}.')


def plane_frame(values, ref):
    g = values.get(ref["geometry"], {})
    if g.get("kind") not in ("Plane", *SURFACES) or not g.get("frame"):
        raise ValueError("Select an existing plane or a planar surface.")
    return fixed_frame({"isolated": g["frame"]})


def axis(values, ref, linear):
    g = values.get(ref["geometry"], {})
    if g.get("kind") == "Line":
        origin, end = np.asarray(g["points"], float)[[0, -1]]
        direction = end - origin
    elif linear:
        frame = plane_frame(values, ref)
        origin, direction = np.asarray(frame["o"]), np.cross(frame["u"], frame["v"])
    else:
        raise ValueError("Select a straight line for the rotation axis.")
    return dict(kind="isolated", o=origin.tolist(), d=(direction / np.linalg.norm(direction)).tolist())


def projection(g):
    kind = g["kind"]
    if kind == "Point":
        return dict(kind="point", points=[g["point"]])
    if kind == "Line":
        return dict(kind="line", points=[g["points"][0], g["points"][-1]])
    if kind in ("Circle", "Arc"):
        f, p = g["frame"], g["points"]
        return dict(kind=kind.lower(), points=[p[0], p[len(p)//2], p[-1]], center=f["o"],
                    radius=g["radius"], normal=np.cross(f["u"], f["v"]).tolist())
    raise ValueError("Choose a point, line, circle or arc to project.")


def _resolve_step(item, values, context, located):
    """Use the same reference resolution and validation for incremental and full builds."""
    from .construction import locate_inputs, resolve
    try:
        if locate_inputs(item, values, context):
            located[item["id"]] = item["params"]
        result = resolve(item, values, context)
        for key in ("point", "points", "area", "length"):
            if key in result and not np.isfinite(result[key]).all():
                raise ValueError("Non-finite geometry.")
        values[item["id"]] = result
    except (KeyError, StopIteration, TypeError, IndexError, ArithmeticError, ValueError, RuntimeError) as exc:
        raise ValueError(f'{item["name"]}: {exc or "Check the selected elements."}') from exc


def appended_line(doc, snapshot, item):
    """Extend a confirmed snapshot by one terminal Point-Point line, without mutating Undo."""
    if item["kind"] != "Line" or item["params"].get("method") != "two_points":
        return None
    steps = doc.step_ids()
    if (steps[-1] != item["id"] or snapshot.get("ranks") != {i: j for j, i in enumerate(steps[:-1])}
            or set(snapshot["bodies"]) != {b["id"] for b in doc.bodies}):
        return None
    validate(doc)
    values = snapshot.get("geometries", {}).copy()
    _resolve_step(item, values, snapshot, {})
    result = dict(snapshot, geometries=values, ranks=doc.ranks())
    # The previous worker generation has no entry for this line. A subsequent
    # exact query must never identify this revision as the previous one.
    result.pop("_measure_token", None)
    if diagnostics := result.get("rebuild_diagnostics"):
        from .dependencies import DependencyGraph
        graph = DependencyGraph(doc)
        result["rebuild_diagnostics"] = {i: d.with_dependents(graph) for i, d in diagnostics.items()}
    return result


def replay(doc, export_bodies=(), measure_context=None):
    """Evaluate at each consuming step. Only solid/sketch inputs need a native prefix."""
    from .document import _evaluate_native
    from .external import resolve as project, validate_sources
    validate(doc)
    draft = doc.clone()
    values, solved, located = {}, {}, {}
    geometry = {g["id"]: g for g in draft.geometry_features}
    sketches = {s["id"]: s for s in draft.sketches}
    features = {f["id"]: f for f in draft.features}
    owners = {fid: f.get("body_id", 0) for fid, f in features.items()}
    ranks = doc.ranks()
    prefix = snapshot = None
    # After the last model step the final BRep is already the exact support
    # for a trailing line. Linked measures need the finished curves first.
    last_model = max((ranks[i] for i in features.keys() | sketches.keys()), default=-1)
    linked_measures = any(not m["fixed"] for m in doc.measures)
    for ident in doc.step_ids():
        if ident in features:
            f = features[ident]
            for field in ("direction_ref", "axis_ref"):
                ref = f.get(field)
                if ref and ref.get("kind") == "geometry":
                    f[field] = axis(values, ref, field == "direction_ref")
            prefix = None
            continue
        if ident in sketches:
            sketch = sketches[ident]
            if "geometry" in sketch["support"]:
                sketch["support"] = {"isolated": plane_frame(values, sketch["support"])}
            if sketch.get("external_refs"):
                validate_sources(sketch, owners, ranks)
                if prefix is None:
                    prefix = _evaluate_native(draft.before_sketch(ident))
                solved[ident] = project(sketch, dict(prefix, geometries=values))
                sketch.update(solved[ident])
            prefix = None
            continue
        item = geometry[ident]
        params = item["params"]
        sources = set(references(params))
        if any(kind in ("feature", "sketch") for kind, _ in sources):
            exports = {owners[i] for kind, i in sources if kind == "feature"
                       and (item["kind"] in ("Extract", "Spline") or "surface" in params)}
            if (prefix is None and ranks[ident] > last_model and not exports and not linked_measures):
                prefix = snapshot = _evaluate_native(draft, export_bodies, measure_context)
            elif prefix is None or not exports.issubset(prefix.get("exports", {})):
                prefix = _evaluate_native(draft.before_feature(ident), exports)
        _resolve_step(item, values, dict(prefix or {}, sketches=sketches), located)
    # Keep transient kernel inputs and native solid exports out of the GUI.
    for value in values.values():
        value.pop("spec", None)
    if snapshot is None:
        snapshot = _evaluate_native(draft, export_bodies, measure_context, geometries=values)
    snapshot.update(geometries=values, resolved_sketches=solved, located_inputs=located)
    return snapshot
