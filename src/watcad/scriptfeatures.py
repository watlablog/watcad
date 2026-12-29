"""Sweeps, body operations and dress-ups with the stable references used in Part Design."""

import math
import re

import numpy as np

from .document import BOOLEAN_KINDS, DRESS_UP_KINDS, KINDS
from .dressup import candidate, selected_edges
from .measuregeom import approximate
from .partcodec import region_key
from .references import DIST_TOL, LINEAR, default_axis


def sweep_commands(cmd):
    return {
        "pad": cmd("length reverse sketch direction",
                   "Extrude along normal, X/Y/Z, a plane normal, selected planar face or straight line.",
                   reverse=False, sketch=None, direction=None),
        "pocket": cmd("depth reverse sketch direction", "Cut along the same directions as pad. None = through.",
                      depth=None, reverse=False, sketch=None, direction=None),
        "shaft": cmd("angle axis reverse sketch",
                     "Revolve around H/V, X/Y/Z, construction, e1, kID.e1, or selected straight edge/line.",
                     angle=360, axis="V", reverse=False, sketch=None),
        "groove": cmd("angle axis reverse sketch", "Revolved cut with the same axes as shaft.",
                      angle=360, axis="V", reverse=False, sketch=None),
        "edit_sweep": cmd("feature sketch length angle direction axis reverse through_all",
                          "Edit Pad/Pocket length and direction, Shaft/Groove angle and axis, or replace profile.",
                          sketch=None, length=None, angle=None, direction=None, axis=None, reverse=None, through_all=None),
    }


def commands(cmd):
    return {
        "fillet": cmd("radius targets tangent", "Select edges/faces, 'top' with holes or 'top_outer' rectangular perimeter.",
                      targets=("s1",), tangent=True),
        "chamfer": cmd("length angle targets tangent reverse length2 flipped",
                       "Use length and angle or two lengths. flipped lists individual edge aliases.",
                       angle=45, targets=("s1",), tangent=True, reverse=False, length2=None, flipped=None),
        "edit_dress": cmd("feature targets radius length angle length2 tangent reverse flipped",
                          "Edit an existing fillet or chamfer in the active Body. Omit unchanged settings.",
                          targets=None, radius=None, length=None, angle=None, length2=None,
                          tangent=None, reverse=None, flipped=None),
        "boolean": cmd("kind tools keep remove fill",
                       "Target active Body. add/remove/assemble accept Body list; intersect/union_trim one; remove_lump none. "
                       "Regions: face aliases, exposed [x,y,z], tool.top, tool.bottom, target, solid.left, cavity.all. "
                       "Use keep='common' for overlap alone.",
                       tools=None, keep=None, remove=None, fill=None),
        "edit_boolean": cmd("feature tools keep remove fill",
                            "Change tool or replace region choices of an existing Boolean operation.",
                            tools=None, keep=None, remove=None, fill=None),
    }


_KINDS = {k.lower(): k for k in BOOLEAN_KINDS}
_SWEEPS = {k.lower(): k for k in KINDS}
_MARKS = ("keep", "remove", "fill")
_DIRECTIONS = {"left": (0, -1), "right": (0, 1), "front": (1, -1),
               "back": (1, 1), "bottom": (2, -1), "top": (2, 1)}


def _point(value):
    return isinstance(value, tuple) and len(value) == 3 and all(type(n) in (int, float) for n in value)


def check(name, args):
    """Validate the complete syntax before the worker requests geometry."""
    from .cadscript_api import COMMANDS

    defaults = COMMANDS[name].defaults
    for key, value in args.items():
        if value is None and key in defaults and defaults[key] is None:
            continue
        if key in ("kind", "feature", "sketch", "axis", "direction"):
            if not isinstance(value, str):
                raise ValueError(f"{key} needs a quoted name.")
            if key == "kind":
                kind = _KINDS.get(value.lower().replace("_", ""))
                if not kind:
                    raise ValueError("Unknown Boolean operation.")
                args[key] = kind
        elif key in ("tangent", "reverse", "through_all"):
            if type(value) is not bool:
                raise ValueError(f"{key} needs True or False.")
        elif key in ("targets", "flipped", "tools", *_MARKS):
            if isinstance(value, str) or key in _MARKS and _point(value):
                value = (value,)
            if not isinstance(value, tuple) or not all(isinstance(v, str) or key in _MARKS and _point(v)
                                                       for v in value):
                raise ValueError(f"Invalid {key} selection.")
            args[key] = value
        elif type(value) not in (int, float) or value < .0001:
            raise ValueError(f"{key} must be at least 0.0001.")
        elif key == "angle":
            if name in ("chamfer", "edit_dress") and value >= 180:
                raise ValueError("Use an angle below 180 degrees.")
            if value > 360:
                raise ValueError("Angle must be at most 360 degrees.")
    if args.get("length") and args.get("through_all"):
        raise ValueError("Choose a length or through-all.")
    if args.get("length2") and args.get("angle") != (45 if name == "chamfer" else None):
        raise ValueError("Choose two lengths or a length and angle.")
    if name.startswith("edit_") and all(v is None for k, v in args.items() if k != "feature"):
        raise ValueError("Specify at least one setting to edit.")


def _reference(engine, text, profile, linear):
    if text in ("X", "Y", "Z"):
        return {"kind": "global", "axis": text}
    if linear and text == "normal":
        return {"kind": "normal"}
    match = re.fullmatch(r"(?:(k[1-9][0-9]*)\.)?e(id)?([1-9][0-9]*)", text)
    if match:
        sketch = engine.doc.sketch(engine.object_key(match[1])[1]) if match[1] else profile
        index = int(match[3])
        if not match[2]:
            if index > len(sketch["entities"]):
                raise ValueError(f"Line {text} is missing.")
            index = sketch["entities"][index - 1]["id"]
        return {"kind": "line", "sketch_id": sketch["id"], "entity_id": index}
    key = engine.object_key(text)
    if key[0] == "geometry":
        return {"kind": "geometry", "geometry": key[1]}
    if key[0] == "element" and key[2][0] == "e":
        return {"kind": "line", "sketch_id": key[1], "entity_id": key[2][1]}
    if key[0] == "sketch":
        ref = default_axis(engine.doc.sketch(key[1]))
        if ref:
            return ref
    if key[0] == "edge" and key[2] == "line":
        return {"kind": "edge", "faces": [list(pair) for pair in key[3]]}
    if linear and key[0] == "plane":
        return {"kind": "plane", "plane": key[1]}
    if linear and key[0] == "face" and len(key[3]) == 1:
        fid, role = key[3][0]
        return {"kind": "face", "feature": fid, "role": role}
    raise ValueError(f"{text} is not a valid " + ("extrusion direction." if linear else "rotation axis."))


def _sweep(engine, name, args):
    """Resolve typed references now, and leave geometric and dependency checks to document.payload."""
    edited = engine.existing("feature", args["feature"]) if name == "edit_sweep" else None
    kind = edited["kind"] if edited else _SWEEPS[name]
    if kind not in KINDS:
        raise ValueError("Choose a Pad, Pocket, Shaft or Groove.")
    if edited and engine.current:
        raise ValueError("Finish the sketch before editing a feature.")
    if args["sketch"] is not None:
        profile = engine.existing("sketch", args["sketch"])
    elif edited:
        profile = engine.doc.sketch(edited["sketch_id"])
    else:
        profile = engine.current
    if not profile:
        raise ValueError("Start a sketch or specify its ID.")
    linear = kind in LINEAR
    invalid = ("axis", "angle") if linear else ("direction", "length")
    if any(args.get(k) is not None for k in invalid):
        raise ValueError(f"{kind} does not accept {' or '.join(invalid)}.")
    if args.get("through_all") is not None and kind != "Pocket":
        raise ValueError("Through All requires a Pocket.")
    params = {k: args[k] for k in ("length", "angle", "reverse", "through_all") if args.get(k) is not None}
    if edited and "limit_plane" in edited and ("length" in params or "through_all" in params):
        raise ValueError("This feature uses To Plane. Edit its limit plane or change Type in the definition first.")
    if kind == "Pocket":
        if not edited:
            params["through_all"] = args["depth"] is None
            params["length"] = args["depth"] or 10.
        elif "length" in params:
            params["through_all"] = False
    axis = args.get("axis")
    if args.get("direction"):
        params["direction_ref"] = _reference(engine, args["direction"], profile, True)
    elif axis in ("H", "V", "construction"):
        params["axis_mode"] = axis
        if edited:
            edited.pop("axis_ref", None)
    elif axis:
        params["axis_ref"] = _reference(engine, axis, profile, False)
    elif edited and (edited.get("axis_ref") or {}).get("kind") == "sketch_axis":
        params["axis_ref"] = dict(edited["axis_ref"], sketch_id=profile["id"])
    if edited:
        params["sketch_id"] = profile["id"]
        for key, value in params.items():
            if edited.get(key) != value:
                engine.changed.add(f"f{edited['id']}.{key}")
        edited.update(params)
        engine.bind("feature", edited, name)
    else:
        engine.sweep(kind, sketch=args["sketch"], **params)


def _targets(engine, snapshot, feature, texts):
    from .cadscript import _rectangle_edges

    result = []
    for text in texts:
        if text in ("top", "top_outer"):
            support = engine.support("top")
            side = (support["feature"], support["role"])
            keys = [("face", engine.body, "face", (side,))] if text == "top" else [
                edge["key"] for pair in _rectangle_edges(snapshot, support) for _, edge in pair]
        else:
            key, side = engine.pick(text, "edge", "face")
            keys = [key]
        for key in keys:
            index = snapshot["topology_keys"][key[0]].index(key)
            target = candidate(snapshot, feature, key[0], index, side)
            if target not in result:
                result.append(target)
    return result


def _dress(engine, name, args):
    if name == "edit_dress":
        feature = engine.existing("feature", args["feature"])
        if feature["kind"] not in DRESS_UP_KINDS:
            raise ValueError("Choose an Edge Fillet or Chamfer.")
        # Match replacement selections against the uncut edge, as in the panel.
        engine.prefix = engine.evaluator(engine.doc.before_feature(feature["id"]))
        snapshot = engine.geometry()
    else:
        snapshot = engine.geometry()
        kind = "EdgeFillet" if name == "fillet" else "Chamfer"
        feature = engine.doc.add_dress_up(kind, body_id=engine.body)
    fillet = feature["kind"] == "EdgeFillet"
    for param in ("radius", "length", "angle", "length2", "tangent", "reverse"):
        value = args.get(param)
        if value is None:
            continue
        if param != "tangent" and fillet != (param == "radius"):
            raise ValueError(f"{param} cannot drive {feature['kind']}.")
        feature["length1" if param == "length" else param] = value
        if param in ("length2", "angle"):
            feature["mode"] = "lengths" if param == "length2" else "angle"
    if args["targets"]:
        feature["targets"] = _targets(engine, snapshot, feature, args["targets"])
        feature["flipped"] = []
    if args.get("flipped"):
        if fillet:
            raise ValueError("Only chamfer edges have a first side.")
        flips = args["flipped"]
        feature["flipped"] = ([] if flips == ("none",) else
                              list(dict.fromkeys(engine.pick(ref, "edge")[0] for ref in flips)))
    edges = selected_edges(snapshot, feature)
    if set(feature["flipped"]) - {row["key"] for row in edges}:
        raise ValueError("Reverse only a selected chamfer edge.")
    engine.bind("feature", feature, name)


def _region_keys(engine, feature, records, field, text):
    """Resolve a transient location against exposed faces. Persist only BRep region keys."""
    records = [r for r in records if r["side"] != "common" and (r["side"] == "cavity") == (field == "fill")]
    if _point(text):
        # Never select an artificial partition cap. Reject points shared by two cells.
        matches = []
        for record in records:
            mesh = record["mesh"]
            if not mesh["pick_triangles"]:
                continue
            triangles = np.asarray(mesh["points"])[mesh["pick_triangles"]]
            a, b = approximate(dict(kind="point", point=text), dict(kind="surface", triangles=triangles))
            if math.dist(a, b) < DIST_TOL:
                matches.append(record)
    else:
        side, _, position = text.lower().partition(".")
        if side in ("target", "solid", "tool", "cavity"):
            if side == "solid":
                side = "target"
            matches = [r for r in records if r["side"] == side]
            if position == "all" and matches:
                return [r["key"] for r in matches]
            if position and position not in _DIRECTIONS:
                raise ValueError(f"Unknown side for {side}.")
            if matches and position:
                axis, sign = _DIRECTIONS[position]
                scores = [max(sign * point[axis] for point in r["mesh"]["points"]) for r in matches]
                best = max(scores)
                matches = [r for r, score in zip(matches, scores) if best - score < DIST_TOL]
        else:
            key, _ = engine.pick(text, "face")
            side = "tool" if key[1] == feature["tool_body_id"] else "target"
            if key[1] not in (feature["body_id"], feature["tool_body_id"]):
                raise ValueError("Choose a face belonging to an operand.")
            matches = [r for r in records if r["side"] in (side, "cavity")
                       and key[3][0] in region_key(r["key"])[1]]
    if len(matches) != 1:
        raise ValueError(f"Region {text} is missing or ambiguous. Pick a unique exposed face or location.")
    return [matches[0]["key"]]


def _regions(engine, feature, args):
    # Analyze on a disposable prefix. Never persist the temporary partition.
    fid = feature["id"]
    analysis = engine.doc.through_feature(fid)
    target = next(f for f in analysis.features if f["id"] == fid)
    target["analyze"] = True
    for field in _MARKS:
        target[field] = []
    records = engine.evaluator(analysis)["boolean_regions"][fid]
    trim = feature["kind"] == "UnionTrim"
    if trim and not any(r["side"] == "common" for r in records):
        raise ValueError("Union Trim requires two bodies with a shared volume.")
    if trim and args["keep"] == ("common",):
        if args["remove"] or args["fill"]:
            raise ValueError("keep='common' cannot be combined with other region choices.")
        marks = {r["key"]: "remove" for r in records if r["side"] != "common"}
    else:
        marks = {}
        for field in _MARKS:
            for text in args[field] or ():
                for key in _region_keys(engine, feature, records, field, text):
                    if key in marks:
                        raise ValueError("A region cannot be selected more than once.")
                    marks[key] = field
    if not marks:
        raise ValueError("Select a region to keep, remove or fill.")
    for field in _MARKS:
        feature[field] = [k for k, state in marks.items() if state == field]
    tools = [feature["tool_body_id"]] if trim else []
    engine.region_preview = records, feature["body_id"], tools, marks


def _boolean(engine, name, args):
    edited = engine.existing("feature", args["feature"]) if name == "edit_boolean" else None
    kind = edited["kind"] if edited else args["kind"]
    if kind not in BOOLEAN_KINDS:
        raise ValueError("Select a Boolean feature to edit.")
    tools = [engine.body_id(alias) for alias in args["tools"] or ()]
    if edited and not tools and edited["tool_body_id"] is not None:
        tools = [edited["tool_body_id"]]
    if kind == "RemoveLump":
        if tools:
            raise ValueError("Remove Lump applies to the active Body alone.")
    elif not tools or len(set(tools)) != len(tools):
        raise ValueError("Select one or more distinct tool bodies.")
    elif (edited or kind in ("UnionTrim", "Intersect")) and len(tools) != 1:
        raise ValueError("This operation requires exactly one tool body.")
    if kind not in ("UnionTrim", "RemoveLump") and any(args[k] for k in _MARKS):
        raise ValueError("Region choices apply only to Union Trim or Remove Lump.")
    for tool in tools or [None]:
        if edited:
            feature = edited
            if feature["tool_body_id"] != tool:
                feature.pop("role_map", None)
                feature["tool_body_id"] = tool
        else:
            feature = engine.doc.add_boolean(kind, tool, body_id=engine.body)
        if kind in ("UnionTrim", "RemoveLump"):
            _regions(engine, feature, args)
        engine.bind("feature", feature, name)


def command(engine, name, args):
    if name in _SWEEPS or name == "edit_sweep":
        _sweep(engine, name, args)
    elif engine.current:
        raise ValueError("Finish the sketch first.")
    elif name in ("boolean", "edit_boolean"):
        _boolean(engine, name, args)
    else:
        _dress(engine, name, args)
    engine.prefix = None


def overlay_regions(view, draft, region_preview):
    """Reuse the panel's colors and translucency on top of the verified final solid."""
    from .booleanview import RegionDisplay

    records, owner, tools, marks = region_preview
    if "fill" in marks.values():
        # The repaired outer shell would occlude the volume that was filled.
        # Fade only that Body in this preview, including per-face overrides.
        properties = dict(draft.appearance)
        properties.setdefault(("body", owner), {})
        for key, settings in properties.items():
            if key[0] in ("body", "face") and key[1] == owner:
                properties[key] = dict(settings, transparency=80)
        view.set_graphics(view.snapshot, properties)
    display = RegionDisplay(view, draft.appearance)
    display.load(records, owner, tools)
    display.paint(marks)
    # The final mesh already displays unmarked material.
    for key, actors in display.parts.items():
        if key not in display.states:
            for actor in actors:
                if actor is not None:
                    actor.SetVisibility(False)
    view.redraw()
    return display
