"""Allowlisted construction commands shared by the console and Model mode."""
import re

from .geometrydefs import METHODS, parameters as _fields
from .references import PLANES


CREATE = {
    "point3d": "Point", "plane": "Plane", "line3d": "Line", "circle3d": "Circle",
    "arc3d": "Arc", "spline3d": "Spline", "extrude_surface": "Extrude",
    "revolve_surface": "Revolve", "fill_surface": "Fill", "extract_surface": "Extract",
    "plane3d": "Plane", "projection": "Projection", "intersection": "Intersection",
    "boundary": "Boundary", "extract": "Extract", "join": "Join", "split": "Split", "trim3d": "Trim",
}
_REQUIRED = {
    "projection": ("projected", "support"), "intersection": ("first", "second"),
    "boundary": ("source",), "extract": ("elements",), "join": ("elements",),
    "split": ("target", "cutter"), "trim3d": ("target", "cutter"),
}
ASSIGNABLE = {*CREATE, "new_group"}
EXAMPLE = """group = new_group("Construction")
use_group(group)
p1 = point3d(0, 0, 0)
p2 = point3d(100, 0, 0)
p3 = point3d(0, 50, 30)
support = plane(method="three_points", points=[p1, p2, p3])
curve = spline3d(points=[p1, p2, p3])
surface = extrude_surface(profile=curve, direction="Z", length=30)"""


def commands(cmd):
    entries = {
        "new_group": cmd("name parent alias", "Create and activate a ShapeSet. Parent is a Body (b0 for PartBody), "
                         "a ShapeSet (tID) or None for the Part root.",
                         name=None, parent=None, alias=None),
        "use_group": cmd("group", "Activate a ShapeSet by tID or alias. The work Body stays the same."),
        "set_geometry": cmd("target field value", "Change a numeric 3D parameter, e.g. set_geometry('g2','offset',5)."),
    }
    descriptions = {
        "Spline": "Three or more ordered points. Tangents use a direction and optional signed strength.",
        "Extrude": "Uncapped sheet. Enter positive length and a direction such as 'Z'.",
        "Revolve": "Revolve around a line or X/Y/Z. Angle defaults to 360.",
        "Fill": "Closed planar loop(s), including holes.",
        "Extract": "Select points, edges or faces of one type. Face propagation: none or tangent.",
        "Projection": "Project points or curves onto a plane or surface. Omit direction for normal projection.",
        "Intersection": "Intersect curves, surfaces or planes. Use a Body ID and plane for a section.",
        "Boundary": "Modes: all, outer, inner, complete, point, tangent, none. Use an edge for none.",
        "Join": "Join curves or sheets. Default tolerance 0.001 mm, connectivity and manifold checked.",
        "Split": "Cut a curve or sheet only. other=True reverses the retained side, both=True keeps both.",
        "Trim": "Mutually trim two curves or two sheets. other and other2 reverse the retained sides.",
    }
    for name, kind in CREATE.items():
        if name == "extract_surface":
            # Keep the original positional arguments for programs stored in .watPart files.
            keys, defaults = ["surface", "face"], {}
            summary = "Selected face or a surface and zero-based face number."
        elif kind in METHODS:
            methods = METHODS[kind]
            first = next(iter(methods))
            keys = list(dict.fromkeys(key for m in methods for key in _fields(kind, m)))
            keys.insert(3 if kind == "Point" else 0, "method")
            summary = "Methods: " + ", ".join(m + "(" + fields + ")" for m, (_, fields) in methods.items())
            if name == "plane3d":
                summary = "Alias of plane."
            defaults = {"method": first}
        else:
            keys = _fields(kind, None)
            if name == "extract":
                keys = [k for k in keys if k not in ("surface", "face")]
            summary = descriptions[kind]
            defaults = {}
        optional = {k: None for k in (*keys, "alias") if k not in _REQUIRED.get(name, ())}
        entries[name] = cmd(" ".join([*keys, "alias"]), summary, **(optional | defaults))
    return entries


_POINT = {"origin", "center", "point"}
_VECTOR = {"direction", "start_tangent", "end_tangent"}
_REF = {"plane", "surface", "line", "axis", "curve", "upto", "support", "source",
        "first", "second", "target", "cutter"}
_LIST = {"planes", "points", "lines", "profile", "elements", "projected"}
_FLAG = {"reverse", "project", "closed", "symmetric", "nearest", "connectivity", "manifold",
         "tangency", "keep_inputs", "other", "other2", "both"}
_CHOICES = {"mode": ("all", "outer", "inner", "complete", "point", "tangent", "none"),
            "propagation": ("none", "tangent")}
DRIVING_FIELDS = {"a", "b", "c", "d", "h", "u", "v", "x", "y", "z", "angle", "start", "end", "offset",
                  "length", "ratio", "distance", "radius", "start_strength", "end_strength", "tolerance"}


def _xyz(value):
    return isinstance(value, tuple) and len(value) == 3 and all(type(x) in (int, float) for x in value)


def check(name, args):
    alias = args.get("alias")
    if alias is not None and (not isinstance(alias, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", alias)
                              or alias in (*PLANES, "X", "Y", "Z", "part", "top", "active", "top_outer")
                              or re.fullmatch(r"[sbkfmgte]\d+", alias)):
        raise ValueError("Use a distinct geometry alias, for example p1 or base_plane.")
    if name == "new_group":
        if any(v is not None and not isinstance(v, str) for v in args.values()):
            raise ValueError("Use a ShapeSet name and optional parent reference.")
        return
    if name == "use_group":
        if not isinstance(args["group"], str):
            raise ValueError("Choose a ShapeSet.")
        return
    if name == "set_geometry":
        if (not isinstance(args["target"], str) or args["field"] not in DRIVING_FIELDS
                or type(args["value"]) not in (int, float)):
            raise ValueError("Specify an element, numeric field name and value.")
        return
    kind, method = CREATE[name], args.get("method")
    allowed = _fields(kind, method)
    for key in _REQUIRED.get(name, ()):
        if args[key] is None:
            raise ValueError(f"Choose the {key} reference.")
    for key, value in args.items():
        if value is None or key in ("method", "alias"):
            continue
        if key not in allowed:
            raise ValueError(f"{key} is not used by this creation method.")
        if key in _LIST:
            if key in ("profile", "elements", "projected") and isinstance(value, str):
                value = args[key] = (value,)
            if not isinstance(value, tuple) or not all(
                    isinstance(x, str) or key == "points" and _xyz(x) for x in value):
                raise ValueError(f"Use an ordered list of references for {key}.")
        elif key in _POINT | _VECTOR | _REF:
            if not isinstance(value, str) and not (key in _POINT | _VECTOR and _xyz(value)):
                raise ValueError(f"Choose a reference for {key}.")
        elif key in _FLAG:
            if type(value) is not bool:
                raise ValueError(f"{key} needs True or False.")
        elif key in _CHOICES:
            if value not in _CHOICES[key]:
                raise ValueError(f"Choose a valid {key}.")
        elif key == "selected":
            if (not isinstance(value, tuple) or not all(isinstance(v, str) for v in value)
                    or len(set(value)) != len(value)):
                raise ValueError("List the distinct result keys to retain.")
        elif key in ("keep", "remove"):
            if _xyz(value):
                value = args[key] = (value,)
            if not isinstance(value, tuple) or not all(map(_xyz, value)):
                raise ValueError(f"Use XYZ points inside the regions to {key}.")
        elif key in ("solution", "face"):
            if type(value) is not int or value < int(key == "solution"):
                raise ValueError(f"Choose a valid {key} number.")
        elif key not in DRIVING_FIELDS or type(value) not in (int, float):
            raise ValueError(f"Enter a number for {key}.")
    if args.get("ratio") is not None and args.get("distance") is not None:
        raise ValueError("Use a ratio or a distance along the curve.")
    if args.get("upto") is not None and args.get("end") is not None:
        raise ValueError("Use an end distance or a limiting reference.")
    if args.get("nearest") and args.get("selected"):
        raise ValueError("Choose the nearest solution or select specific results.")
    if sum(bool(args.get(k)) for k in ("keep", "remove", "both")) > 1:
        raise ValueError("Choose just one of keep, remove and both.")
    if args.get("tolerance") is not None and args["tolerance"] <= 0:
        raise ValueError("Use a positive merging distance.")


def reference(engine, value, *, allow_solid=False):
    if _xyz(value):
        return list(value)
    name, _, role = value.partition(".")
    if role and role not in ("center", "start", "end"):
        raise ValueError("Use a curve center, start or end.")
    if value in ("X", "Y", "Z"):
        return {"global": value}
    if value == "top":
        support = engine.support("top")
        return dict(kind="face", body=engine.body, key=["face", [[support["feature"], support["role"]]]])
    key = engine.object_key(name)
    kind, ident = key[:2]
    if kind == "body" and not role:
        if not allow_solid:
            raise ValueError("Use a Body for Intersection only. Select a face, curve or point instead.")
        return {"solid": ident}
    if kind in ("geometry", "sketch", "plane"):
        result = {kind: ident}
        if kind == "geometry":
            result.update(selected_subpart(engine, name))
            if "role" in result and role:
                raise ValueError("This selection already refers to an endpoint.")
        if role:
            result["role"] = role
        return result
    if kind == "element" and key[2][0] == "e":
        return dict(sketch=ident, entity=key[2][1])
    if kind in ("face", "edge", "point") and not role:
        from .scriptops import measurement_target
        return measurement_target(engine, name)
    raise ValueError(f"{value} is not a supported construction reference.")


def subpart(side):
    """Decode the captured viewport token without importing Qt in the worker."""
    if not side:
        return {}
    if side[0] not in ("component", "edge", "face") or len(side) not in (2, 3):
        raise ValueError("Choose a valid 3D component, edge or face.")
    result = {side[0]: side[1]}
    if len(side) == 3:
        if side[0] != "edge" or side[2] not in ("start", "end"):
            raise ValueError("Choose a valid 3D edge endpoint.")
        result["role"] = side[2]
    return result


def selected_subpart(engine, name):
    if re.fullmatch(r"s[1-9][0-9]*", name):
        return subpart(engine.selection[int(name[1:])-1][1])
    return {}


def _params(engine, kind, args):
    params = {}
    for field, value in args.items():
        if value is None or field == "alias":
            continue
        if field in _LIST:
            params[field] = [reference(engine, v) for v in value]
        elif field in ("keep", "remove"):
            params[field] = [list(xyz) for xyz in value]
        elif field == "selected":
            params[field] = list(value)
        elif field in _POINT | _VECTOR | _REF:
            params[field] = reference(engine, value, allow_solid=kind == "Intersection")
        else:
            params[field] = value
    if kind in ("Circle", "Arc") and "plane" in _fields(kind, args["method"]):
        params.setdefault("plane", {"plane": "XY"})
    if kind == "Plane" and "plane" in _fields(kind, args["method"]):
        params.setdefault("plane", {"plane": "XY"})
    if kind in ("Extrude", "Revolve", "Fill") and "profile" not in params:
        if not engine.current:
            raise ValueError("Choose a profile curve or start a sketch.")
        engine.solve(engine.current)
        params["profile"] = [{"sketch": engine.current["id"]}]
        engine.current = None
    return params


def _set(item, field, value):
    if type(item["params"].get(field)) not in (float, int):
        raise ValueError(f"{field} is not a driving numeric parameter of {item['name']}.")
    item["params"][field] = value


def command(engine, name, args):
    if engine.current and (name not in ("extrude_surface", "revolve_surface", "fill_surface") or args.get("profile")):
        raise ValueError("Finish the current sketch with a solid or surface first.")
    doc = engine.doc
    if name == "use_group":
        kind, ident, *_ = engine.object_key(args["group"])
        if kind != "group":
            raise ValueError("Choose a ShapeSet.")
        doc.active_geometry_group_id = ident
        engine.checks.append("Work ShapeSet · " + doc.group(doc.active_geometry_group_id)["name"])
        return
    if name == "new_group":
        kind, ident, *_ = engine.object_key(args["parent"] or "part")
        if kind == "body":
            item = doc.add_group(args["name"], body_id=ident)
        elif kind in ("part", "group"):
            item = doc.add_group(args["name"], parent_id=ident)
        else:
            raise ValueError("Choose the Part, a Body or a ShapeSet as parent.")
        category = "group"
        engine.checks.append(item["name"] + " created")
    else:
        category = "geometry"
        if name == "set_geometry":
            key = engine.object_key(args["target"])
            if key[0] != category:
                raise ValueError("Choose a 3D construction element.")
            item = doc.geometry(key[1])
            _set(item, args["field"], args["value"])
            engine.changed.add(f"g{item['id']}.{args['field']}")
        else:
            kind = CREATE[name]
            params = _params(engine, kind, args)
            consumer = doc.consumer(engine.body)
            item = doc.add_geometry(kind, before=consumer["id"] if consumer else None, **params)
    engine.bind(category, item, name)
    alias = args.get("alias")
    if alias:
        if alias in engine.aliases:
            raise ValueError(f"Alias {alias} is already used.")
        engine.aliases[alias] = (category, item["id"])
    engine.prefix = None


def _patch(original, old, new):
    """Handle nested XYZ arrays without replacing unchanged hand-edited coordinates."""
    if old == new:
        return original
    if type(old) in (int, float) and type(new) in (int, float) and type(original) in (int, float):
        return new
    if (isinstance(old, tuple) and isinstance(new, tuple) and isinstance(original, list)
            and len(old) == len(new) == len(original)):
        return [_patch(v, a, b) for v, a, b in zip(original, old, new)]
    raise ValueError("Rebuild only changes numeric dimensions. Keep the references and modes.")


def rebuild(engine, old, new, roles, edits):
    item = roles[new.name][0]
    if new.name == "set_geometry":
        if set(edits) != {"value"}:
            raise ValueError("Keep the original parameter in Rebuild.")
        _set(item, new.args["field"], edits["value"])
        edits = {new.args["field"]: edits["value"]}
    else:
        if item["kind"] != CREATE[new.name] or item["params"].get("method") != old.args.get("method"):
            raise ValueError("The original geometry definition is no longer available.")
        for key, value in edits.items():
            if key not in DRIVING_FIELDS | _POINT | _VECTOR | {"points"}:
                raise ValueError("Rebuild only changes numeric dimensions.")
            params = item["params"]
            params[key] = _patch(params.get(key), old.args[key], value)
    for key in edits:
        engine.changed.add(f"g{item['id']}.{key}")
