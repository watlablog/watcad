"""Patch only changed numeric arguments into the live Part, preserving hand edits.

Rebuild never re-picks a selection or appends a replacement feature. A binding
stores both the document ID and, where needed, the sketch-local ID.
"""

import math

from . import sketch as sk
from .cadscript import _driving, _edit_field, _SWEEPS

_STRUCTURE = {"support", "body", "feature", "sketch", "dimension", "axis", "refs", "kind", "a", "b",
              "construction", "targets", "reverse", "tangent"}


def _entity_values(item, entity, name):
    curve = sk.curve(item, ("e", entity["id"]))
    if name in ("circle", "arc"):
        x, y = curve["center"]
        if name == "circle":
            return dict(x=x, y=y, d=curve["radius"]*2)
        return dict(x=x, y=y, r=curve["radius"], start=math.degrees(curve["start"]),
                    end=math.degrees(curve["end"]))
    (x, y), (end, top) = curve["points"]
    if name == "line":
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
    elif name == "line":
        for i in ("1", "2"):
            pts[entity["p" + i]] = [v["x" + i], v["y" + i]]
    else:
        pts[entity["center"]] = [v["x"], v["y"]]
        if name == "arc":
            entity.update(radius=v["r"], start=math.radians(v["start"]), end=math.radians(v["end"]))
        else:
            entity["radius"] = v["d"]/2


def _bindings(engine, line, records):
    roles = {}
    for binding in records:
        if binding["line"] != line:
            continue
        item = engine.by_id(binding["kind"], binding["id"])
        role, _, suffix = binding["role"].partition(":")
        if role in roles:
            raise ValueError("Duplicate source binding.")
        roles[role] = item, int(suffix) if suffix else None
        engine.bind(binding["kind"], item, binding["role"])
    if not roles:
        raise ValueError("Missing source binding.")
    return roles


def update(engine, old_calls, new_calls, records):
    if len(old_calls) != len(new_calls) or set(c.line for c in old_calls) != {r["line"] for r in records}:
        raise ValueError("Rebuild must keep the original calls. Start a new script to change their structure.")
    touched, entities = {}, []
    for old, new in zip(old_calls, new_calls):
        engine.line = new.line
        name, args = new.name, new.args
        if old.name != name:
            raise ValueError("Cannot replace a call in Rebuild.")
        edits = {key: v for key, v in args.items() if v != old.args[key]}
        if (_STRUCTURE.intersection(edits) or any(v is None or old.args[k] is None for k, v in edits.items())):
            raise ValueError("Rebuild only changes numeric dimensions. Keep the references and modes.")
        roles = _bindings(engine, old.line, records)

        def dimension(role, value):
            item, ident = roles[role]
            _driving(item, ident)["value"] = value
            touched[item["id"]] = engine.line
            engine.changed.add(f"k{item['id']}.d{ident}")

        def feature(role, field, value):
            item, _ = roles[role]
            if field not in item or (field == "length" and item.get("through_all")):
                raise ValueError("The original driving feature is unavailable.")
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
            elif name in ("dimension", "set_dimension"):
                dimension("dimension", value)
            elif name == "set_parameter":
                field, amount = _edit_field(roles["parameter"][0], args)
                feature("parameter", field, amount)
            elif name in _SWEEPS or name in ("fillet", "chamfer"):
                field = {"depth": "length", "length": "length1" if name == "chamfer" else "length"}.get(key, key)
                feature(name, field, value)
            elif name in ("rectangle", "circle", "line", "arc"):
                item, ident = roles[name]
                entity = sk.entity(item, ("e", ident))
                if entity["kind"] != ("line" if name == "rectangle" else name):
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
