"""Part identity and change records survive saving and branching undo history."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
import json
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from . import __version__, materials
from .reports.library import Library as ReportLibrary, owners as report_owners
from .pyscript.library import ScriptLibrary, owners as script_owners
from .video import persistence as cameras

if TYPE_CHECKING:
    from .storage import FileStamp


def _id():
    return str(uuid4())


def _now():
    return datetime.now(UTC).isoformat()


def _objects(document):
    """Use the same JSON types for change records as for the live definition."""
    from .partcodec import encode_document
    model, appearance = encode_document(document, include_sources=False)
    objects = {}
    for kind, collection in (("body", "bodies"), ("sketch", "sketches"),
                             ("feature", "features"), ("measure", "measures"),
                             ("geometry", "geometry_features"), ("group", "geometry_groups")):
        for item in model.get(collection, ()):
            if kind == "body" and "pending" in item:
                # Pending payloads also contain their own model. Keep Python
                # text out of the change log and of later As Result repairs.
                item["pending"]["model"].pop("source_versions", None)
            objects[kind, item["id"]] = item
    for item in appearance:
        objects["appearance", json.dumps(item["key"])] = item["properties"]
    if "material" in model:
        objects["material", 0] = model["material"]
    if "order" in model:
        objects["history", 0] = {"order": model["order"]}
    if "tree_order" in model or document.geometry_groups:
        # Nested siblings follow geometry_groups list order. Log these too,
        # since moving siblings does not change the parent IDs themselves.
        roots = model.get("tree_order") or document._tree_members()
        nested = [g["id"] for g in document.geometry_groups
                  if g["parent_id"] is not None or "body_id" in g]
        objects["tree", 0] = {"order": [*roots, *nested]}
    return objects


def _design(fields):
    # The placement of dimension text is independent of its driving value.
    if fields is None:
        return None
    result = {k: v for k, v in fields.items() if k not in ("name", "next", "group_id")}
    if "constraints" in result:
        result["constraints"] = [{k: v for k, v in c.items() if k != "label"}
                                 for c in result["constraints"]]
    return result


def _changes(previous, current):
    old, new = _objects(previous), _objects(current)
    targets = []
    changed = False
    for kind, key in sorted(old.keys() | new.keys()):
        before, after = old.get((kind, key)), new.get((kind, key))
        if before == after:
            continue
        if before is None:
            change = "create"
        elif after is None:
            change = "delete"
        else:
            change = "update"
            # Retain each material's full properties and source together even
            # if the installed library changes or the material is removed.
            if kind != "material":
                fields = {k for k in before.keys() & after.keys() if before[k] == after[k]}
                before = {k: v for k, v in before.items() if k not in fields}
                after = {k: v for k, v in after.items() if k not in fields}
        target = {"kind": kind, "change": change, "before": before, "after": after}
        if kind == "appearance":
            target["key"] = json.loads(key)
        else:
            target["id"] = key
            # Non-geometric changes do not invalidate assembly references.
            if kind not in ("measure", "material", "group", "tree"):
                changed |= _design(before) != _design(after)
        targets.append(target)
    return targets, changed


def _sketch_ids(fields):
    # All four collections share one numeric namespace within a sketch.
    ids = {obj["id"] for key in ("entities", "constraints") for obj in fields.get(key, [])}
    ids.update(i for key in ("points", "external_refs") for i, _ in fields.get(key, []))
    return ids


@dataclass
class DocumentSession:
    """State outside Undo. Only the model revision travels with each undo entry."""
    document_id: str = field(default_factory=_id)
    model_revision: str = field(default_factory=_id)
    save_revision: str | None = None
    created_at: str = field(default_factory=_now)
    path: Path | None = None
    stamp: "FileStamp | None" = None
    source: dict = field(default_factory=dict)
    operations: list = field(default_factory=list)
    next_id: int = 1
    sketch_next: dict = field(default_factory=dict)

    def remember_ids(self, document):
        self.next_id = max(self.next_id, document.next_id)
        for sketch in document.sketches:
            if "next" in sketch:
                sid = sketch["id"]
                self.sketch_next[sid] = max(self.sketch_next.get(sid, 1), sketch["next"])

    def record(self, action, previous, current, revision=None, *, scripts_only=False):
        targets, changed = ([], False) if scripts_only else _changes(previous, current)
        if revision is None:
            # A caller using a stale clone instead of History.draft() must
            # never silently retarget a reference to a different object.
            for target in targets:
                if target["kind"] in ("appearance", "history", "tree", "material"):
                    continue
                ident = target["id"]
                if target["change"] == "create" and ident < self.next_id:
                    raise ValueError("This change would reuse a document ID.")
                if target["kind"] == "sketch" and target["change"] == "update":
                    added = _sketch_ids(target["after"]) - _sketch_ids(target["before"])
                    if added and min(added) < self.sketch_next.get(ident, 1):
                        raise ValueError("This change would reuse a sketch ID.")
            revision = _id() if changed else self.model_revision
        operation = {
            "operation_id": _id(), "at": _now(), "actor": "user", "action": action,
            "before": self.model_revision, "after": revision, "targets": targets,
        }
        # Keep code out of the operation log, including for deleted scripts.
        old, new = previous.scripts.items, current.scripts.items
        touched = sorted(uid for uid in old.keys() | new.keys() if old.get(uid) != new.get(uid))
        if touched:
            operation["script_ids"] = touched
        if previous.reports != current.reports:
            operation["reports_changed"] = True
        if previous.camera_paths != current.camera_paths:
            operation["camera_paths_changed"] = True
        if not scripts_only and action == "commit" and current.source_versions:
            known = {(s["source_id"], s["version"]) for s in previous.source_versions}
            added = [[s["source_id"], s["version"]] for s in current.source_versions
                     if (s["source_id"], s["version"]) not in known]
            if added:
                # Link all shared outputs to one operation. A code-only edit
                # does not invalidate the design revision used by assemblies.
                operation["source_versions"] = added
        self.operations.append(operation)
        self.model_revision = revision


def _requires_v2(model, operations):
    # Even after Undo, the log can contain a detached solid's ID or a
    # pending repair. Its BRep bytes belong only to live definitions.
    def extended(item):
        return item and ("pending" in item or "role_map" in item or "solid_id" in item
                         or item.get("kind") == "Solid")

    return ("Solid" in model["name_counters"]
            or any(extended(item) for collection in ("bodies", "features") for item in model[collection])
            or any(extended(target[side]) for op in operations for target in op["targets"]
                   for side in ("before", "after")))


def _requires_v7(model, operations):
    """Mixed ShapeSet ordering, derived curves and references to partial results."""
    from .geohistory import OPERATIONS

    def new_reference(value):
        if isinstance(value, dict):
            geometry = "geometry" in value or value.get("kind") == "geometry"
            if geometry and value.keys() & {"component", "edge", "signature"}:
                return True
            if value.get("kind") == "geometry" and "face" in value:
                return True
            return "solid" in value or any(new_reference(v) for v in value.values())
        return isinstance(value, list) and any(new_reference(v) for v in value)

    def extended(item):
        if not item:
            return False
        params = item.get("params", {})
        return ("child_order" in item or item.get("kind") in OPERATIONS
                or "elements" in params or "propagation" in params
                or new_reference(params) or new_reference(item.get("targets")))

    def expanded(definition):
        return (bool(definition["name_counters"].keys() & OPERATIONS)
                or any(extended(item) for collection in ("measures", "geometry_groups", "geometry_features")
                       for item in definition.get(collection, ())))

    return (expanded(model)
            or any(expanded(b["pending"]["model"]) for b in model["bodies"] if "pending" in b)
            or any(extended(t["before"]) or extended(t["after"])
                   for op in operations for t in op["targets"] if t["kind"] in ("group", "geometry", "measure")))


def _schema_version(model, operations, validation):
    """Old readers may only rebuild single connected, positive bodies in ID order."""
    from .document import BOOLEAN_KINDS, MEASURE_NAMES
    from .geohistory import KINDS as GEOMETRY_KINDS

    def custom_density(item):
        result = item and item.get("result")
        return result and "density" in result and result["density"] != materials.DEFAULT_DENSITY

    def extended_limits(item):
        return item and ("limit_plane" in item or "second_limit" in item or
                         "pending" in item and any(extended_limits(f) for f in item["pending"]["model"]["features"]))

    if (any(extended_limits(item) for item in (*model["features"], *model["bodies"]))
            or any(extended_limits(t["before"]) or extended_limits(t["after"])
                   for op in operations for t in op["targets"] if t["kind"] in ("feature", "body"))):
        return 11

    # A fixed measure may still carry a material density after the original
    # material or even the measurement itself is removed from the live Part.
    if ("material" in model or any(custom_density(m) for m in model.get("measures", ()))
            or any(t["kind"] == "material" or t["kind"] == "measure"
                   and (custom_density(t["before"]) or custom_density(t["after"]))
                   for op in operations for t in op["targets"])):
        return 10

    def construction(definition):
        return ("tree_order" in definition or "geometry_groups" in definition or "geometry_features" in definition
                or set(("Geometry Group", "ShapeSet", *GEOMETRY_KINDS)).intersection(definition["name_counters"])
                or any("geometry" in s["support"] or any(
                    (r.get("key") or [None])[0] == "geometry" for _, r in s.get("external_refs", [])
                ) for s in definition["sketches"])
                or any((f.get(key) or {}).get("kind") == "geometry" for f in definition["features"]
                       for key in ("direction_ref", "axis_ref")))

    def patterns(definition):
        return ("CircularPattern" in definition["name_counters"]
                or any(f["kind"] == "CircularPattern" for f in definition["features"]))

    def extended_pattern(item):
        # Updates in the change log only contain fields which changed.
        return item and ("variable_pitch" in item or "pitches" in item
                         or ("seed_id" in item and item["seed_id"] is None))

    def extended_pending(item):
        if not item or "pending" not in item:
            return False
        definition = item["pending"]["model"]
        return ("geometry_groups" in definition or
                any(extended_pattern(f) for f in definition["features"]))

    if (any(extended_pattern(f) for f in model["features"]) or any(extended_pending(b) for b in model["bodies"])
            or any(extended_pattern(item) if t["kind"] == "feature" else extended_pending(item)
                   for op in operations for t in op["targets"] if t["kind"] in ("feature", "body")
                   for item in (t["before"], t["after"]))):
        return 9
    if (patterns(model) or any(patterns(b["pending"]["model"]) for b in model["bodies"] if "pending" in b)
            or any(item and item.get("kind") == "CircularPattern"
                   for op in operations for t in op["targets"] if t["kind"] == "feature"
                   for item in (t["before"], t["after"]))):
        return 8
    if _requires_v7(model, operations):
        return 7
    if (construction(model)
            or any(construction(b["pending"]["model"]) for b in model["bodies"] if "pending" in b)
            or any(t["kind"] in ("geometry", "group", "tree") for op in operations for t in op["targets"])):
        return 6
    if ("source_versions" in model or any("source_versions" in op for op in operations)
            or any("source_versions" in b["pending"]["model"] for b in model["bodies"] if "pending" in b)):
        return 5
    if ("measures" in model or set(MEASURE_NAMES.values()).intersection(model["name_counters"])
            or any(t["kind"] == "measure" for op in operations for t in op["targets"])):
        return 4

    def extended(definition):
        if "order" in definition or set(BOOLEAN_KINDS).intersection(definition["name_counters"]):
            return True
        first = {}
        for feature in sorted(definition["features"], key=lambda f: f["id"]):
            if feature["kind"] in BOOLEAN_KINDS:
                return True
            first.setdefault(feature["body_id"], feature["kind"])
        return any(kind in ("Pocket", "Groove") for kind in first.values())

    def new_item(item):
        if not item:
            return False
        if "tool_body_id" in item or item.get("kind") in BOOLEAN_KINDS:
            return True
        pending = item.get("pending")
        return pending and (extended(pending["model"]) or "solid_count" in (pending["metrics"] or {}))

    if (extended(model) or any(new_item(b) for b in model["bodies"])
            or any((b["metrics"] or {}).get("solid_count", 1) > 1 for b in validation["bodies"])
            or any(t["kind"] == "history" or new_item(t["before"]) or new_item(t["after"])
                   for op in operations for t in op["targets"])):
        return 3
    return 2 if _requires_v2(model, operations) else 1


def prepare_save(history, path: Path, view_state: dict, *, include_scripts=True):
    """Capture a proposed save. Cancellation or I/O failure leaves the session intact."""
    from .partcodec import encode_document, replay_signature, uses_extended_points, verification
    session = history.session
    now = _now()
    fork = session.path is not None and path != session.path
    source = session.source
    if fork:
        source = {"source_document_id": session.document_id,
                  "source_save_revision": session.save_revision}
    header = {
        "kind": "Part", "name": history.document.name if session.path == path else path.stem,
        "document_id": _id() if fork else session.document_id, "save_revision": _id(),
        "model_revision": session.model_revision, "updated_at": now,
        "created_at": now if fork else session.created_at, **source,
    }
    model, appearance = encode_document(history.document)
    if history.document.geometry_groups:
        view_state = dict(view_state, work_kind=history.work_object[0])
    validation = verification(history.snapshot, sharp_only=not uses_extended_points(history.document))
    scripts = history.document.scripts if include_scripts else None
    reports = history.document.reports if include_scripts else None
    paths = history.document.camera_paths if include_scripts else ()
    cameras.validate(paths, "part")
    operations = list(session.operations)
    if not paths:
        operations = [{k: v for k, v in op.items() if k != "camera_paths_changed"}
                      if "camera_paths_changed" in op else op for op in operations]
    if not reports:
        operations = [{k: v for k, v in op.items() if k != "reports_changed"}
                      if "reports_changed" in op else op for op in operations]
    if reports or paths:
        reports.validate(report_owners(history.document))
        scripts.validate(script_owners(history.document))
        version = 15 if paths else 14
    elif scripts:
        scripts.validate(script_owners(history.document))
        version = 13 if scripts.extended else 12
    else:
        # Keep the old file format for script-free Parts and simulation inputs.
        operations = [{k: v for k, v in op.items() if k != "script_ids"} if "script_ids" in op else op
                      for op in operations]
        version = _schema_version(model, operations, validation)
    if version >= 3:
        validation["replay"] = replay_signature(history.document)
    return {
        "document": header,
        "metadata": {
            "schema_version": version, "api_version": 1, "app_version": __version__,
            "kernel_commit": history.snapshot["kernel_commit"],
            "units": "mm", "angles": "degrees", "coordinates": "right-handed",
            "allocation": {"next_id": session.next_id,
                           "sketch_next": [[k, v] for k, v in sorted(session.sketch_next.items())]},
        },
        "model": model, "appearance": appearance, "view_state": view_state,
        "operations": operations, "validation": validation,
        **({"solids": dict(history.document.solids)} if version >= 2 else {}),
        **({"scripts": scripts.copy()} if version >= 12 else {}),
        **({"reports": reports.copy()} if version >= 14 else {}),
        **({"camera_paths": paths} if paths else {}),
    }


def _bind(session, path, record, stamp):
    header = record["document"]
    session.path = path
    session.stamp = stamp
    session.document_id = header["document_id"]
    session.created_at = header["created_at"]
    session.save_revision = header["save_revision"]
    session.model_revision = header["model_revision"]
    session.source = {k: header[k] for k in ("source_document_id", "source_save_revision") if k in header}


def mark_saved(history, path: Path, record: dict, stamp):
    """Run after successful replacement. Keep document identity for sketch visibility."""
    _bind(history.session, path, record, stamp)
    history.document.name = record["document"]["name"]
    history.initial = history.document.clone()


def restore_history(document, snapshot, path: Path, record: dict, stamp):
    """Adopt a validated and rebuilt file with a fresh local undo stack."""
    from .document import History
    history = History(document, snapshot)
    session = history.session
    _bind(session, path, record, stamp)
    session.operations = list(record["operations"])
    allocation = record["metadata"]["allocation"]
    session.next_id = allocation["next_id"]
    session.sketch_next = dict(allocation["sketch_next"])
    return history


def _timestamp(value):
    return isinstance(value, str) and datetime.fromisoformat(value).tzinfo is not None


def _valid_id(value):
    return isinstance(value, str) and value == str(UUID(value))


def _validate_record(record):
    from .partcodec import MAX_COUNTER
    from .storage import SCHEMA_VERSION
    header, info = record["document"], record["metadata"]
    if (header["kind"] != "Part" or not isinstance(header["name"], str) or not header["name"].strip()
            or not all(_valid_id(header[k]) for k in ("document_id", "save_revision", "model_revision"))
            or not all(_timestamp(header[k]) for k in ("created_at", "updated_at"))):
        raise ValueError("Invalid Part identity or date.")
    if "source_document_id" in header or "source_save_revision" in header:
        if (not _valid_id(header["source_document_id"]) or not _valid_id(header["source_save_revision"])
                or header["source_document_id"] == header["document_id"]):
            raise ValueError("Invalid source document identity.")
    if (type(info["schema_version"]) is not int or not 1 <= info["schema_version"] <= SCHEMA_VERSION
            or info["api_version"] != 1 or info["units"] != "mm"
            or info["angles"] != "degrees" or info["coordinates"] != "right-handed"
            or not all(isinstance(info[k], str) and info[k] for k in ("kernel_commit", "app_version"))):
        raise ValueError("Unsupported Part metadata, units or coordinate system.")
    if (("scripts" in record) != (info["schema_version"] >= 12)
            or "scripts" in record and (not isinstance(record["scripts"], ScriptLibrary)
                                        or not record["scripts"] and info["schema_version"] < 14)):
        raise ValueError("Invalid Python Scripts section in Part.")
    if (("reports" in record) != (info["schema_version"] >= 14)
            or "reports" in record and (not isinstance(record["reports"], ReportLibrary)
                                       or not record["reports"] and info["schema_version"] == 14)):
        raise ValueError("Invalid reports section in Part.")
    if (("camera_paths" in record) != (info["schema_version"] >= 15)
            or "camera_paths" in record and not record["camera_paths"]):
        raise ValueError("Invalid camera paths section in Part.")
    cameras.validate(record.get("camera_paths", ()), "part")
    allocation = info["allocation"]
    limit, pairs = allocation["next_id"], allocation["sketch_next"]
    if (type(limit) is not int or not 1 <= record["model"]["next_id"] <= limit <= MAX_COUNTER
            or not isinstance(pairs, list) or not all(isinstance(p, list) and len(p) == 2 for p in pairs)):
        raise ValueError("Invalid document ID allocation.")
    floors = dict(pairs)
    if (len(floors) != len(pairs) or any(type(s) is not int or not 0 < s < limit or
                                         type(n) is not int or not 0 < n <= MAX_COUNTER for s, n in pairs)
            or any(sketch.get("next", 0) > floors.get(sketch["id"], 0)
                   for sketch in record["model"]["sketches"])):
        raise ValueError("Invalid sketch ID allocation.")

    operations = record["operations"]
    if not isinstance(operations, list):
        raise ValueError("Invalid change log.")
    previous = None
    ids = set()
    source_numbers = {}
    for op in operations:
        if (not _valid_id(op["operation_id"]) or op["operation_id"] in ids
                or not _timestamp(op["at"]) or op["actor"] != "user"
                or op["action"] not in ("commit", "undo", "redo")
                or not _valid_id(op["before"]) or not _valid_id(op["after"])
                or previous is not None and op["before"] != previous
                or not isinstance(op["targets"], list)):
            raise ValueError("Invalid change history.")
        ids.add(op["operation_id"])
        previous = op["after"]
        if "reports_changed" in op and (info["schema_version"] < 14 or op["reports_changed"] is not True):
            raise ValueError("Invalid report operation.")
        if "camera_paths_changed" in op and (info["schema_version"] < 15 or op["camera_paths_changed"] is not True):
            raise ValueError("Invalid camera path operation.")
        if "script_ids" in op:
            touched = op["script_ids"]
            if (info["schema_version"] < 12 or not isinstance(touched, list) or not touched
                    or not all(_valid_id(uid) for uid in touched) or touched != sorted(set(touched))):
                raise ValueError("Invalid Python Scripts operation.")
        if "source_versions" in op:
            links = op["source_versions"]
            if op["action"] != "commit" or not isinstance(links, list) or not links:
                raise ValueError("Invalid Python source operation.")
            for link in links:
                if (not isinstance(link, list) or len(link) != 2 or not _valid_id(link[0])
                        or type(link[1]) is not int or not source_numbers.get(link[0], 0) < link[1] < 2**63):
                    raise ValueError("Invalid Python source link.")
                source_numbers[link[0]] = link[1]
        for target in op["targets"]:
            kind = target["kind"]
            if kind == "appearance":
                if not isinstance(target["key"], list):
                    raise ValueError("Invalid appearance change.")
            elif kind in ("history", "tree", "material"):
                if type(target["id"]) is not int or target["id"] != 0:
                    raise ValueError(f"Invalid {kind} change.")
            elif (kind not in ("body", "feature", "sketch", "measure", "group", "geometry") or type(target["id"]) is not int
                  or not (0 if kind == "body" else 1) <= target["id"] < limit):
                raise ValueError("Invalid object in change history.")
            change = target["change"]
            if change not in ("create", "update", "delete"):
                raise ValueError("Unknown change in Part history.")
            for side, absent in (("before", "create"), ("after", "delete")):
                value = target[side]
                if change == absent:
                    if value is not None:
                        raise ValueError("Unexpected values in change history.")
                elif not isinstance(value, dict):
                    raise ValueError("Missing values in change history.")
                elif kind == "material":
                    materials.from_record(value)
                elif kind in ("history", "tree"):
                    order = value["order"]
                    if (not isinstance(order, list) or kind == "tree" and order[:1] != [0]
                            or not all(type(i) is int and (0 if kind == "tree" else 1) <= i < limit for i in order)
                            or len(set(order)) != len(order)):
                        raise ValueError(f"Invalid {kind} order in change record.")
                elif kind == "sketch" and value.get("next", 0) > floors.get(target["id"], 0):
                    raise ValueError("A sketch ID in change history could be reused.")
    if previous is not None and previous != header["model_revision"]:
        raise ValueError("The latest change does not match the saved model revision.")
    required = _schema_version(record["model"], operations, record["validation"])
    if info["schema_version"] < required:
        raise ValueError(f"The saved Part needs version {required}.")


def validate_record(record):
    """Validate Part metadata and inert operation records. Never replay saved operations."""
    try:
        _validate_record(record)
    except (KeyError, TypeError, OverflowError, AttributeError) as error:
        raise ValueError("Invalid or missing Part metadata or change history.") from error
