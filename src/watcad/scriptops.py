"""Body-scoped references, local inspection and appearance for WATCAD Python."""
import re

import numpy as np

from . import measurement as mm
from .graphics import change, reset_targets
from .materials import density_for
from .references import PLANES


def register(engine, name, key):
    if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", name)
            or name in engine.aliases or name in (*PLANES, "part", "top", "top_outer", "active")
            or re.fullmatch("[a-z][0-9]+", name)):
        raise ValueError("Choose a unique alias such as 'bolt' or 'bore'.")
    engine.aliases[name] = key


def object_key(engine, name):
    if name in engine.aliases:
        return engine.aliases[name]
    if name == "part":
        return ("part", None)
    if name in PLANES:
        return "plane", name
    if name == "active":
        return "body", engine.body
    if re.fullmatch(r"s[1-9][0-9]*", name) and int(name[1:]) <= len(engine.selection):
        key, _, ref = engine.selection[int(name[1:])-1]
        if key:
            return ("element", key[1], tuple(ref)) if key[0] == "sketch" and ref else key
    m = re.fullmatch(r"([bkfmgt])([0-9]+)", name)
    if m:
        doc = engine.doc
        kind, table = {"b": ("body", doc.bodies), "k": ("sketch", doc.sketches),
                       "f": ("feature", doc.features), "m": ("measure", doc.measures),
                       "g": ("geometry", doc.geometry_features), "t": ("group", doc.geometry_groups)}[m[1]]
        if any(i["id"] == int(m[2]) for i in table):
            return kind, int(m[2])
    raise ValueError(f"Reference {name} is missing or no longer available.")


def find_element(engine, args):
    """Rank actual subshapes by world coordinate; never bind a mesh index."""
    snap = engine.geometry()
    kind, shape, position = (args[k] for k in ("kind", "shape", "position"))
    owner = engine.body_id(args["body"]) if args["body"] else engine.body
    directions = {"left": (0,-1), "right": (0,1), "front": (1,-1), "back": (1,1),
                  "bottom": (2,-1), "top": (2,1), None: (2,0)}
    if kind not in ("face", "edge", "point") or position not in directions:
        raise ValueError("Choose a face, edge or point and a valid search direction.")
    axis, sign = directions[position]
    matches = []
    for i, key in enumerate(snap["topology_keys"][kind]):
        if not key or key[1] != owner:
            continue
        try:
            g = mm.geometry(engine.doc, snap, mm.solid_target(snap, kind, i))
            if shape == "hole":
                if g["kind"] not in ("circle", "cylinder"):
                    continue
                from .scriptbolt import hole_info
                hole_info(snap, key)
            elif shape not in ("any", g["kind"]):
                continue
            point = next((g[n] for n in ("point", "centroid", "center", "origin") if n in g), None)
            if point is None and "points" in g:
                point = np.mean(g["points"], axis=0)
            if point is not None:
                matches.append((float(point[axis])*sign, key, point))
        except ValueError:
            continue
    if not matches:
        raise ValueError(f"No matching {shape} {kind} in b{owner}.")
    best = max(matches, key=lambda item: item[0])
    chosen = engine.overrides.get(args["alias"], best[1])
    point = next((pt for _, key, pt in matches if key == chosen), None)
    if point is None:
        raise ValueError("Choose an element of the same type on the original body.")
    register(engine, args["alias"], chosen)
    engine.candidates[args["alias"]] = [k for _, k, _ in matches]
    coords = ", ".join(f"{v:g}" for v in point)
    engine.checks.append(f"{args['alias']} · {kind} at ({coords}) mm · {len(matches)} candidate(s)")


def measurement_target(engine, ref):
    key = engine.object_key(ref)
    kind, ident = key[:2]
    if kind == "geometry":
        from .scriptgeometry import selected_subpart
        side = selected_subpart(engine, ref)
        return dict(kind=kind, id=ident, **side)
    if kind == "plane":
        return dict(kind=kind, name=ident)
    if kind == "element":
        return dict(kind="sketch", id=ident, ref=list(key[2]))
    if kind in ("face", "edge", "point"):
        return dict(kind=kind, body=ident, key=[key[2], [list(pair) for pair in key[3]]])
    raise ValueError("Select a face, edge, point, plane or individual sketch entity.")


def _inertia_targets(engine, names):
    if names == ("part",):
        return [dict(kind="part")]
    owners = [engine.body_id(ref) for ref in names]
    if len(owners) != len(set(owners)):
        raise ValueError("Choose each Body only once.")
    return [dict(kind="body", id=i) for i in owners]


_PAIR_MODES = ("any", "point", "edge", "surface", "center", "axis", "infinite")


def edit_measure(engine, a):
    kind, mid, *_ = engine.object_key(a["target"])
    if kind != "measure":
        raise ValueError("Choose a saved measurement.")
    record = engine.doc.measure(mid)
    changes = {k for k, v in a.items() if v is not None and k != "target"}
    if not changes:
        raise ValueError("Choose a measurement property to change.")
    if "visible" in changes:
        record["hidden"] = not a["visible"]
        engine.checks.append(f"{record['name']} · " + ("Shown" if a["visible"] else "Hidden"))
        changes.remove("visible")
    kind = record["kind"]
    if changes:
        if record["fixed"] and not a["targets"]:
            raise ValueError("Replace all targets to edit a fixed measurement.")
        if kind == "inertia" and changes != {"targets"}:
            raise ValueError("Choose Body targets for Measure Inertia.")
        if kind == "item" and changes - {"targets", "exact"}:
            raise ValueError("Only Measure Between accepts modes or a supplementary angle.")
        if a["targets"]:
            names = a["targets"]
            if kind == "inertia":
                record["targets"] = _inertia_targets(engine, names)
            else:
                if len(names) != len(record["modes"]):
                    raise ValueError("Replace every measurement target.")
                record["targets"] = [measurement_target(engine, ref) for ref in names]
                if record["fixed"]:
                    record["modes"] = ["any"] * len(names)
            record["fixed"] = False
        for field in ("exact", "supplement"):
            if field in changes:
                record[field] = a[field]
        for index, field in enumerate(("mode1", "mode2")):
            if field in changes:
                if a[field] not in _PAIR_MODES:
                    raise ValueError("Invalid selection mode for Measure Between.")
                record["modes"][index] = a[field]

        def verify(snapshot):
            result = snapshot["measure_results"][mid]
            if isinstance(result, str):
                raise ValueError(result)
            engine.doc.measure(mid).update(result=result, error="")
            engine.measurements.append((a["target"], kind, result))
        engine.post_checks.append(verify)
    engine.bind("measure", record, "edit_measure")
    engine.prefix = None


def measure(engine, name, a):
    snap, doc = engine.geometry(), engine.doc
    kind = name.removeprefix("measure_")
    modes = []
    exact, supplement = a.get("exact", False), a.get("supplement", False)
    if kind == "hole":
        from .scriptbolt import hole_info
        result = hole_info(snap, engine.object_key(a["hole"]))
        engine.measurements.append((a["hole"], kind, result))
        return
    if kind == "inertia":
        names = a["targets"]
        targets = _inertia_targets(engine, names)
        if a["keep"] and a["density"] not in (None, density_for(doc)):
            raise ValueError("Only the Part density can be kept. Use keep=False for a trial density.")
        result = mm.inertia(doc, snap, targets, a["density"])
    else:
        names = (a["target"],) if kind == "item" else (a["a"], a["b"])
        modes = ["any"] if kind == "item" else [a["mode1"], a["mode2"]]
        if any(m not in _PAIR_MODES for m in modes):
            raise ValueError("Invalid selection mode for Measure Between.")
        targets = [measurement_target(engine, ref) for ref in names]
        query = dict(id=0, kind=kind, targets=targets, modes=modes, exact=exact, supplement=supplement)
        result = mm.direct(doc, snap, query)
        if result is None:
            if engine.measure_pair and snap.get("_measure_token"):
                result = engine.measure_pair(snap["_measure_token"], query)
            if result is None:
                result = mm.measure_query(doc, query)
        if isinstance(result, str):
            raise ValueError(result)
    engine.measurements.append((", ".join(names), kind, result))
    if a["keep"]:
        record = doc.add_measure(kind, targets, result, modes=modes, exact=exact, supplement=supplement)
        engine.bind("measure", record, "measure")
        engine.prefix = None


def appearance(engine, args):
    keys = [engine.object_key(t) for t in args["targets"]]
    restoring = "color" not in args
    if restoring:
        keys = reset_targets(engine.doc, keys)
        values = None
    else:
        values = {}
        if args["color"] is not None:
            if not re.fullmatch("[a-fA-F0-9]{6}", args["color"]):
                raise ValueError("Use six hexadecimal digits for color.")
            values["color"] = "#" + args["color"].lower()
        if args["transparency"] is not None:
            values["transparency"] = args["transparency"]
        if not values:
            raise ValueError("Choose a color or transparency.")
    for key in keys:
        kind, ident = key[:2]
        if kind == "element":
            sketch = engine.doc.sketch(ident)
            props = sketch.setdefault("appearance", {})
            change(props, key[2], values)
            if not props:
                sketch.pop("appearance", None)
        elif kind in ("body", "face", "edge", "point", "sketch", "geometry", "group"):
            if kind in ("face", "edge", "point") and key not in engine.geometry()["topology_keys"][kind]:
                raise ValueError("The selected shape has changed.")
            change(engine.doc.appearance, key, values)
        else:
            raise ValueError("Select a Body, sketch or geometry to change its appearance.")
    changes = []
    if values and "color" in values:
        changes.append("Color " + values["color"])
    if values and "transparency" in values:
        changes.append(f"Transparency {values['transparency']}%")
    engine.checks.append(f"{', '.join(args['targets'])} · " + (" · ".join(changes) or "Reset properties"))
