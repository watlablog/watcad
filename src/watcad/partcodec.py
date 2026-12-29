"""Part definitions and independent checks of rebuilt geometry.

Only committed inputs belong in the file. In particular, neither the kernel
payload (expanded profiles and dress-up plans) nor VTK indices are persistent.
"""

import math
import re

import numpy as np

from . import materials, sketch as sk
from .geohistory import KINDS as GEOMETRY_KINDS, validate as validate_geometry
from .document import BOOLEAN_KINDS, DRESS_UP_KINDS, KINDS, MEASURE_NAMES, PartDocument, _track_material
from .external import CIRCLE_POINTS
from .limits import SIDES, issue_slot, planes
from .graphics import prune_appearance
from .references import DIST_TOL, LINEAR, PLANES, fixed_frame
from .storage import check_solids

# Native sweep wall roles encode 100 + entity_id * 1000 + ordinal in a long.
MAX_COUNTER = (1 << 63) // 1000 - 1


def _solid_ids(document):
    """Collect live BRep references, including frozen paste candidates."""
    ids = {f["solid_id"] for f in document.features if f["kind"] == "Solid"}
    for body in document.bodies:
        if pending := body.get("pending"):
            ids.update(f["solid_id"] for f in pending["model"]["features"] if f["kind"] == "Solid")
            if result := pending.get("result"):
                ids.add(result["solid_id"])
    return ids


def prune_solids(document):
    """Drop unused bytes only from this revision. Undo keeps its own references."""
    if document.solids:
        used = _solid_ids(document)
        document.solids = {key: data for key, data in document.solids.items() if key in used}


def _require(valid, reason="Invalid Part definition."):
    if not valid:
        raise ValueError(reason)


def _plain(value):
    """Copy to JSON scalars without converting 63-bit face roles via a double."""
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, dict):
        _require(all(isinstance(k, str) for k in value), "Invalid property name.")
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if type(value) is int:
        _require(-(1 << 63) <= value < 1 << 63, "Integer outside the Part file range.")
    elif type(value) is float:
        _require(math.isfinite(value), "Invalid non-finite Part value.")
    else:
        _require(value is None or type(value) in (str, bool), "Invalid Part value.")
    return value


def encode_document(document, *, include_sources=True):
    """Return model and style records, with integer-keyed maps in insertion order."""
    appearance = dict(document.appearance)
    sketches = []
    for original in document.sketches:
        sketch = original.copy()
        for name in ("points", "external_refs"):
            if name in sketch:
                sketch[name] = list(sketch[name].items())
        for ref, properties in sketch.pop("appearance", {}).items():
            appearance["element", sketch["id"], ref] = properties
        sketches.append(sketch)
    model = dict(bodies=document.bodies, sketches=sketches, features=document.features,
                 next_id=document.next_id, name_counters=document.name_counters)
    if document.geometry_groups or document.geometry_features:
        model.update(geometry_groups=document.geometry_groups, geometry_features=document.geometry_features,
                     active_geometry_group_id=document.active_geometry_group_id)
    if document.order:
        model["order"] = document.order
    if document.tree_order:
        model["tree_order"] = document.tree_order
    if document.measures:
        model["measures"] = document.measures
    if document.material is not None:
        model["material"] = materials.to_record(document.material)
    if include_sources and document.source_versions:
        model["source_versions"] = document.source_versions
    return _plain(model), _plain([{"key": key, "properties": p} for key, p in appearance.items()])


def _fields(record, required, optional=""):
    keys = set(required.split())
    _require(isinstance(record, dict) and keys <= record.keys() <= keys.union(optional.split()),
             "Missing or unsupported Part fields.")


def _array(value, count=None):
    _require(isinstance(value, list) and (count is None or len(value) == count))
    return value


def _integer(value, minimum=1):
    _require(type(value) is int and value >= minimum, "Invalid identifier or counter.")
    return value


def _name(value):
    _require(isinstance(value, str) and value.strip() and "\x00" not in value, "Invalid Part name.")


def _number(value):
    _require(type(value) in (float, int) and abs(value) <= 1e12, "Invalid coordinate or dimension.")


def _vector(value, size=2):
    for coordinate in _array(value, size):
        _number(coordinate)


def _frame(value):
    _fields(value, "o u v")
    for vector in value.values():
        _vector(vector, 3)
    fixed_frame({"isolated": value})


def _solid_id(value):
    _require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value), "Invalid result solid ID.")


def _table(entries):
    result = {}
    for item in _array(entries):
        identifier, value = _array(item, 2)
        _require(_integer(identifier) not in result, "Duplicate entry in a sketch.")
        result[identifier] = value
    return result


def _face(pair):
    feature_id, role = _array(pair, 2)
    return _integer(feature_id), _integer(role)


def _key(value, kinds):
    kind, owner, shape, pairs = _array(value, 4)
    _require(kind in kinds, "Unexpected topology reference type.")
    faces = tuple(_face(pair) for pair in _array(pairs))
    _require(faces == tuple(sorted(set(faces))), "Invalid adjacent faces.")
    if kind == "edge":
        _require(len(faces) == 2 and shape in ("line", "arc", "circle", "curve"))
    elif kind == "point":
        _require((shape in ("point", "junction") and len(faces) >= 3)
                 or (shape in CIRCLE_POINTS and len(faces) == 2))
    else:
        _require(shape == "face" and len(faces) == 1)
    return kind, _integer(owner, 0), shape, faces


def _measure_target(target, fixed, limit):
    kind = target["kind"]
    if "hit" in target:
        _vector(target["hit"], 3)
    if kind == "geometry":
        _fields(target, "kind id", "hit component edge face role signature")
        if "signature" in target:
            _require("edge" in target or "face" in target)
            _name(target["signature"])
        _require(len({"component", "edge", "face"}.intersection(target)) <= 1)
        if "component" in target:
            _name(target["component"])
        if "edge" in target:
            _integer(target["edge"], 0)
        if "face" in target:
            _integer(target["face"], 0)
        if "role" in target:
            _require("edge" in target and target["role"] in ("start", "end"))
        _require(_integer(target["id"]) < limit)
    elif kind == "sketch":
        _fields(target, "kind id ref", "hit")
        _require(_integer(target["id"]) < limit)
        role, ident = _array(target["ref"], 2)
        _require(role in ("p", "e", "start", "end") and _integer(ident) < MAX_COUNTER)
    elif kind == "plane":
        _fields(target, "kind name", "hit")
        _require(target["name"] in PLANES)
    else:
        _fields(target, "kind body", "key hit")
        owner = _integer(target["body"], 0)
        _require(kind in ("edge", "face", "point") and owner < limit)
        if "key" in target:
            shape, pairs = _array(target["key"], 2)
            _, _, _, faces = _key([kind, owner, shape, pairs], (kind,))
            _require(all(fid < limit for fid, _ in faces))
        else:
            _require(fixed, "A linked measure needs a stable topology reference.")


def _measure_result(kind, result, limit):
    """Fixed and broken measures can reach the overlay without recalculation."""
    _require(isinstance(result, dict), "Missing measure result.")
    if kind == "between":
        angle = " angle first second" if "angle" in result else ""
        _fields(result, "anchor distance delta points" + angle, "approx notes")
        _array(result["points"], 2)
    elif kind == "inertia":
        _fields(result, "anchor centroid volume area density mass inertia principal bodies", "notes")
        _require(type(result["density"]) in (float, int) and result["density"] > 0,
                 "Invalid measured density.")
        _require(all(_integer(i, 0) < limit for i in _array(result["bodies"])))
        for row in _array(result["inertia"], 3):
            _require(all(type(x) in (float, int) for x in _array(row, 3)))
        _require(all(type(x) in (float, int) for x in _array(result["principal"], 3)))
    else:
        fields = {"point": "point", "line": "points length direction", "curve": "points length",
                  "circle": "points center radius length", "arc": "points center radius length angle",
                  "plane": "normal origin", "surface": "area centroid", "sphere": "center radius",
                  "torus": "center radius major_radius axis", "cylinder": "center radius axis"}
        _fields(result, "anchor kind " + fields[result["kind"]],
                "area centroid perimeter normal direction approx notes")
        if "points" in result:
            _require(len(_array(result["points"])) >= 2)
    _require(type(result.get("approx", False)) is bool)
    for key in ("volume", "area", "mass", "angle", "length", "perimeter", "radius", "major_radius", "distance"):
        if key in result:
            _require(type(result[key]) in (float, int) and result[key] >= 0, "Invalid measure value.")
    for key in ("anchor", "point", "center", "axis", "normal", "centroid", "direction", "delta",
                "origin", "first", "second"):
        if key in result:
            _vector(result[key], 3)
    for point in result.get("points", []):
        _vector(point, 3)
    _require(all(isinstance(s, str) for s in _array(result.get("notes", []))))


def _measure(item, limit, density):
    # Missing sources are repairable. Validate the definition, not whether a
    # particular target can still be resolved in the current model.
    _fields(item, "id name kind targets modes exact supplement fixed result offset hidden error")
    identifier = _integer(item["id"])
    kind = item["kind"]
    _require(kind in MEASURE_NAMES, "Unknown measure type.")
    _require(re.fullmatch(rf"{MEASURE_NAMES[kind]}\.[1-9][0-9]*", item["name"]), "Invalid measure name.")
    for key in ("exact", "supplement", "fixed", "hidden"):
        _require(type(item[key]) is bool, "Invalid measure setting.")
    _require(isinstance(item["error"], str))
    _require(all(type(x) is int and abs(x) < 1 << 30 for x in _array(item["offset"], 2)),
             "Invalid measure label position.")
    targets = _array(item["targets"])
    _require(targets and all(isinstance(t, dict) for t in targets), "Invalid measure selection.")
    if kind == "inertia":
        _array(item["modes"], 0)
        if targets != [{"kind": "part"}]:
            for target in targets:
                _fields(target, "kind id")
                _require(target["kind"] == "body" and _integer(target["id"], 0) < limit)
            _require(len({t["id"] for t in targets}) == len(targets), "Duplicate measure body.")
    else:
        _require(len(targets) == (2 if kind == "between" else 1), "Invalid measure selection count.")
        modes = ("any", "point", "edge", "surface")
        if kind == "between":
            modes += ("infinite", "center", "axis", "pick")
        for target, mode in zip(targets, _array(item["modes"], len(targets))):
            _require(mode in modes and (mode != "pick" or item["fixed"]), "Invalid measure mode.")
            _measure_target(target, item["fixed"], limit)
    _measure_result(kind, item["result"], limit)
    # Fixed annotations and broken links retain the values from the last
    # successful calculation. A live one must never persist a trial density.
    if kind == "inertia" and not item["fixed"] and not item["error"]:
        _require(item["result"]["density"] == density, "Measured density does not match the Part.")
    return identifier


def _projection(record):
    _fields(record, "key geometry center", "isolated")
    _require(type(record["center"]) is bool)
    if record.get("isolated") is True:
        _require(record["key"] is None)
    else:
        _require("isolated" not in record)
        if record["key"][0] == "geometry":
            _, gid = _array(record["key"], 2)
            record["key"] = ("geometry", _integer(gid))
        else:
            record["key"] = _key(record["key"], ("edge", "point"))
    shape = record["geometry"]
    kind = shape["kind"]
    if kind in ("point", "line"):
        _fields(shape, "kind points")
        for point in _array(shape["points"], 1 if kind == "point" else 2):
            _vector(point)
    else:
        _require(kind in ("arc", "circle"))
        _fields(shape, "kind center radius" + (" start end" if kind == "arc" else ""))
        _vector(shape["center"])
        _number(shape["radius"])
        _require(shape["radius"] > 0)
        if kind == "arc":
            _number(shape["start"])
            _number(shape["end"])
            _require(0 < shape["end"] - shape["start"] < math.tau)


def _constraint(sketch, c, refs):
    _fields(c, "kind id refs", "label fixed value reference branch side flip")
    _integer(c["id"])
    c["refs"] = [tuple(_array(pair, 2)) for pair in _array(c["refs"])]
    for ref in c["refs"]:
        _integer(ref[1], 0)
        _require(ref in refs, "Missing sketch constraint reference.")
    kind = c["kind"]
    kinds = sk.check_selection(sketch, kind, c["refs"])
    if "label" in c:
        _vector(c["label"])
    if kind in ("length", "distance", "radius", "diameter", "dx", "dy", "angle"):
        _number(c["value"])
        _require(type(c.get("reference", False)) is bool)
    else:
        _require("reference" not in c and "value" not in c)
    if kind == "fix":
        _vector(c["fixed"], {"point": 2, "line": 4, "circle": 3, "arc": 5}[kinds[0]])
    if kind == "tangent" or "side" in c:
        _require(type(c["side"]) is int and c["side"] in (-1, 1))
    if kind == "tangent" and "line" not in kinds:
        _require(c["branch"] in ("external", "internal"))
    _require(type(c.get("flip", False)) is bool)


def _support(support):
    if "geometry" in support:
        _fields(support, "geometry")
        _integer(support["geometry"])
    elif "isolated" in support:
        _fields(support, "isolated")
        _frame(support["isolated"])
    elif "plane" in support:
        _fields(support, "plane")
        _require(support["plane"] in PLANES)
    else:
        _fields(support, "feature role")
        _integer(support["feature"])
        _integer(support["role"])


def _sketch(sketch):
    # Legacy single-body definitions use the implicit PartBody (ID 0).
    base = "id name support entities axis"
    current = sketch.get("version") == 2
    _fields(sketch, base + " version points next constraints" if current else base,
            "body_id external_refs" if current else "body_id")
    _support(sketch["support"])
    if sketch["axis"] is not None:
        for point in _array(sketch["axis"], 2):
            _vector(point)
    entities = _array(sketch["entities"])
    for e in entities:
        _require(_integer(e["id"]) < MAX_COUNTER, "Sketch identifier is too large.")
    if not current:
        for e in entities:
            if e["kind"] == "circle":
                _fields(e, "id kind center radius")
                _vector(e["center"])
                _number(e["radius"])
            else:
                _require(e["kind"] in ("rectangle", "profile"))
                _fields(e, "id kind points")
                for point in _array(e["points"]):
                    _vector(point)
        return
    _integer(sketch["version"])
    sketch["points"] = _table(sketch["points"])
    refs = {sk.ORIGIN, sk.H_AXIS, sk.V_AXIS}
    for pid, coords in sketch["points"].items():
        _vector(coords)
        refs.add(("p", pid))
    if "external_refs" in sketch:
        sketch["external_refs"] = _table(sketch["external_refs"])
        for rid, record in sketch["external_refs"].items():
            _projection(record)
            refs.add(("external", rid))
    points = {"point": "point", "line": "p1 p2", "circle": "center", "arc": "center"}
    for e in entities:
        kind = e["kind"]
        dimensions = {"arc": " radius start end", "circle": " radius"}.get(kind, "")
        _fields(e, "id kind " + points[kind] + dimensions, "construction axis")
        for key in points[kind].split():
            _require(_integer(e[key]) in sketch["points"], "Missing sketch point.")
        for key in dimensions.split():
            _number(e[key])
        for flag in ("construction", "axis"):
            _require(type(e.get(flag, False)) is bool)
        refs.add(("e", e["id"]))
        if kind == "arc":
            refs.update((("start", e["id"]), ("end", e["id"])))
    highest = max(i for _, i in refs)
    for c in _array(sketch["constraints"]):
        _constraint(sketch, c, refs)
        highest = max(highest, c["id"])
    _require(highest < _integer(sketch["next"]) <= MAX_COUNTER, "Invalid sketch counter.")


def _reference(ref):
    kind = ref["kind"]
    _fields(ref, "kind " + {"normal": "", "geometry": "geometry", "global": "axis", "plane": "plane", "isolated": "o d",
                            "face": "feature role", "edge": "faces", "line": "sketch_id entity_id",
                            "sketch_axis": "sketch_id axis"}[kind])
    for key in ("feature", "role", "sketch_id", "entity_id", "geometry"):
        if key in ref:
            _integer(ref[key])
    if kind == "edge":
        for pair in _array(ref["faces"], 2):
            _face(pair)
    if kind == "isolated":
        _vector(ref["o"], 3)
        _vector(ref["d"], 3)
        _require(math.hypot(*ref["d"]) >= DIST_TOL, "Invalid isolated direction.")


def region_key(value):
    """Decode a canonical region by the stable face tags of its boundary."""
    _name(value)
    prefix, separator, encoded = value.partition("/")
    _require(separator and prefix in ("target", "tool", "cavity"), "Invalid Boolean region source.")
    faces = []
    for token in encoded.split(","):
        _require(re.fullmatch("[1-9][0-9]{0,18}:(?:0|[1-9][0-9]{0,18})", token),
                 "Invalid Boolean region face.")
        feature, role = map(int, token.split(":"))
        _require(feature < MAX_COUNTER and role < 1 << 63, "Invalid Boolean region face.")
        faces.append((feature, role))
    _require(faces == sorted(set(faces)), "Invalid Boolean region order.")
    return prefix, faces


def _boolean_fields(feature, ranks):
    _fields(feature, "id name kind body_id tool_body_id keep remove fill", "role_map refine")
    _require(type(feature.get("refine", False)) is bool, "Invalid Boolean boundary cleanup setting.")
    kind, tool = feature["kind"], feature["tool_body_id"]
    if kind == "RemoveLump":
        _require(tool is None)
    else:
        _require(_integer(tool) != feature["body_id"], "A body cannot consume itself.")
    sides = {"RemoveLump": ("target",), "UnionTrim": ("target", "tool")}.get(kind, ())
    selections = set()
    for key in ("keep", "remove", "fill"):
        allowed = sides if key != "fill" else (("cavity",) if kind == "RemoveLump" else ())
        for region in _array(feature[key]):
            source, faces = region_key(region)
            _require(source in allowed and region not in selections, "Invalid Boolean region selection.")
            _require(all(fid in ranks and ranks[fid] < ranks[feature["id"]] for fid, _ in faces),
                     "A Boolean region requires earlier geometry.")
            selections.add(region)

    def tag(pair):
        fid, role = _array(pair, 2)
        _require(_integer(fid, 0) in ranks and ranks[fid] < ranks[feature["id"]]
                 or fid == 0 and role == 0, "Invalid Boolean source face.")
        return fid, _integer(role, 0)

    keys, roles = set(), set()
    for record in _array(feature.get("role_map", [])):
        _fields(record, "source neighbors role")
        neighbors = tuple(map(tag, _array(record["neighbors"])))
        key = (tag(record["source"]), neighbors)
        role = _integer(record["role"])
        _require(neighbors == tuple(sorted(set(neighbors))) and key not in keys and role not in roles,
                 "Invalid copied Boolean role.")
        keys.add(key)
        roles.add(role)


def _feature(feature, ranks):
    base = "id name kind body_id reverse angle "
    kind = feature["kind"]
    if kind == "Solid":
        _fields(feature, "id name kind body_id solid_id")
        _solid_id(feature["solid_id"])
        return
    if kind in BOOLEAN_KINDS:
        _boolean_fields(feature, ranks)
        return
    _require(type(feature["reverse"]) is bool)
    _number(feature["angle"])
    if kind == "CircularPattern":
        from .pattern import intervals
        _fields(feature, base + "seed_id axis_ref instances mode", "variable_pitch pitches role_map")
        if feature["seed_id"] is not None:
            _integer(feature["seed_id"])
            _require("role_map" not in feature)
        sources, roles = set(), set()
        for record in _array(feature.get("role_map", [])):
            _fields(record, "source role")
            source = tuple(map(_integer, _array(record["source"], 2)))
            role = _integer(record["role"])
            _require(source[0] in ranks and ranks[source[0]] < ranks[feature["id"]]
                     and source not in sources and role not in roles and role < 1 << 54,
                     "Invalid circular pattern face mapping.")
            sources.add(source)
            roles.add(role)
        intervals(feature)
        axis = feature["axis_ref"]
        if axis["kind"] == "center_axis":
            _fields(axis, "kind target")
            _fields(axis["target"], "kind body key")
            _require(axis["target"]["kind"] in ("face", "edge"))
            _measure_target(axis["target"], False, MAX_COUNTER)
        elif axis["kind"] == "sketch_circle":
            _fields(axis, "kind sketch_id entity_id")
            _integer(axis["sketch_id"])
            _integer(axis["entity_id"])
        else:
            _require(axis["kind"] in ("geometry", "global", "line", "edge", "isolated"))
            _reference(axis)
        return
    if kind in KINDS:
        ref = "direction_ref" if kind in LINEAR else "axis_ref"
        optional = ref + " limit_plane second_limit" if kind in LINEAR else ref
        _fields(feature, base + "sketch_id length through_all axis_mode", optional)
        if "second_limit" in feature:
            second = feature["second_limit"]
            _fields(second, "length through_all", "limit_plane")
            _number(second["length"])
            _require(type(second["through_all"]) is bool)
        for side, plane in planes(feature):
            _require(isinstance(plane, dict))
            _support(plane)
        _integer(feature["sketch_id"])
        _number(feature["length"])
        _require(type(feature["through_all"]) is bool)
        _require(feature["axis_mode"] in ("H", "V", "construction"))
        if ref in feature:
            _reference(feature[ref])
        return
    _require(kind in DRESS_UP_KINDS, "Unknown feature type.")
    _fields(feature, base + "targets tangent flipped radius length1 length2 mode", "role_map")
    _require(type(feature["tangent"]) is bool and feature["mode"] in ("angle", "lengths"))
    for key in ("radius", "length1", "length2"):
        _number(feature[key])
        _require(feature[key] > 0)
    for target in _array(feature["targets"]):
        _fields(target, "key first")
        target["key"] = _key(target["key"], ("edge", "face"))
        target["first"] = _face(target["first"])
        _require(target["first"] in target["key"][3], "Invalid dress-up side.")
    feature["flipped"] = [_key(key, ("edge",)) for key in _array(feature["flipped"])]
    keys, roles = set(), set()
    for record in _array(feature.get("role_map", [])):
        _fields(record, "key role")
        record["key"] = key = _key(record["key"], ("edge",))
        role = _integer(record["role"])
        _require(key not in keys and role not in roles and role < 1 << 62
                 and key[1] == feature["body_id"] and all(
                     fid in ranks and ranks[fid] < ranks[feature["id"]] for fid, _ in key[3]),
                 "Invalid copied dress-up role.")
        keys.add(key)
        roles.add(role)


def _styles(document, appearance):
    sketches = {s["id"]: s for s in document.sketches}
    for item in _array(appearance):
        _fields(item, "key properties")
        props = item["properties"]
        _fields(props, "", "color transparency")
        _require(props and re.fullmatch(r"#[0-9a-fA-F]{6}", props.get("color", "#000000")),
                 "Invalid appearance color.")
        _require(_integer(props.get("transparency", 0), 0) <= 100, "Invalid transparency.")
        key = _array(item["key"])
        styles = document.appearance
        if key[0] == "element":
            _, sid, ref = _array(key, 3)
            styles = sketches[_integer(sid)].setdefault("appearance", {})
            key = tuple(_array(ref, 2))
            _integer(key[1])
        elif key[0] in ("body", "sketch", "geometry", "group"):
            kind, ident = _array(key, 2)
            key = kind, _integer(ident, 0)
        else:
            key = _key(key, ("face", "edge", "point"))
        _require(key not in styles, "Duplicate appearance override.")
        styles[key] = props


def decode_result_appearance(appearance):
    """Restore the independent fallback solid's overrides in its local namespace."""
    document = PartDocument()
    _styles(document, _plain(appearance))
    for key in document.appearance:
        _require(key[0] == "body" or key[0] in ("edge", "face", "point")
                 and all(fid == 1 for fid, _ in key[3]), "Invalid result appearance.")
    return document.appearance


def _issue(issue, sketches, features, owner, geometry):
    _fields(issue, "id kind target label fallback projection frame")
    _name(issue["id"])
    _name(issue["label"])
    target = _integer(issue["target"])
    kind, fallback = issue["kind"], issue["fallback"]
    if kind != "projection":
        _require(issue["projection"] is None and issue["frame"] is None)
    if kind == "support" or kind in SIDES:
        if kind == "support":
            _require(target in sketches)
        else:
            _require(target in features and kind in dict(planes(features[target])))
        if fallback is not None:
            _fields(fallback, "isolated")
            _frame(fallback["isolated"])
    elif kind == "projection":
        _require(_integer(issue["projection"]) in sketches[target].get("external_refs", {}))
        if issue["frame"] is not None:
            _frame(issue["frame"])
        if fallback is not None:
            _require(fallback.get("isolated") is True)
            _projection(fallback)
    elif kind in ("direction", "axis"):
        operation = features[target]["kind"]
        _require(operation in (*KINDS, "CircularPattern") and (operation in LINEAR) == (kind == "direction"))
        if fallback is not None:
            _require(fallback["kind"] == "isolated")
            _reference(fallback)
    else:
        _require(kind == "rebuild" and fallback is None
                 and (target == owner or target in sketches or target in features or target in geometry))


def _pending(body):
    """Validate a saved repair candidate without executing its incomplete history."""
    owner, record = body["id"], body["pending"]
    _fields(record, "model appearance message issues result metrics")
    _name(record["message"])
    local = decode_pending(record["model"], record["appearance"])
    members = {b["id"] for b in local.bodies}
    _require(owner > 0 and {0, owner} <= members)
    members.remove(0)
    # A pending Boolean owns all of its operands, not unrelated live bodies.
    consumers = local.consumers()
    _require(set(consumers) == members - {owner}, "Invalid pending Boolean group.")
    ranks = local.ranks()
    local._check_operands(ranks, members)
    sketches = {s["id"]: s for s in local.sketches}
    features = {f["id"]: f for f in local.features}
    geometry = {g["id"] for g in local.geometry_features}
    groups = {g["id"] for g in local.geometry_groups}
    if geometry or groups:
        # The input geometry can refer to missing objects while awaiting
        # repair. The *ownership* tree must nevertheless be complete.
        from .geohistory import group_body
        _require(local.active_geometry_group_id in groups)
        _require(all(group_body(local, "group", i) in members for i in groups))
        _require(all(g["parent_id"] is None or "body_id" not in g for g in local.geometry_groups))
        _require(all(g["group_id"] in groups for g in local.geometry_features))
    _require(all(item.get("body_id") in members and item["body_id"] < item["id"]
                 for item in (*local.sketches, *local.features)))
    # Incomplete references may point outside this group. Input profiles
    # and dress-up targets, however, are always local to their own body.
    for feature in local.features:
        if feature["kind"] == "CircularPattern" and feature["seed_id"] is not None:
            seed = features[feature["seed_id"]]
            _require(seed["kind"] in LINEAR and seed["body_id"] == feature["body_id"]
                     and ranks[seed["id"]] < ranks[feature["id"]])
        if "sketch_id" in feature:
            sid = feature["sketch_id"]
            _require(sid in sketches and sketches[sid]["body_id"] == feature["body_id"]
                     and ranks[sid] < ranks[feature["id"]])
        for target in feature.get("targets", ()):
            _require(target["key"][1] == feature["body_id"] and all(
                fid in features and ranks[fid] < ranks[feature["id"]] for fid, _ in target["key"][3]))
    appearance_owners = {"sketch": sketches, "group": groups, "geometry": geometry}
    for kind, key, *_ in local.appearance:
        _require(key in appearance_owners.get(kind, members))
    issues = _array(record["issues"])
    _require(issues and len({issue["id"] for issue in issues}) == len(issues))
    for issue in issues:
        _issue(issue, sketches, features, owner, geometry)
    _require(len({issue_slot(i) for i in issues}) == len(issues))
    metrics = record["metrics"]
    _require((metrics is not None) == any(f["kind"] in (*KINDS, "Solid") for f in features.values()))
    if metrics is not None:
        _fields(metrics, "volume centroid bounds face_count", "solid_count void_count")
        _require(type(metrics["volume"]) in (int, float) and metrics["volume"] > 0)
        _integer(metrics["face_count"])
        _integer(metrics.get("solid_count", 1))
        _integer(metrics.get("void_count", 0), 0)
        _vector(metrics["centroid"], 3)
        for point in _array(metrics["bounds"], 2):
            _vector(point, 3)
    result = record["result"]
    if result is not None:
        _fields(result, "solid_id appearance")
        _solid_id(result["solid_id"])
        _require(metrics is not None)
        for key in decode_result_appearance(result["appearance"]):
            _require(key[1] == owner and (key[0] == "body"
                     or all(role <= metrics["face_count"] for _, role in key[3])))
    # Repair candidates reserve IDs even though they are not part of the
    # active model. Keep them disjoint from other candidates and live objects.
    legacy = (e["id"] for s in local.sketches if "version" not in s for e in s["entities"])
    return [*(members - {owner}), *sketches, *features, *groups, *geometry, *legacy]


def decode_pending(model, appearance):
    """Rehydrate only the candidate, whose missing references are resolved on repair."""
    return _decode_definition("Pending", model, appearance, None, pending=True)


def decode_document(name, model, appearance, solids=None):
    """Validate file data and reconstitute the typed model before invoking SMLib."""
    return _decode_definition(name, model, appearance, solids, pending=False)


def _construction(item):
    from .geometrydefs import METHODS, parameters
    kind, params = item["kind"], item["params"]
    _require(kind in GEOMETRY_KINDS and isinstance(params, dict))
    methods = METHODS.get(kind, {})
    method = params.get("method", next(iter(methods), None))
    allowed = set(parameters(kind, method))
    if methods:
        allowed.add("method")
    if kind == "Plane":
        allowed.add("basis_hint")
    if kind == "Point" and method in ("on_surface", "on_plane"):
        allowed.add("picked_xyz")
        if method == "on_surface":
            allowed.add("point")
    _require(params.keys() <= allowed, "Unsupported construction parameters.")
    from .geohistory import sheet_refs
    for ref in sheet_refs(params):
        _integer(ref["geometry"])
        _require(len(ref.keys() & {"edge", "face", "component"}) == 1)
        _integer(ref["face"] if "face" in ref else ref["edge"], 0)
        if "signature" in ref:
            _name(ref["signature"])
    for key, value in params.items():
        if key == "basis_hint":
            _frame(value)
        elif key == "picked_xyz":
            _vector(value, 3)
        elif key in ("symmetric", "reverse", "project", "closed", "other", "other2", "both", "keep_inputs",
                     "connectivity", "manifold", "tangency", "nearest"):
            _require(type(value) is bool)
        elif key in ("face", "solution"):
            _integer(value, 0 if key == "face" else 1)
        elif key == "mode":
            _require(value in ("all", "inner", "outer", "complete", "none", "point", "tangent"))
        elif key == "propagation":
            _require(value in ("none", "tangent"))
        elif key in ("keep", "remove"):
            for point in _array(value):
                _vector(point, 3)
        elif key == "selected":
            for choice in _array(value):
                _name(choice)
        elif key in ("elements", "projected"):
            _require(_array(value) and all(isinstance(v, (str, dict)) for v in value))
        elif key in ("points", "lines", "planes"):
            _array(value)
        elif key in ("profile", "center", "point", "origin", "plane", "line", "direction", "axis",
                     "curve", "surface", "start_tangent", "end_tangent", "upto", "target", "cutter",
                     "support", "first", "second", "source"):
            _require(isinstance(value, (str, dict, list)))
        elif key != "method":
            _number(value)


def _upgrade_group_names(document):
    """Early v6 parts used Geometry Group.N. Keep custom labels and historical IDs."""
    counters = document.name_counters
    if "Geometry Group" not in counters:
        return
    limit = counters.pop("Geometry Group")
    counters["ShapeSet"] = max(limit, counters.get("ShapeSet", 0))
    taken = {item["name"] for item in (*document.geometry_groups, *document.geometry_features,
                                        *document.bodies, *document.sketches, *document.features, *document.measures)}
    for group in document.geometry_groups:
        match = re.fullmatch(r"Geometry Group\.([1-9][0-9]*)", group["name"])
        if match and int(match[1]) <= limit:
            name = f"ShapeSet.{match[1]}"
            group["name"] = document._name("ShapeSet") if name in taken else name
            taken.add(group["name"])


def _decode_definition(name, model, appearance, solids, *, pending):
    try:
        _name(name)
        _fields(model, "bodies sketches features next_id name_counters",
                "order source_versions geometry_groups geometry_features active_geometry_group_id" if pending else
                "order tree_order measures material source_versions geometry_groups geometry_features "
                "active_geometry_group_id")
        definition = _plain(model)
        if "material" in definition:
            definition["material"] = materials.from_record(definition["material"])
        document = PartDocument(name=name, **definition)
        counters = document.name_counters
        _require(isinstance(counters, dict))
        for key, number in counters.items():
            _require(key in ("Body", "Sketch", "Solid", "CircularPattern", *KINDS, *DRESS_UP_KINDS,
                             *BOOLEAN_KINDS, *MEASURE_NAMES.values(), "Geometry Group", "ShapeSet", *GEOMETRY_KINDS))
            _integer(number, 0)
        if "order" in model:
            order = [_integer(i) for i in _array(model["order"])]
            steps = {s["id"] for s in (*document.sketches, *document.features, *document.geometry_features)}
            _require(order and len(order) == len(steps) and set(order) == steps, "Invalid history order.")
        if "tree_order" in model:
            _require(_array(model["tree_order"]), "Invalid tree order.")
            for identifier in document.tree_order:
                _integer(identifier, 0)
        ranks = document.ranks()
        feature_ranks = {f["id"]: ranks[f["id"]] for f in document.features}
        density = materials.density_for(document)
        ids = [_measure(item, document.next_id, density) for item in _array(document.measures)]
        _require(len({m["name"] for m in document.measures}) == len(ids), "Duplicate measure name.")
        for groups in (True, False):
            items = document.geometry_groups if groups else document.geometry_features
            for obj in _array(items):
                _fields(obj, "id name parent_id" if groups else "id name kind group_id params",
                        "body_id child_order" if groups else "")
                ids.append(_integer(obj["id"]))
                _name(obj["name"])
                if groups:
                    if obj["parent_id"] is not None:
                        _integer(obj["parent_id"])
                    if "body_id" in obj:
                        _integer(obj["body_id"], 0)
                    if "child_order" in obj:
                        _require(_array(obj["child_order"]), "Invalid ShapeSet order.")
                        for identifier in obj["child_order"]:
                            _integer(identifier)
                        document.group_children(obj["id"])
                else:
                    _integer(obj["group_id"])
                    _construction(obj)
        if document.active_geometry_group_id is not None:
            _integer(document.active_geometry_group_id)
        if not pending:
            validate_geometry(document)
        _upgrade_group_names(document)
        for items in (document.bodies, document.sketches, document.features):
            for obj in _array(items):
                _name(obj["name"])
                _integer(obj["id"], 0 if items is document.bodies else 1)
                ids.append(obj["id"])
                if items is document.bodies:
                    _fields(obj, "id name", "" if pending else "pending")
                    if "pending" in obj:
                        ids.extend(_pending(obj))
                else:
                    _integer(obj.get("body_id", 0), 0)
                    if items is document.sketches:
                        _sketch(obj)
                        if "version" not in obj:
                            ids.extend(e["id"] for e in obj["entities"])
                    else:
                        _feature(obj, feature_ranks)
        _require(len(ids) == len(set(ids)), "Duplicate document identifiers.")
        _require(max(ids) < _integer(document.next_id) <= MAX_COUNTER, "Invalid document counter.")
        if "source_versions" in model:
            from .codehistory import validate
            validate(document)
        _styles(document, _plain(appearance))
        if pending:
            return document
        if solids is not None:
            check_solids(solids)
            document.solids = dict(solids)
        _require(_solid_ids(document) == set(document.solids), "Missing or unused result solid data.")
        document.payload()  # Existing ID, constraint, closed profile and history-order validation.
        return document
    except (TypeError, KeyError, AttributeError, IndexError, ArithmeticError, StopIteration,
            RecursionError) as error:
        raise ValueError("Invalid Part definition or reference.") from error


def replay_signature(document):
    """Geometry alone cannot distinguish a negative operand from a positive copy."""
    order = document.step_ids()
    features = {item["id"]: item for item in document.features}
    polarity, operands, refined = {}, [], []
    for identifier in order:
        feature = features.get(identifier)
        if feature is None:
            continue
        _track_material(polarity, feature)
        if feature.get("tool_body_id") is not None:
            operands.append([identifier, feature["body_id"], feature["tool_body_id"]])
        if feature.get("refine"):
            refined.append(identifier)
    signature = dict(order=order, operands=operands, negative=sorted(i for i, sign in polarity.items() if sign))
    # Keep the original v3 signature for files predating boundary cleanup.
    if refined:
        signature["refined"] = refined
    patterns = [[fid, features[fid]["seed_id"]] for fid in order if fid in features and "seed_id" in features[fid]]
    if patterns:
        signature["patterns"] = patterns
    return signature


def uses_extended_points(document):
    """Keep Parts without references to new point types readable by earlier versions."""
    def extended(key):
        return key and key[0] == "point" and key[2] != "point"

    return (any(extended(key) for key in document.appearance)
            or any(extended(ref.get("key")) for sketch in document.sketches
                   for ref in sketch.get("external_refs", {}).values())
            or any(t["kind"] == "point" and "key" in t and t["key"][0] != "point"
                   for m in document.measures for t in m["targets"]))


def verification(snapshot, *, sharp_only=False):
    """Body-local measurements and identities, independent of display ordering."""
    records = {}
    for body_id, body in snapshot["bodies"].items():
        metrics = body["metrics"]
        if metrics is not None:
            metrics = {k: metrics[k] for k in ("volume", "centroid", "bounds", "valid", "manifold",
                                               "face_count", "solid_count", "void_count")}
        records[body_id] = {"id": body_id, "metrics": metrics, "topology": {}}
    for kind, keys in snapshot["topology_keys"].items():
        for key in sorted(key for key in keys if key is not None):
            if sharp_only and kind == "point" and key[2] != "point":
                continue
            records[key[1]]["topology"].setdefault(kind, []).append(key)
    # A sketch with no consumer has no solid metrics, and a rotation about
    # the opposite axis can still yield the same symmetric solid.
    result = {"bodies": list(records.values()), "frames": sorted(snapshot["frames"].items()),
              "resolved_refs": sorted(snapshot["resolved_refs"].items())}
    if snapshot.get("geometries"):
        result["geometries"] = _geometry_signature(snapshot)
    if not sharp_only:
        result["point_set"] = 2
    return _plain(result)


def _geometry_signature(snapshot):
    result = []
    for i, g in sorted(snapshot.get("geometries", {}).items()):
        values = []
        if frame := g.get("frame"):
            values.extend(v for axis in ("o", "u", "v") for v in frame[axis])
        for field in ("area", "radius", "length"):
            if field in g:
                values.append(g[field])
        if "point" in g:
            values.extend(g["point"])
        if "points" in g:
            path = g["points"]
            for idx in (0, len(path)//2, -1):
                values.extend(path[idx])
        if "components" in g:
            values.append(len(g["components"]))
            for component in g["components"]:
                segments = component.get("parts", [component])
                values.append(len(segments))
                for piece in segments:
                    values.append(piece.get("length", 0.))
                    path = piece.get("points", [piece.get("point")])
                    for point in (path[0], path[len(path)//2], path[-1]):
                        values.extend(point)
        if "mesh" in g:
            p = np.asarray(g["mesh"]["points"])
            values.extend(p.min(axis=0))
            values.extend(p.max(axis=0))
        result.append([i, g["kind"], values])
    return result


def _check_frames(document, snapshot, saved):
    sketches = {s["id"] for s in document.sketches}
    sweeps = {f["id"] for f in document.features if f["kind"] in (*KINDS, "CircularPattern")}
    for key, ids, fields in (("frames", sketches, "o u v"), ("resolved_refs", sweeps, "o d")):
        records = _table(saved[key])
        _require(records.keys() == ids == snapshot[key].keys(), "Missing support or direction.")
        for identifier, vectors in records.items():
            _fields(vectors, fields)
            for field, coordinates in vectors.items():
                _vector(coordinates, 3)
                current = snapshot[key][identifier][field]
                _require(np.allclose(current, coordinates, rtol=0, atol=1e-5 if field == "o" else 1e-6),
                         "A sketch support, direction or rotation axis has changed.")


def check_rebuild(document, snapshot, validation):
    """Reject a different result, including loss of an override during History setup."""
    try:
        _fields(validation, "bodies frames resolved_refs", "replay point_set geometries")
        validation = _plain(validation)
        _check_frames(document, snapshot, validation)
        current = _geometry_signature(snapshot)
        saved = _array(validation.get("geometries", []), len(current))
        _require(len(current) == len(document.geometry_features), "Missing construction geometry.")
        for old, new in zip(saved, current):
            _require(old[:2] == new[:2] and len(old[2]) == len(new[2])
                     and np.allclose(old[2], new[2], rtol=1e-6, atol=1e-5),
                     "A reference element, curve or surface changed on rebuild.")
        expected = _array(validation["bodies"], len(document.bodies))
        # Earlier Parts recorded only sharp corners. Verify exactly that set,
        # without relaxing checks on any saved face, edge or vertex.
        points = _integer(validation.get("point_set", 1))
        _require(points in (1, 2), "Unsupported point reference set.")
        actual = verification(snapshot, sharp_only=points == 1)["bodies"]
        _require(len(actual) == len(expected), "The number of bodies has changed.")
        for body, old, new in zip(document.bodies, expected, actual):
            _fields(old, "id metrics topology")
            _require(_integer(old["id"], 0) == new["id"] == body["id"]
                     and old["topology"] == new["topology"], "The rebuilt topology has changed.")
            metrics, rebuilt = old["metrics"], new["metrics"]
            if rebuilt is None:
                _require(metrics is None, "Missing solid.")
                continue
            _fields(metrics, "volume centroid bounds valid manifold face_count solid_count void_count")
            _require(metrics["valid"] is rebuilt["valid"] is True
                     and metrics["manifold"] is rebuilt["manifold"] is True,
                     "The rebuilt solid is invalid.")
            for key in ("face_count", "solid_count", "void_count"):
                _require(_integer(metrics[key], 0) == rebuilt[key], "The rebuilt solid has changed.")
            _require(type(metrics["volume"]) in (int, float)
                     and math.isclose(metrics["volume"], rebuilt["volume"], rel_tol=1e-6),
                     "The rebuilt volume has changed.")
            _vector(metrics["centroid"], 3)
            for point in _array(metrics["bounds"], 2):
                _vector(point, 3)
            for key in ("centroid", "bounds"):
                _require(np.allclose(metrics[key], rebuilt[key], rtol=0, atol=1e-5),
                         f"The rebuilt {key} has changed.")
        draft = document.clone()
        prune_appearance(draft, snapshot)
        _require(document.appearance == draft.appearance and all(
            s.get("appearance") == t.get("appearance") for s, t in zip(document.sketches, draft.sketches)),
            "A saved appearance reference is missing or ambiguous.")
    except (TypeError, KeyError, IndexError, ArithmeticError, RecursionError) as error:
        raise ValueError("Invalid Part verification data.") from error
