"""Inert source revisions attached to stable Part element IDs.

The Part definition is authoritative. Opening, inspecting, copying and undoing
a Part never parse or run Python. One accepted script can describe many outputs.
"""

from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
import json
import math
import re
from uuid import UUID, uuid4


MAX_CODE_BYTES = 16_384
_ROLE = re.compile(r"[a-zA-Z_][a-zA-Z0-9_.:-]{0,95}")
_DIGEST = re.compile(r"#[0-9a-f]{64}")
_KINDS = {1: ("sketch", "feature"), 2: ("sketch", "feature", "body", "measure")}
_KINDS[3] = (*_KINDS[2], "geometry", "group")


def _objects(document):
    return {(kind, item["id"]): item
            for kind, group in (("sketch", document.sketches), ("feature", document.features),
                                ("body", document.bodies), ("measure", document.measures),
                                ("geometry", document.geometry_features), ("group", document.geometry_groups))
            for item in group}


def _key(binding):
    return binding["kind"], binding["id"]


def _owner(kind, item):
    # A Body is its own copy unit. Measurements belong to the Part, never a
    # single Body, even when all their targets happen to be on that Body.
    if kind in ("measure", "geometry", "group"):
        return 0
    return item["id"] if kind == "body" else item.get("body_id", 0)


def _fingerprint(value):
    """Keep numeric arguments readable. Avoid duplicating whole sketch graphs."""
    if value is None or type(value) in (int, float, bool):
        return value
    text = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return "#" + sha256(text.encode()).hexdigest()


def _values(kind, item):
    from .partcodec import _plain
    if kind == "geometry":
        return {k: _fingerprint(_plain(v)) for k, v in {"kind": item["kind"], **item["params"]}.items()}
    if kind == "group":
        return {"parent_id": item["parent_id"], "body_id": item.get("body_id")}
    if kind == "body":
        # Do not include a pending body's nested source text in its fingerprint.
        return {"pending": "pending" in item}
    # Display edits (including moving a dimension label) do not edit the design.
    ignored = {"id", "body_id", "name", "next", "appearance", "role_map"}
    if kind == "measure":
        # Recomputed readings and annotation placement are not input edits.
        ignored.update(("result", "error", "offset", "hidden"))
    values = {k: v for k, v in item.items() if k not in ignored}
    if "constraints" in item:
        values["constraints"] = []
        for c in item["constraints"]:
            definition = {k: v for k, v in c.items() if k != "label"}
            if "value" in definition:
                values[f"d{c['id']}"] = definition.pop("value")
            values["constraints"].append(definition)
    if "entities" in item:
        values["entities"] = [e["id"] for e in item["entities"]]
        for e in item["entities"]:
            values[f"e{e['id']}"] = e
    for name in ("points", "external_refs"):
        if name in values:
            values[name] = sorted(values[name].items())
    return {k: _fingerprint(_plain(v)) for k, v in values.items()}


def _require(condition):
    if not condition:
        raise ValueError("Invalid Python source version or element binding.")


def _check_version(source, document, objects, *, live=False):
    _require(isinstance(source, dict) and set(source) == {
        "source_id", "version", "api_version", "origin", "code", "bindings", "outputs", "partial"})
    _require(isinstance(source["source_id"], str) and str(UUID(source["source_id"])) == source["source_id"])
    _require(type(source["version"]) is int and 0 < source["version"] < 2**63)
    api = source["api_version"]
    _require(type(api) is int and api in _KINDS)
    _require(source["origin"] in ("ai", "python") and type(source["partial"]) is bool)
    code = source["code"]
    _require(isinstance(code, str) and code.strip() and "\0" not in code
             and len(code.encode()) <= MAX_CODE_BYTES)
    lines = len(code.splitlines())
    _require(isinstance(source["bindings"], list) and 0 < len(source["bindings"]) <= 4096)
    keys = set()
    for binding in source["bindings"]:
        _require(isinstance(binding, dict) and set(binding) == {"kind", "id", "line", "role"})
        _require(binding["kind"] in _KINDS[api] and type(binding["id"]) is int
                 and (0 if binding["kind"] == "body" else 1) <= binding["id"] < document.next_id
                 and type(binding["line"]) is int
                 and 0 < binding["line"] <= lines and isinstance(binding["role"], str)
                 and _ROLE.fullmatch(binding["role"]))
        keys.add(_key(binding))
    _require(isinstance(source["outputs"], list) and len(source["outputs"]) == len(keys))
    for output in source["outputs"]:
        _require(isinstance(output, dict) and set(output) == {"kind", "id", "body_id", "values"})
        key = _key(output)
        _require(type(output["id"]) is int and key in keys and type(output["body_id"]) is int
                 and 0 <= output["body_id"] < document.next_id)
        keys.remove(key)
        if key[0] in ("body", "measure", "geometry", "group"):
            _require(output["body_id"] == _owner(key[0], output))
        # Deleted outputs are retained for provenance, never rebound by name.
        if key in objects:
            _require(_owner(key[0], objects[key]) == output["body_id"])
        else:
            _require(not live and all((kind, key[1]) not in objects for kind in _KINDS[3]))
        _require(isinstance(output["values"], dict) and output["values"])
        for name, value in output["values"].items():
            _require(isinstance(name, str) and _ROLE.fullmatch(name)
                     and (value is None or type(value) is bool
                          or type(value) in (int, float) and math.isfinite(value)
                          or isinstance(value, str) and _DIGEST.fullmatch(value)))


def validate(document):
    """Check the inert records before passing a loaded Part to the kernel."""
    objects = _objects(document)
    versions = {}
    _require(isinstance(document.source_versions, list))
    for source in document.source_versions:
        _check_version(source, document, objects)
        ident = source["source_id"]
        _require(source["version"] > versions.get(ident, 0))
        versions[ident] = source["version"]


def _retain_manual(baseline, before, after, key, changed):
    """Carry hand edits through a script edit that leaves those fields alone."""
    prefix = {"sketch": "k", "geometry": "g"}.get(key[0], "f") + str(key[1]) + "."
    for field in before.keys() | baseline.keys():
        if prefix + field in changed or before.get(field) != after.get(field):
            continue
        if field in baseline:
            after[field] = baseline[field]
        else:
            after.pop(field, None)


def add_version(history, document, source):
    """Append a version only to the resolved, uncommitted candidate."""
    ident = source.get("source_id")
    previous = None
    if ident is not None:
        previous = next((s for s in reversed(history.document.source_versions)
                         if s["source_id"] == ident), None)
        if not previous or source.get("version", previous["version"]) != previous["version"]:
            raise ValueError("The Python source has changed. Reopen it before rebuilding.")
        if previous["partial"]:
            raise ValueError("This copy contains only part of the source outputs.")
    else:
        ident = str(uuid4())
    # Undo followed by a new commit must not reuse a discarded version number.
    number = previous["version"] if previous else 0
    if previous:
        for op in history.session.operations:
            for sid, n in op.get("source_versions", ()):
                if sid == ident:
                    number = max(number, n)
    objects = _objects(document)
    old = _objects(history.document)
    baseline = {_key(o): o["values"] for o in previous["outputs"]} if previous else {}
    bindings = deepcopy(source["bindings"])
    keys = list(dict.fromkeys(map(_key, bindings)))
    if previous and set(keys) != baseline.keys():
        raise ValueError("Rebuild must keep the original source outputs.")
    outputs = []
    changed = set(source.get("changed", ()))
    for key in keys:
        if key not in objects or previous and key not in old:
            raise ValueError("A Python source output is missing.")
        item = objects[key]
        values = _values(key[0], item)
        if previous:
            _retain_manual(baseline[key], _values(key[0], old[key]), values, key, changed)
        outputs.append(dict(kind=key[0], id=key[1], body_id=_owner(key[0], item), values=values))
    api = 3 if any(k[0] in ("geometry", "group") for k in keys) else 2
    record = dict(source_id=ident, version=number + 1, api_version=api, code=source["code"],
                  origin=source["origin"], bindings=bindings, outputs=outputs, partial=False)
    _check_version(record, document, objects, live=True)
    document.source_versions.append(record)


def _public(source):
    return {k: deepcopy(v) for k, v in source.items() if k not in ("outputs", "partial")}


def _difference(field, before, after):
    label = f"Dimension {field[1:]}" if re.fullmatch(r"d\d+", field) else field
    if type(before) in (int, float) and type(after) in (int, float):
        return f"{label} {before:g} → {after:g}"
    return label


def _missing_roles(bindings, objects):
    """An edited sketch may survive even when its original dimension is gone."""
    available = {}
    for binding in bindings:
        key = _key(binding)
        role, _, ident = binding["role"].partition(":")
        if key[0] == "sketch" and key in objects and ident.isdecimal():
            entity_roles = ("line", "circle", "arc", "rectangle", "axis", "point", "profile")
            collection = "entities" if role in entity_roles else "constraints"
            if (key, collection) not in available:
                available[key, collection] = {i["id"] for i in objects[key].get(collection, ())}
            if int(ident) not in available[key, collection]:
                yield f"{objects[key]['name']} — {role} ID {ident} is missing."


def sources(history, key=None):
    """Return detached, newest-first views of sources for a Part or tree item."""
    document = history.document
    versions = defaultdict(list)
    for source in reversed(document.source_versions):
        versions[source["source_id"]].append(source)
    counts = Counter(_key(o) for group in versions.values() for o in group[0]["outputs"])
    objects = _objects(document)
    results = []
    for source, *previous in versions.values():
        outputs = source["outputs"]
        if key and key[0] != "part" and not any(
                key == _key(o) or (o["kind"] in ("feature", "sketch") and key == ("body", o["body_id"]))
                for o in outputs):
            continue
        missing, mixed, changes = source["partial"], False, []
        if missing:
            changes.append("Only some of this script's outputs were copied.")
        for reason in _missing_roles(source["bindings"], objects):
            missing = True
            changes.append(reason)
        for output in outputs:
            ref = _key(output)
            item = objects.get(ref)
            if item is None:
                missing = True
                changes.append(f"{ref[0].title()} ID {ref[1]} is missing.")
                continue
            if counts[ref] > 1:
                mixed = True
                changes.append(f"{item['name']} is linked to multiple sources.")
            before, now = output["values"], _values(ref[0], item)
            fields = [_difference(k, before.get(k), now.get(k)) for k in sorted(before.keys() | now.keys())
                      if before.get(k) != now.get(k)]
            if fields:
                changes.append(item["name"] + " — " + ", ".join(fields))
                mixed |= bool(previous)
        status = ("Out of Sync" if missing else "Mixed" if mixed else
                  "Manually Modified" if changes else "Original")
        results.append(dict(_public(source), status=status, changes=changes,
                            previous=[_public(row) for row in previous]))
    return results


def transfer(source, destination, ids=None, *, exclude_bodies=(), exclude_ids=()):
    """Scope the clipboard or remap a pasted group once per shared source."""
    if not source.source_versions:
        return []
    old, new = _objects(source), _objects(destination)
    new_ids = {}
    copied = []
    for row in source.source_versions:
        if exclude_bodies or exclude_ids:
            # Moving an unresolved paste into its pending body must leave any
            # unrelated provenance intact, including previously deleted items.
            # ShapeSet outputs carry the part-level owner 0 irrespective of
            # a group's location. Remove those by their actual element IDs.
            selected = [o for o in row["outputs"] if o["body_id"] not in exclude_bodies
                        and o["id"] not in exclude_ids]
        else:
            selected = [o for o in row["outputs"] if _key(o) in old and
                        (_key(o) in new if ids is None else o["id"] in ids)]
        if not selected:
            continue
        keys = {_key(o) for o in selected}
        out = dict(row, partial=row["partial"] or len(selected) != len(row["outputs"]),
                   outputs=deepcopy(selected),
                   bindings=[b.copy() for b in row["bindings"] if _key(b) in keys])
        if ids is not None:
            out["source_id"] = new_ids.setdefault(row["source_id"], str(uuid4()))
            for binding in out["bindings"]:
                binding["id"] = ids[binding["id"]]
            for output in out["outputs"]:
                key = _key(output)
                output["id"] = ids[key[1]]
                target = new[_key(output)]
                values = _values(key[0], target)
                _retain_manual(output["values"], _values(key[0], old[key]), values, key, ())
                output.update(body_id=_owner(key[0], target), values=values)
        copied.append(out)
    return copied
