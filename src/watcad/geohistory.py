"""Associative wireframe and sheet history. Groups organize, steps compute."""
from copy import deepcopy
from dataclasses import replace

import numpy as np

from .references import DIST_TOL, PLANES, fixed_frame

CURVES = ("Line", "Circle", "Arc", "Spline")
SURFACES = ("Extrude", "Revolve", "Fill", "Extract", "Sheet")
OPERATIONS = ("Projection", "Intersection", "Boundary", "Join", "Split", "Trim")
KINDS = ("Point", "Plane", *CURVES, "Extrude", "Revolve", "Fill", "Extract", *OPERATIONS)


def references(params):
    """Yield dependency keys from scalar, ordered and inline point parameters."""
    if isinstance(params, (list, tuple)):
        for item in params:
            yield from references(item)
    elif isinstance(params, dict):
        if "solid" in params:
            yield "body", params["solid"]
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
    known.update(("body", b["id"]) for b in doc.bodies)
    known.update(("geometry", g["id"]) for g in doc.geometry_features)
    first_solid = {}
    for f in doc.features:
        body = f.get("body_id", 0)
        first_solid[body] = min(first_solid.get(body, len(ranks)), ranks[f["id"]])
    for item in doc.geometry_features:
        if item["kind"] not in KINDS or item["group_id"] not in groups:
            raise ValueError("Unknown geometry type or ShapeSet.")
        for key in references(item["params"]):
            if key[0] == "body" and (type(key[1]) is not int or
                                     first_solid.get(key[1], len(ranks)) >= ranks[item["id"]]):
                raise ValueError(f'{item["name"]}: Select a Body containing an earlier solid.')
            if key not in known or (key[0] not in ("plane", "global", "body") and
                                    (type(key[1]) is not int or ranks[key[1]] >= ranks[item["id"]])):
                raise ValueError(f'{item["name"]}: Missing reference or dependency cycle. Choose an earlier element.')
    from .limits import planes
    for item in (*doc.sketches, *doc.features):
        for side, ref in planes(item):
            if "geometry" in ref and (("geometry", ref["geometry"]) not in known
                                      or ranks[ref["geometry"]] >= ranks[item["id"]]):
                raise ValueError(f'{item["name"]}: {side.title()} Limit requires an earlier plane.')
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


def axis(values, ref, linear, *, pattern=False):
    g = values.get(ref["geometry"], {})
    if g.get("kind") == "Line":
        origin, end = np.asarray(g["points"], float)[[0, -1]]
        direction = end - origin
    elif pattern and g.get("kind") in ("Circle", "Arc"):
        frame = g["frame"]
        origin, direction = np.asarray(frame["o"]), np.cross(frame["u"], frame["v"])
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


def sheet_signature(g, ref):
    """Guard a local patch/edge index against re-numbering after a topology edit.

    Record the surface topology and which bounds the selection lies on. These
    tests tolerate translations and changes of size without comparing raw XYZ.
    """
    faces, edges = g["faces"], g["edge_items"]
    xyz = np.asarray(g["mesh"]["points"])
    lo, hi = xyz.min(0), xyz.max(0)
    if "edge" in ref:
        edge = edges[ref["edge"]]
        if not edge:
            raise ValueError("Select a non-seam edge.")
        kind = edge["kind"]
        points = np.asarray(edge["points"])[[0, -1]]
    else:
        face = faces[ref["face"]]
        kind = face["kind"]
        points = np.array([face["centroid"]]) if "centroid" in face else np.empty((0, 3))
    sides = np.where(abs(points-lo) <= DIST_TOL, 1, 0) + np.where(abs(points-hi) <= DIST_TOL, 2, 0)
    return f"{len(faces)}/{len(edges)}/{kind}/" + "".join(map(str, sides.flat))


def sheet_refs(params):
    if isinstance(params, (list, tuple)):
        for value in params:
            yield from sheet_refs(value)
    elif isinstance(params, dict):
        if "geometry" in params and ("face" in params or "edge" in params):
            yield params
        else:
            for value in params.values():
                yield from sheet_refs(value)


def bind_sheet_refs(doc, snapshot):
    """Stamp newly selected references on the private committed copy only."""
    values = snapshot.get("geometries", {})
    for item in doc.geometry_features:
        for ref in sheet_refs(item["params"]):
            if "signature" not in ref and ("edge" in ref or item["kind"] in (*OPERATIONS, "Extract")):
                ref["signature"] = sheet_signature(values[ref["geometry"]], ref)
    for measure in doc.measures:
        if measure["fixed"] or measure["error"]:
            continue
        for t in measure["targets"]:
            if t["kind"] == "geometry" and ("face" in t or "edge" in t) and "signature" not in t:
                t["signature"] = sheet_signature(values[t["id"]], t)


def _resolve_step(item, values, context, located):
    """Use the same reference resolution and validation for incremental and full builds."""
    from .construction import locate_inputs, resolve
    try:
        for ref in sheet_refs(item["params"]):
            if "signature" in ref:
                try:
                    valid = ref["signature"] == sheet_signature(values[ref["geometry"]], ref)
                except (KeyError, IndexError):
                    valid = False
                if not valid:
                    raise ValueError("The surface topology changed. Replace the face or edge reference.")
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
    result = _extended_snapshot(doc, snapshot, values)
    # Keep a handle to the unchanged solid for later ShapeSet operations.
    # It is not the measurement generation for this newly drawn line.
    if token := result.pop("_measure_token", None):
        result["_solid_token"] = token
    return result


def _extended_snapshot(doc, snapshot, values):
    result = dict(snapshot, geometries=values, ranks=doc.ranks())
    if diagnostics := result.get("rebuild_diagnostics"):
        from .dependencies import DependencyGraph
        graph = DependencyGraph(doc)
        result["rebuild_diagnostics"] = {i: d.with_dependents(graph) for i, d in diagnostics.items()}
    return result


def _changed_geometry(doc, previous, snapshot):
    """Find the new or edited shapes whose solid input is the final BRep.

    A ShapeSet can be reorganized independently of history. Only compare the
    modeling order and actual inputs. Never evaluate a step against a later
    solid or skip a downstream sketch that might consume an edited shape.
    """
    order, old_order = doc.step_ids(), previous.step_ids()
    if (order[:len(old_order)] != old_order or doc.bodies != previous.bodies
            or doc.solids != previous.solids):
        return None
    geometry = {g["id"]: g for g in doc.geometry_features}
    if not order or order[-1] not in geometry:
        return None
    # The GUI commits solved positions, sheet signatures and support hints.
    # Compare against that canonical revision as well as the worker input.
    base = previous
    if (doc.features != base.features or doc.sketches != base.sketches
            or any(geometry.get(g["id"], {}).get("params") != g["params"] for g in base.geometry_features)):
        from .document import _resolved_document
        base = _resolved_document(previous, snapshot)
    if doc.features != base.features or doc.sketches != base.sketches:
        return None
    old = {g["id"]: g for g in base.geometry_features}
    if not old.keys() <= geometry.keys():
        return None

    changed = set()
    for i in order:
        if i not in geometry:
            if changed:
                return None
            continue
        item = geometry[i]
        if i in old and item["kind"] != old[i]["kind"]:
            return None
        if (i not in old or item["params"] != old[i]["params"]
                or any(k == "geometry" and ref in changed for k, ref in references(item["params"]))):
            changed.add(i)
    return [geometry[i] for i in order if i in changed]


def extend_geometry(doc, previous, snapshot, exact, context, supports):
    """Recompute only affected ShapeSet elements, in dependency order."""
    from .shapeops import display_results

    changed = _changed_geometry(doc, previous, snapshot)
    if changed is None:
        return None
    validate(doc)
    sketches = {s["id"]: s for s in doc.sketches}
    for sid, solved in snapshot.get("resolved_sketches", {}).items():
        sketches[sid] = dict(sketches[sid], **solved)
    inputs = dict(snapshot, sketches=sketches, exports=supports)
    values = exact.copy()
    located = snapshot.get("located_inputs", {}).copy()
    for item in changed:
        # Click localization changes parameters in-place. Keep the draft and
        # prior Undo generations intact, including on a failed preview.
        located.pop(item["id"], None)
        _resolve_step(deepcopy(item), values, inputs, located)
    visible = snapshot.get("geometries", {}).copy()
    visible.update(display_results({item["id"]: values[item["id"]] for item in changed}))
    result = _extended_snapshot(doc, snapshot, visible)
    result["located_inputs"] = located

    # Kept measures can change without a new solid generation. Re-evaluate
    # linked values against the same exact bodies when their inputs change.
    if doc.measures != previous.measures or any(g["id"] in exact for g in changed):
        _refresh_measures(doc, result, context)
    return result, values


def _refresh_measures(doc, snapshot, context):
    """Resolve linked measures once both the solid and its derived shapes are ready."""
    from .measurement import MeasureBatch
    batch = MeasureBatch(doc, [m for m in doc.measures if not m["fixed"]])
    batch.prepare(snapshot)
    snapshot["measure_results"] = batch.finish(context.solve_pairs(batch.queries) if batch.queries else ())


def replay(doc, export_bodies=(), measure_context=None, exact_geometry=None):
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
    # for all trailing geometry. Linked measures need the finished curves first.
    last_model = max((ranks[i] for i in features.keys() | sketches.keys()), default=-1)
    linked_measures = any(not m["fixed"] for m in doc.measures)
    for ident in doc.step_ids():
        if ident in features:
            f = features[ident]
            from .limits import planes, set_plane
            for side, ref in planes(f):
                if "geometry" in ref:
                    try:
                        set_plane(f, side, {"isolated": plane_frame(values, ref)})
                    except ValueError as error:
                        raise ValueError(f'{f["name"]}: {side.title()} Limit: {error}') from error
            for field in ("direction_ref", "axis_ref"):
                ref = f.get(field)
                if ref and ref.get("kind") == "geometry":
                    f[field] = axis(values, ref, field == "direction_ref", pattern=f["kind"] == "CircularPattern")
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
        if any(kind in ("feature", "sketch", "body") for kind, _ in sources):
            exports = {owners[i] for kind, i in sources if kind == "feature"
                       and (item["kind"] in ("Extract", "Spline", *OPERATIONS) or "surface" in params)}
            exports.update(i for kind, i in sources if kind == "body")
            if prefix is None and ranks[ident] > last_model:
                # A final solid also supplies all subsequent wire/sheet consumers.
                tail = {ref for g in geometry.values() if ranks[g["id"]] >= ranks[ident]
                        and (g["kind"] in ("Extract", "Spline", *OPERATIONS) or "surface" in g["params"])
                        for ref in references(g["params"])}
                exports.update(owners[i] for kind, i in tail if kind == "feature")
                exports.update(i for kind, i in tail if kind == "body")
                if linked_measures and measure_context is None:
                    from . import _watcad_native
                    measure_context = _watcad_native.MeasureContext()
                # Keep the BRep for exact distance queries instead of building it
                # a second time when a measure refers to a trailing shape.
                model = replace(draft, measures=[]) if linked_measures else draft
                prefix = snapshot = _evaluate_native(model, set(export_bodies) | exports, measure_context)
            elif prefix is None or not exports.issubset(prefix.get("exports", {})):
                prefix = _evaluate_native(draft.before_feature(ident), exports)
        _resolve_step(item, values, dict(prefix or {}, sketches=sketches), located)
    # Keep transient kernel inputs and native solid exports out of the GUI.
    from .shapeops import display_results
    if exact_geometry is not None:
        exact_geometry.update(values)
    values = display_results(values)
    if snapshot is None:
        snapshot = _evaluate_native(draft, export_bodies, measure_context, geometries=values)
    else:
        snapshot["exports"] = {i: x for i, x in snapshot.get("exports", {}).items() if i in export_bodies}
        if linked_measures:
            snapshot["geometries"] = values
            _refresh_measures(draft, snapshot, measure_context)
    snapshot.update(geometries=values, resolved_sketches=solved, located_inputs=located)
    return snapshot
