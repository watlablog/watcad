"""Patch only changed numeric arguments into the live Part, preserving hand edits.

Rebuild never re-picks a selection or appends a replacement feature. A binding
stores both the document ID and, where needed, the sketch-local ID.
"""

import math

from . import sketch as sk, scriptgeometry
from .cadscript import _driving, _edit_field, _SWEEPS
from .codehistory import _objects, _owner

_STRUCTURE = {"support", "body", "feature", "sketch", "dimension", "axis", "refs", "kind", "a", "b",
              "construction", "targets", "reverse", "tangent", "direction", "through_all"}


def _entity_values(item, entity, name):
    curve = sk.curve(item, ("e", entity["id"]))
    if name == "point":
        x, y = curve["points"][0]
        return dict(x=x, y=y)
    if name in ("circle", "arc"):
        x, y = curve["center"]
        if name == "circle":
            return dict(x=x, y=y, d=curve["radius"]*2)
        return dict(x=x, y=y, r=curve["radius"], start=math.degrees(curve["start"]),
                    end=math.degrees(curve["end"]))
    (x, y), (end, top) = curve["points"]
    if name in ("line", "axis"):
        return dict(x1=x, y1=y, x2=end, y2=top)
    edges = _rectangle(item, entity)
    return dict(x=x, y=y, width=end-x, height=item["points"][edges[1]["p2"]][1]-y)


def _rectangle(item, first):
    # A removed edge may have been replaced by another in the same list slot.
    # Require the four original sequential allocation IDs from add_rectangle.
    edges = [sk.entity(item, ("e", first["id"] + delta)) for delta in (0, 3, 6, 9)]
    if any(e["kind"] != "line" for e in edges):
        raise ValueError("This rectangle is no longer intact.")
    return edges


def _edit_entity(item, entity, name, changes):
    actual = _entity_values(item, entity, name)
    v = actual | changes
    pts = item["points"]
    if name == "rectangle":
        x, y, w, h = (v[k] for k in ("x", "y", "width", "height"))
        corners = [[x, y], [x+w, y], [x+w, y+h], [x, y+h]]
        for i, edge in enumerate(_rectangle(item, entity)):
            pts[edge["p1"]] = corners[i].copy()
            pts[edge["p2"]] = corners[(i+1) % 4].copy()
    elif name == "point":
        pts[entity["point"]] = [v["x"], v["y"]]
    elif name in ("line", "axis"):
        for i in ("1", "2"):
            pts[entity["p" + i]] = [v["x" + i], v["y" + i]]
    else:
        pts[entity["center"]] = [v["x"], v["y"]]
        if name == "arc":
            entity.update(radius=v["r"], start=math.radians(v["start"]), end=math.radians(v["end"]))
        else:
            entity["radius"] = v["d"]/2


def _bindings(engine, line, records, objects, *, editable):
    roles = {}
    for binding in records:
        if binding["line"] != line:
            continue
        # Bind against the stored IDs, even if aliases or the active Body have
        # changed since creation. A pasted copy already has its own IDs.
        kind, ident = binding["kind"], binding["id"]
        item = objects.get((kind, ident))
        if item is None or "pending" in item:
            raise ValueError("A source output is missing or unresolved.")
        if kind not in ("measure", "geometry", "group"):
            engine.activate(_owner(kind, item))
        role, _, suffix = binding["role"].partition(":")
        if editable and role == "removed":
            raise ValueError("A later step in this script removed the edited element.")
        if editable and role in roles:
            raise ValueError("Duplicate source binding.")
        roles[role] = item, int(suffix) if suffix.isdecimal() else None
        engine.bind(kind, item, binding["role"])
    if not roles and editable:
        raise ValueError("Missing source binding.")
    return roles


_BOLT_PARAMETERS = ("diameter", "head_diameter", "length", "head_height")


def _numeric_change(name, key, old, new):
    if key in _STRUCTURE:
        return False
    if key in ("sections", "centers"):
        return True
    if type(new) not in (float, int):
        return False
    # Bolt dimensions may initially have been derived from the selected hole.
    return type(old) in (float, int) or name == "simple_bolt" and key in _BOLT_PARAMETERS


def verify_bolts(engine, calls, snapshot):
    """Check actual dimensions and supports after a parametric bolt edit."""
    for call in calls:
        if call.name != "simple_bolt":
            continue
        from .scriptbolt import validate_bolt
        engine.line = call.line
        doc = engine.doc
        items = {}
        for binding in engine.bindings:
            if binding["line"] == call.line:
                role, _, suffix = binding["role"].partition(":")
                if role in _BOLT_PARAMETERS:
                    items[role] = (binding["id"], suffix)
        stem = doc.sketch(items["diameter"][0])
        head = doc.sketch(items["head_diameter"][0])
        shaft_pad, head_pad = (next(f for f in doc.features if f["id"] == items[role][0])
                               for role in ("length", "head_height"))
        if shaft_pad["sketch_id"] != stem["id"] or head_pad["sketch_id"] != head["id"]:
            raise ValueError("A bolt sketch no longer drives the original Pad.")
        if doc.step_ids()[-1] != head_pad["id"]:
            snapshot_at_bolt = engine.evaluator(doc.through_feature(head_pad["id"]))
        else:
            snapshot_at_bolt = snapshot
        engine.checks.extend(validate_bolt(
            snapshot_at_bolt, stem, _driving(stem, int(items["diameter"][1]))["value"],
            shaft_pad["length"], _driving(head, int(items["head_diameter"][1]))["value"],
            head_pad["length"], stem["body_id"]))


def update(engine, old_calls, new_calls, records):
    if len(old_calls) != len(new_calls) or not {r["line"] for r in records} <= {c.line for c in old_calls}:
        raise ValueError("Rebuild must keep the original calls. Start a new script to change their structure.")
    touched, entities = {}, []
    objects = _objects(engine.doc)
    for old, new in zip(old_calls, new_calls):
        engine.line = new.line
        name, args = new.name, new.args
        if old.name != name:
            raise ValueError("Cannot replace a call in Rebuild.")
        edits = {key: v for key, v in args.items() if v != old.args[key]}
        if name in scriptgeometry.CREATE or name == "set_geometry":
            roles = _bindings(engine, old.line, records, objects, editable=bool(edits))
            if edits:
                scriptgeometry.rebuild(engine, old, new, roles, edits)
            continue
        if any(not _numeric_change(name, k, old.args[k], v) for k, v in edits.items()):
            raise ValueError("Rebuild only changes numeric dimensions. Keep the references and modes.")
        # Steps such as use_body() and transient queries produce no persisted
        # output. Preserve them as written without replaying side effects.
        roles = _bindings(engine, old.line, records, objects, editable=bool(edits))

        def dimension(role, value):
            item, ident = roles[role]
            _driving(item, ident)["value"] = value
            touched[item["id"]] = engine.line
            engine.changed.add(f"k{item['id']}.d{ident}")

        def feature(role, field, value):
            item, _ = roles[role]
            if field not in item or (field == "length" and (item.get("through_all") or "limit_plane" in item)):
                raise ValueError("The original driving feature is unavailable.")
            if item["kind"] == "Chamfer" and field in ("angle", "length2"):
                if (field == "angle") != (item["mode"] == "angle"):
                    raise ValueError("The chamfer dimension is inactive in the current mode.")
            item[field] = value
            engine.changed.add(f"f{item['id']}.{field}")

        for key, value in edits.items():
            if key in ("centers", "sections"):
                previous = old.args[key]
                if len(value) != len(previous):
                    raise ValueError("Keep the same number of holes or shaft sections in Rebuild.")
                for i, (p, q) in enumerate(zip(previous, value)):
                    if q[0] != p[0]:
                        if key == "centers":
                            dimension(f"x{i}", q[0])
                        else:
                            dimension(f"radius{i}", q[0] / 2)
                    if q[1] != p[1]:
                        dimension(("y" if key == "centers" else "length") + str(i), q[1])
            elif name == "simple_bolt":
                if key in ("diameter", "head_diameter"):
                    dimension(key, value)
                elif key in ("length", "head_height"):
                    feature(key, "length", value)
                else:
                    raise ValueError("Keep the original hole and insertion side.")
            elif name in ("plate", "bracket"):
                if key == "depth" or name == "plate" and key == "thickness":
                    feature("pad", "length", value)
                else:
                    dimension(key, value)
            elif name in ("corner_holes", "hole_pattern"):
                if key == "depth":
                    feature("pocket", "length", value)
                elif key == "d":
                    dimension("diameter", value)
                else:
                    for axis in ("x", "y"):
                        for i in range(4):
                            dimension(f"{axis}{i}", value)
            elif name in ("dimension", "set_dimension", "change_dimension"):
                dimension("dimension", value)
            elif name == "set_parameter":
                field, amount = _edit_field(roles["parameter"][0], args)
                feature("parameter", field, amount)
            elif name in _SWEEPS or name in ("fillet", "chamfer", "edit_sweep", "edit_dress"):
                field = "length" if key == "depth" else key
                if field == "length" and roles[name][0]["kind"] == "Chamfer":
                    field = "length1"
                feature(name, field, value)
            elif name in ("rectangle", "circle", "line", "arc", "point", "axis"):
                item, ident = roles[name]
                entity = sk.entity(item, ("e", ident))
                if entity["kind"] != ("line" if name in ("rectangle", "axis") else name):
                    raise ValueError("The original sketch entity is no longer available.")
                _edit_entity(item, entity, name, edits)
                touched[item["id"]] = engine.line
                entities.append((item, ident, new, edits))
                engine.changed.add(f"k{item['id']}.e{ident}")
                break
            else:
                raise ValueError("This command has no editable numeric parameters.")
    if not engine.changed:
        raise ValueError("Change at least one numeric argument before Rebuild.")
    for sid, line in touched.items():
        engine.line = line
        engine.solve(engine.doc.sketch(sid))
    for item, ident, call, edits in entities:
        engine.line = call.line
        actual = _entity_values(item, sk.entity(item, ("e", ident)), call.name)
        if any(abs(actual[k] - v) > sk.EPS for k, v in edits.items()):
            raise ValueError("The sketch is constrained. Change its driving dimension instead.")
