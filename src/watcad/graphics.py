"""Graphic properties use document and sketch IDs, never VTK cell numbers."""

import numpy as np


DEFAULTS = {"group": "#beeaff", "geometry": "#beeaff", "body": "#aec2d0", "face": "#aec2d0", "edge": "#14212a",
            "point": "#ffffff", "sketch": "#f1f3f5"}
TOPOLOGY = ("face", "edge", "point")


def style(properties, key):
    """Inherit color and transparency independently from the owning body."""
    result = {"color": DEFAULTS[key[0]], "transparency": 0}
    if key[0] in TOPOLOGY:
        result.update(properties.get(("body", key[1]), {}))
    result.update(properties.get(key, {}))
    return result


def rgba(properties):
    rgb = bytes.fromhex(properties["color"][1:])
    return (*rgb, round(255 * (100 - properties["transparency"]) / 100))


def change(properties, key, values):
    """Apply or clear one explicit override after resolving the edit scope."""
    if values is None:
        properties.pop(key, None)
    else:
        properties.setdefault(key, {}).update(values)


def reset_targets(document, keys, *, properties=None, edited=None, cleared=()):
    """Find explicit overrides under selected tree nodes, faces or curves.

    Traverse ownership, never geometric references. Incident face IDs identify
    the boundaries of a face and the vertices on the ends of an edge.
    """
    if properties is None:
        properties = document.appearance
    selected = set(keys)
    whole_part = ("part", None) in selected
    sketches = {s["id"]: s for s in document.sketches}
    if edited is not None:
        sketches[edited["id"]] = edited
    if not whole_part:
        # Operand bodies are children of Boolean operations in the tree.
        # A sketch merely supported by another body is not such a child.
        children = {}
        for tool, feature in document.consumers().items():
            children.setdefault(feature["body_id"], []).append(tool)
            if ("feature", feature["id"]) in selected:
                selected.add(("body", tool))
        todo = [owner for kind, owner, *_ in selected if kind == "body"]
        while todo:
            for child in children.get(todo.pop(), ()):
                if ("body", child) not in selected:
                    selected.add(("body", child))
                    todo.append(child)
    from .geohistory import descendants
    selected.update(("group", g["id"]) for g in document.geometry_groups
                    if "body_id" in g and ("body", g["body_id"]) in selected)
    for key in list(selected):
        if key[0] == "group":
            selected.update(descendants(document, key[1]))
    for feature in document.features:
        if "sketch_id" in feature and ("feature", feature["id"]) in selected:
            selected.add(("sketch", feature["sketch_id"]))
    for sid, sketch in sketches.items():
        if ("body", sketch.get("body_id", 0)) in selected:
            selected.add(("sketch", sid))

    def included(key):
        if whole_part or key in selected:
            return True
        if key[0] not in TOPOLOGY:
            return False
        kind, owner, _, faces = key
        if ("body", owner) in selected:
            return True
        for fid, role in faces:
            if ("feature", fid) in selected or ("face", owner, "face", ((fid, role),)) in selected:
                return True
        return kind == "point" and any(
            k[0] == "edge" and k[1] == owner and set(k[3]).issubset(faces) for k in selected)

    targets = {key for key in properties if included(key)}
    for sid, sketch in sketches.items():
        overrides = sketch.get("appearance")
        if not overrides or sid in cleared:
            continue
        if whole_part or ("sketch", sid) in selected:
            refs = overrides
        else:
            refs = {k[2] for k in selected if k[:2] == ("element", sid)}
            if not refs:
                continue
            for e in sketch["entities"]:
                if ("e", e["id"]) in refs:
                    refs.update(("p", e[k]) for k in ("p1", "p2", "center", "point") if k in e)
                    if e["kind"] == "arc":
                        refs.update((kind, e["id"]) for kind in ("start", "end"))
            refs.intersection_update(overrides)
        targets.update(("element", sid, ref) for ref in refs)
    return targets


def clear_sketch_overrides(document, sketch_ids):
    """Clear styles stored inside sketches without changing their geometry."""
    if sketch_ids:
        for sketch in document.sketches:
            if sketch["id"] in sketch_ids:
                sketch.pop("appearance", None)


def prune_sketch_appearance(sketch):
    if "appearance" not in sketch:
        return
    valid = {("p", pid) for pid in sketch["points"]}
    for e in sketch["entities"]:
        valid.add(("e", e["id"]))
        if e["kind"] == "arc":
            valid.update((kind, e["id"]) for kind in ("start", "end"))
    sketch["appearance"] = {k: v for k, v in sketch["appearance"].items() if k in valid}
    if not sketch["appearance"]:
        sketch.pop("appearance")


def _owners(snapshot, kind):
    if kind == "face":
        return [face["body_id"] for face in snapshot["faces"]]
    return snapshot[kind + "_body_ids"]


def prune_appearance(document, snapshot):
    """Never reattach an unavailable override to a different cell after a rebuild."""
    for sketch in document.sketches:
        prune_sketch_appearance(sketch)
    if not document.appearance:
        return
    valid = {("body", b["id"]) for b in document.bodies}
    valid.update(("sketch", s["id"]) for s in document.sketches)
    valid.update(("group", g["id"]) for g in document.geometry_groups)
    valid.update(("geometry", g["id"]) for g in document.geometry_features)
    for keys in snapshot.get("topology_keys", {}).values():
        valid.update(keys)
    document.appearance = {key: value for key, value in document.appearance.items() if key in valid}


def mesh_colors(snapshot, kind, properties):
    """Resolve one color per BRep element, before expanding to VTK triangles."""
    owners = _owners(snapshot, kind)
    keys = snapshot.get("topology_keys", {}).get(kind, ())
    colors = np.empty((len(owners), 4), dtype=np.uint8)
    defaults = {}
    for i, owner in enumerate(owners):
        if owner not in defaults:
            defaults[owner] = rgba(style(properties, (kind, owner)))
        key = keys[i] if keys else None
        colors[i] = rgba(style(properties, key)) if key in properties else defaults[owner]
    return colors if np.any(colors[:, 3] < 255) else colors[:, :3].copy()
