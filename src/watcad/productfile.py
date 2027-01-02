"""SQLite .watProduct v1–v5. Part geometry stays in the referenced source files."""

from contextlib import closing, contextmanager
from copy import deepcopy
import math
import os
from pathlib import Path
import sqlite3
from uuid import UUID, uuid4

import numpy as np

from . import __version__
from .product import ProductDocument, ProductHistory, ROOT
from .pyscript import library
from .reports import persistence as reports
from .session import _now
from .storage import (APPLICATION_ID, MAX_BYTES, FileStamp, StorageError, _check_path, _decode,
                      _encode, _reader, _write_checked)
from .viewdata import VIEW_MODES
from .video import persistence as cameras


SCHEMA_VERSION = 5
_FIELDS = ("kind", "document_id", "model_revision", "save_revision", "name", "created_at", "updated_at")
_SECTIONS = ("metadata", "model", "view_state")
_SCHEMA = (
    "CREATE TABLE document (id INTEGER PRIMARY KEY CHECK(id=1), "
    + ", ".join(f"{key} TEXT NOT NULL" for key in _FIELDS) + ", extra TEXT NOT NULL) STRICT",
    *(f"CREATE TABLE {key} (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL) STRICT" for key in _SECTIONS),
    'CREATE TABLE "references" (reference_id TEXT PRIMARY KEY, document_id TEXT NOT NULL, '
    'relative_path TEXT NOT NULL, model_revision TEXT NOT NULL) STRICT',
    "CREATE TABLE operations (position INTEGER PRIMARY KEY, operation_id TEXT UNIQUE NOT NULL, "
    "payload TEXT NOT NULL) STRICT",
)
_SCHEMAS = {1: _SCHEMA, 2: _SCHEMA + library.LEGACY_SCHEMA, 3: _SCHEMA + library.SCHEMA,
            4: _SCHEMA + library.SCHEMA + reports.SCHEMA}
_SCHEMAS[5] = _SCHEMAS[4] + cameras.SCHEMA


@contextmanager
def _errors(action):
    try:
        yield
    except StorageError:
        raise
    except OSError as exc:
        raise StorageError(f"Could not {action} the Product. {exc.strerror or exc}") from exc
    except (sqlite3.Error, ValueError, TypeError, KeyError, IndexError, AttributeError,
            RecursionError, OverflowError) as exc:
        raise StorageError(f"Could not {action} the Product. Invalid or damaged WATCAD data.") from exc


def _validate_view(doc, view):
    if (not isinstance(view, dict) or view.get("style", "edges") not in VIEW_MODES
            or doc.node(view.get("active_id", ROOT))["kind"] != "Internal"):
        raise StorageError("Invalid work Product or display style.")
    camera = view.get("camera", {})
    if not isinstance(camera, dict):
        raise StorageError("Invalid Product camera.")
    if not camera:
        return
    for name in ("position", "focal_point", "up", "rotation_center"):
        vector = camera[name]
        if (not isinstance(vector, list) or len(vector) != 3
                or not all(type(v) in (float, int) and abs(v) < 1.e100 for v in vector)):
            raise StorageError("Invalid Product camera coordinates.")
    scale = camera["parallel_scale"]
    direction = np.subtract(camera["focal_point"], camera["position"], dtype=float)
    up = np.asarray(camera["up"], float)
    if (type(scale) not in (int, float) or not 0 < scale < 1.e100
            or not math.isclose(float(np.linalg.norm(up)), 1., abs_tol=1.e-6)
            or np.linalg.norm(np.cross(direction, up)) < 1.e-8 * np.linalg.norm(direction)
            or np.linalg.norm(direction) < 1.e-12):
        raise StorageError("Invalid Product camera orientation or zoom.")


def _restore_document(record, path):
    """Validate the local file only. A missing dependency remains a repairable link."""
    head, meta = record["document"], record["metadata"]
    if (head["kind"] != "Product" or any(not head[k] for k in _FIELDS)
            or type(meta["schema_version"]) is not int or meta["schema_version"] not in _SCHEMAS
            or ("scripts" in record) != (meta["schema_version"] >= 2)
            or ("reports" in record) != (meta["schema_version"] >= 4)
            or ("camera_paths" in record) != (meta["schema_version"] >= 5)
            or type(meta["api_version"]) is not int or meta["api_version"] != 1
            or meta["units"] != "mm" or meta["coordinates"] != "right-handed"
            or meta["angles"] != "degrees"):
        raise StorageError("Unsupported WATCAD Product type, units or version.")
    for field in ("document_id", "save_revision", "model_revision"):
        UUID(head[field])
    if "source_document_id" in head or "source_save_revision" in head:
        UUID(head["source_document_id"])
        UUID(head["source_save_revision"])
        if head["document_id"] == head["source_document_id"]:
            raise StorageError("Invalid Product source ID.")
    model = record["model"]
    if set(model) != {"nodes", "constraints", "applied", "pending"}:
        raise StorageError("Invalid Product model.")
    doc = ProductDocument(name=head["name"], **deepcopy(model))
    if "scripts" in record:
        if (not isinstance(record["scripts"], library.ScriptLibrary)
                or not record["scripts"] and meta["schema_version"] < 4):
            raise StorageError("Missing Product Python Scripts.")
        doc.scripts = record["scripts"].copy()
    if "reports" in record:
        if (not isinstance(record["reports"], reports.Library)
                or not record["reports"] and meta["schema_version"] == 4):
            raise StorageError("Missing Product reports.")
        doc.reports = record["reports"].copy()
    if "camera_paths" in record:
        if not record["camera_paths"]:
            raise StorageError("Missing Product camera paths.")
        doc.camera_paths = record["camera_paths"]
    links = record["references"]
    used = set()
    for node in doc.nodes:
        if node.keys() & {"path", "document_id", "revision"}:
            raise StorageError("Duplicate link data in Product model.")
        node.update(path="", document_id="", revision="")
        if node["kind"] == "Internal":
            continue
        target = links[node["id"]]
        uid, relative, revision = target["document_id"], target["relative_path"], target["model_revision"]
        UUID(uid)
        UUID(revision)
        if (uid == head["document_id"] or not relative or Path(relative).anchor
                or Path(relative).suffix.lower() != ".wat" + node["kind"].lower()):
            raise StorageError("Invalid or circular Product file link.")
        node.update(path=os.path.abspath(path.parent / relative), document_id=uid, revision=revision)
        used.add(node["id"])
    if set(links) != used:
        raise StorageError("Invalid Product link table.")
    doc.validate()
    _validate_view(doc, record["view_state"])
    previous = None
    for op in record["operations"]:
        for key in ("operation_id", "before", "after"):
            UUID(op[key])
        if ((previous is not None and previous != op["before"])
                or op["action"] not in ("commit", "undo", "redo") or not isinstance(op["targets"], list)
                or not all(isinstance(t, dict) for t in op["targets"])):
            raise StorageError("Invalid Product change record.")
        previous = op["after"]
    if previous is not None and previous != head["model_revision"]:
        raise StorageError("The Product revision does not match the change records.")
    return doc


def _serialize(path, record):
    with closing(sqlite3.connect(path)) as db:
        version = record["metadata"]["schema_version"]
        if type(version) is not int or version not in _SCHEMAS:
            raise StorageError("Unsupported WATCAD Product file version.")
        db.execute(f"PRAGMA application_id={APPLICATION_ID}")
        db.execute(f"PRAGMA user_version={version}")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_BYTES)
        db.execute("PRAGMA foreign_keys=ON")
        head = record["document"]
        with db:
            for sql in _SCHEMAS[version]:
                db.execute(sql)
            if version >= 2:
                library.write(db, record["scripts"], extended=version >= 3)
            if version >= 4:
                reports.write(db, record["reports"])
            if version >= 5:
                cameras.write(db, record["camera_paths"], "product")
            extra = {k: v for k, v in head.items() if k not in _FIELDS}
            db.execute("INSERT INTO document VALUES (1,?,?,?,?,?,?,?,?)",
                       (*(head[k] for k in _FIELDS), _encode(extra)))
            for table in _SECTIONS:
                db.execute(f"INSERT INTO {table} VALUES (1,?)", (_encode(record[table]),))
            for key, target in record["references"].items():
                db.execute('INSERT INTO "references" VALUES (?,?,?,?)',
                           (key, target["document_id"], target["relative_path"], target["model_revision"]))
            for i, op in enumerate(record["operations"]):
                db.execute("INSERT INTO operations VALUES (?,?,?)",
                           (i, op["operation_id"], _encode({k: v for k, v in op.items() if k != "operation_id"})))


def _read(path):
    with _reader(path, _SCHEMAS, 4, "Product") as (db, version, digest):
        row, = db.execute("SELECT * FROM document")
        head = _decode(row[-1])
        if not isinstance(head, dict) or head.keys() & set(_FIELDS):
            raise StorageError("Invalid Product identity.")
        head.update(zip(_FIELDS, row[1:-1], strict=True))
        record = {"document": head}
        for key in _SECTIONS:
            (payload,), = db.execute(f"SELECT payload FROM {key}")
            record[key] = _decode(payload)
        if record["metadata"]["schema_version"] != version:
            raise StorageError("The Product schema version is inconsistent.")
        if version >= 2:
            record["scripts"] = library.read(db, extended=version >= 3)
        if version >= 4:
            record["reports"] = reports.read(db)
        if version >= 5:
            record["camera_paths"] = cameras.read(db, "product")
        record["references"] = {
            key: dict(document_id=uid, relative_path=relative, model_revision=revision)
            for key, uid, relative, revision in db.execute('SELECT * FROM "references"')}
        ops = record["operations"] = []
        for i, op_id, payload in db.execute("SELECT * FROM operations ORDER BY position"):
            values = _decode(payload)
            if i != len(ops) or "operation_id" in values:
                raise StorageError("Invalid Product change record.")
            ops.append(dict(values, operation_id=op_id))
    return record, FileStamp(head["document_id"], head["save_revision"], digest)


def inspect_path(path):
    with _errors("inspect"):
        path = Path(path).absolute()
        _check_path(path, "Product")
        if not path.exists():
            return None
        record, stamp = _read(path)
        _restore_document(record, path)
        return stamp


def prepare_candidate(history, path, view_state):
    """Build relative references using the final, not temporary, destination."""
    with _errors("save"):
        path = Path(path).absolute()
        _check_path(path, "Product")
        session = history.session
        fork = bool(session.path and path != session.path)
        source = session.source
        if fork:
            source = dict(source_document_id=session.document_id, source_save_revision=session.save_revision)
        now = _now()
        doc = history.draft()
        if path != session.path and doc.name in ("Product", session.path.stem if session.path else ""):
            doc.name = path.stem
        header = dict(kind="Product", name=doc.name, document_id=str(uuid4()) if fork else session.document_id,
                      save_revision=str(uuid4()), model_revision=session.model_revision,
                      created_at=now if fork else session.created_at, updated_at=now, **source)
        links = {}
        for node in doc.nodes:
            uid, revision, location = (node.pop(k) for k in ("document_id", "revision", "path"))
            if node["kind"] != "Internal":
                if not location or not Path(location).is_absolute() or not uid or not revision:
                    raise StorageError(f"Save the source file for {node['name']} before saving the Product.")
                if Path(location) == path:
                    raise StorageError("A Product cannot reference itself.")
                links[node["id"]] = dict(document_id=uid, model_revision=revision,
                                         relative_path=Path(os.path.relpath(location, path.parent)).as_posix())
        view = dict(active_id=history.active_id, camera={}, style="edges")
        view.update(view_state or {})
        version = (SCHEMA_VERSION if doc.camera_paths else 4 if doc.reports
                   else 3 if doc.scripts.extended else 2 if doc.scripts else 1)
        record = dict(document=header,
                      metadata=dict(schema_version=version,
                                    api_version=1, app_version=__version__,
                                    units="mm", coordinates="right-handed", angles="degrees"),
                      model=dict(nodes=doc.nodes, constraints=doc.constraints, applied=doc.applied, pending=doc.pending),
                      references=links, view_state=view, operations=list(session.operations))
        # Normalize tuples supplied by the camera before comparing the SQLite round trip.
        record = _decode(_encode(record))
        if version >= 2:
            record["scripts"] = doc.scripts
        if version >= 4:
            record["reports"] = doc.reports
        if version >= 5:
            record["camera_paths"] = doc.camera_paths
        _restore_document(record, path)
        return record


def write_product(path, record, expected=None):
    with _errors("save"):
        return _write_checked(path, record, expected, _serialize, _read, "Product")


def save_candidate(history, path, view_state, expected=None):
    """Write a proposed identity; only mark_saved may change the open tab."""
    with _errors("save"):
        path = Path(path).absolute()
        record = prepare_candidate(history, path, view_state)
        stamp = write_product(path, record, expected)
        return record, stamp


def _bind(history, path, record, stamp):
    session = history.session
    head = record["document"]
    session.path = Path(path).absolute()
    session.stamp = stamp
    for key in ("document_id", "model_revision", "save_revision", "created_at"):
        setattr(session, key, head[key])
    session.source = {key: head[key] for key in ("source_document_id", "source_save_revision") if key in head}


def mark_saved(history, path, record, stamp):
    old = history.document.name
    _bind(history, path, record, stamp)
    history.document.name = record["document"]["name"]
    if old != history.document.name:
        for doc, _, _ in history.undo_stack + history.redo_stack:
            if doc.name == old:
                doc.name = history.document.name
    history.initial = history.draft()


def read_product(path):
    """Open structure and links without running external histories or updating constraints."""
    with _errors("open"):
        path = Path(path).absolute()
        _check_path(path, "Product")
        record, stamp = _read(path)
        history = ProductHistory(_restore_document(record, path))
        _bind(history, path, record, stamp)
        history.session.operations = record["operations"]
        view = record["view_state"]
        history.active_id = view.get("active_id", ROOT)
        return history, view


load_history = read_product
