"""Single-file .watSim storage. Part statics v1–v6/v8 and Product kinematics v7/v9.

Meshes are shared between studies. Numeric data is split into compressed chunks
and read only when the corresponding mesh or set of solution fields is needed.
"""
from __future__ import annotations

from collections.abc import Mapping
from contextlib import closing, contextmanager
from hashlib import sha256
from math import prod
import os
from pathlib import Path
import sqlite3
import stat
from uuid import UUID, uuid4
import zlib

import numpy as np

from .. import materials
from ..pyscript import library
from ..reports import persistence as reports
from ..storage import APPLICATION_ID, StorageError, _check_path, _decode, _encode
from ..video import persistence as cameras
from .document import SimulationDocument
from .result import Result, _validate, validate_mesh

_CHUNK = 1024 * 1024
_MAX_ARRAY = 64 * _CHUNK
_MAX_DATASET = 256 * _CHUNK
_MAX_TEXT = 16 * _CHUNK
_MESH = {"points", "tets", "triangles", "regions", "face_ids"}
_FIELDS = {"nodes", "tetra10", "displacement_mm", "reaction_N", "load_N", "stress_MPa",
           "von_mises_MPa", "stress_xx_corners_MPa"}


def _mesh_fields(quality):
    if "order" not in quality:  # v1 straight-sided mesh
        return _MESH
    if quality["order"] not in (1, 2):
        raise StorageError("Invalid mesh order.")
    return _MESH | {"cell_quality"} | ({"nodes", "tetra10"} if quality["order"] == 2 else set())


def _solution_fields(quality):
    return _FIELDS if quality.get("order", 2) == 2 else _FIELDS - {"tetra10"} | {"tetra4"}


_SCHEMA = (
    "CREATE TABLE document (id INTEGER PRIMARY KEY CHECK(id=1), kind TEXT NOT NULL, "
    "document_id TEXT NOT NULL, save_revision TEXT NOT NULL, relative_path TEXT NOT NULL, "
    "definitions TEXT NOT NULL, errors TEXT NOT NULL) STRICT",
    "CREATE TABLE meshes (mesh_key TEXT PRIMARY KEY, quality TEXT NOT NULL, manifest TEXT NOT NULL) STRICT",
    "CREATE TABLE results (study_id TEXT PRIMARY KEY, mesh_key TEXT NOT NULL REFERENCES meshes(mesh_key), "
    "study TEXT NOT NULL, metrics TEXT NOT NULL, log TEXT NOT NULL, manifest TEXT NOT NULL) STRICT",
    "CREATE TABLE chunks (owner TEXT NOT NULL, field TEXT NOT NULL, position INTEGER NOT NULL, "
    "payload BLOB NOT NULL, PRIMARY KEY(owner,field,position)) STRICT, WITHOUT ROWID",
)
_SCHEMAS = {1: _SCHEMA, 2: _SCHEMA, 3: _SCHEMA,
            4: _SCHEMA + library.LEGACY_SCHEMA, 5: _SCHEMA + library.SCHEMA,
            6: _SCHEMA + library.SCHEMA + reports.SCHEMA,
            7: (_SCHEMA[0], _SCHEMA[-1],
                "CREATE TABLE motion (id INTEGER PRIMARY KEY CHECK(id=1), "
                "manifest TEXT NOT NULL, digest TEXT NOT NULL) STRICT") + library.SCHEMA + reports.SCHEMA}
_SCHEMAS[8] = _SCHEMAS[6] + cameras.SCHEMA
_SCHEMAS[9] = _SCHEMAS[7] + cameras.SCHEMA


@contextmanager
def _errors():
    try:
        yield
    except StorageError:
        raise
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError,
            AttributeError, OverflowError, RecursionError, zlib.error) as exc:
        raise StorageError(f"Invalid or damaged .watSim file. {exc}") from exc


def _is_key(key):
    return isinstance(key, str) and len(key) == 64 and all(c in "0123456789abcdef" for c in key)


def _check_manifest(manifest, fields):
    if not isinstance(manifest, dict) or set(manifest) != fields:
        raise StorageError("Missing or unexpected simulation fields.")
    total = 0
    for dtype, shape, digest in manifest.values():
        if (dtype not in ("<i4", "<i8", "<u4", "<u8", "<f8", "<f4")
                or not isinstance(shape, list) or len(shape) not in (1, 2)
                or any(type(n) is not int or n < 1 for n in shape)
                or not _is_key(digest)):
            raise StorageError("Invalid simulation array metadata.")
        size = prod(shape) * np.dtype(dtype).itemsize
        total += size
        if size > _MAX_ARRAY or total > _MAX_DATASET:
            raise StorageError("Simulation array size exceeds the supported limit.")


def _store(db, owner, data, fields):
    arrays = {k: np.ascontiguousarray(data[k]) for k in fields}
    manifest = {k: [a.dtype.str, list(a.shape), sha256(a).hexdigest()] for k, a in arrays.items()}
    _check_manifest(manifest, fields)
    for key, array in arrays.items():
        raw = memoryview(array).cast("B")
        db.executemany("INSERT INTO chunks VALUES (?,?,?,?)", (
            (owner, key, i, zlib.compress(raw[start:start + _CHUNK], 1))
            for i, start in enumerate(range(0, len(raw), _CHUNK))))
    return _encode(manifest)


def _unpack(db, owner, field, descriptor):
    dtype, shape, digest = descriptor
    array = np.empty(shape, dtype=dtype)
    raw = memoryview(array).cast("B")
    offset = 0
    rows = db.execute("SELECT position,payload FROM chunks WHERE owner=? AND field=? ORDER BY position",
                      (owner, field))
    for index, compressed in rows:
        amount = min(len(raw) - offset, _CHUNK)
        if amount <= 0 or index * _CHUNK != offset or len(compressed) > _CHUNK + 4096:
            raise StorageError(f"Invalid chunk sequence for {field}.")
        decoder = zlib.decompressobj()
        chunk = decoder.decompress(compressed, amount + 1)
        if not decoder.eof or decoder.unused_data or len(chunk) != amount:
            raise StorageError(f"Damaged compressed array: {field}.")
        raw[offset:offset + amount] = chunk
        offset += amount
    if offset != len(raw) or sha256(raw).hexdigest() != digest:
        raise StorageError(f"Missing or damaged data in {field}.")
    return array


class _Arrays(Mapping):
    """Validate a complete mesh or field set on first access to its numeric data."""

    def __init__(self, db, owner, manifest, *, quality=None, mesh=None):
        self._db = db
        self._owner = owner
        self._manifest = _decode(manifest)
        _check_manifest(self._manifest, _mesh_fields(quality) if mesh is None else _solution_fields(mesh["quality"]))
        self._quality = quality
        self._mesh = mesh
        self._data = None

    def _read(self):
        if self._data is not None:
            return self._data
        with _errors():
            data = {k: _unpack(self._db, self._owner, k, spec) for k, spec in self._manifest.items()}
            if self._mesh is None:
                data["quality"] = self._quality
                validate_mesh(data)
            else:
                _validate(self._mesh, data)
            return data

    def __getitem__(self, name):
        if name == "quality" and self._quality is not None:
            return self._quality
        if name not in self._manifest:
            raise KeyError(name)
        if self._data is None:
            self._data = self._read()
            self._db = None
        return self._data[name]

    def __iter__(self):
        yield from self._manifest
        if self._quality is not None:
            yield "quality"

    def __len__(self):
        return len(self._manifest) + (self._quality is not None)


def _validate_result(key, study, metrics, mesh):
    from . import specification

    if (not _is_key(key) or key != metrics["mesh_key"] or not _is_key(metrics["result_key"])
            or type(metrics["format"]) is not int or metrics["format"] != 1
            or study["type"] != "linear_static" or study["version"] not in (1, 2, 3)
            or not isinstance(study["name"], str) or not study["name"].strip()
            or metrics["quality"] != mesh["quality"] or metrics["source"] != study["source"]
            or not isinstance(metrics["warnings"], list)
            or not all(isinstance(w, str) for w in metrics["warnings"])
            or any(type(metrics[k]) not in (int, float) or metrics[k] < 0
                   for k in ("max_displacement_mm", "max_von_mises_mpa"))):
        raise StorageError("Invalid analysis result or mesh reference.")
    settings = study["mesh"]
    if study["version"] >= 2:
        specification.validate(settings)
    elif set(settings) != {"size_mm", "order"} or settings["order"] != 2:
        raise StorageError("Invalid legacy result mesh settings.")
    if settings["order"] != mesh["quality"].get("order", 2):
        raise StorageError("The saved solution uses a different element order.")
    for name in ("force_N", "reaction_N", "force_moment_Nmm", "reaction_moment_Nmm"):
        values = metrics[name]
        if len(values) != 3 or any(type(x) not in (float, int) for x in values):
            raise StorageError(f"Invalid simulation result: {name}.")
    if study["version"] == 3:
        from .study import _condition

        def vector(values):
            return (isinstance(values, list) and len(values) == 3
                    and all(type(v) in (int, float) and np.isfinite(v) for v in values))

        for section in ("loads", "restraints"):
            for entry in study[section]:
                _condition(entry, section == "restraints")
        vertices = metrics.get("vertex_points_mm", [])
        tractions = metrics.get("traction_resultants", [])
        if (not isinstance(vertices, list) or not isinstance(tractions, list)
                or len(vertices) != sum("vertex" in s for s in study["restraints"])
                or len(tractions) != sum(c["type"] == "traction" for c in study["loads"])
                or not all(map(vector, vertices))
                or any(not vector(t[k]) for t in tractions
                       for k in ("force_N", "moment_Nmm", "min_MPa", "max_MPa"))):
            raise StorageError("Invalid saved vertex supports or traction resultants.")
    materials.from_record(metrics["material"])


def _check_camera(view):
    if "camera" not in view:
        return
    camera = view["camera"]
    for key in ("position", "focal_point", "up", "rotation_center"):
        v = camera[key]
        if (not isinstance(v, list) or len(v) != 3
                or any(type(x) not in (int, float) or not abs(x) < 1.e100 for x in v)):
            raise StorageError("Invalid simulation camera coordinates.")
    scale = camera["parallel_scale"]
    direction = np.subtract(camera["focal_point"], camera["position"], dtype=float)
    up = camera["up"]
    if (type(scale) not in (int, float) or not 0 < scale < 1.e100
            or abs(np.linalg.norm(up) - 1.) > 1.e-6 or np.linalg.norm(direction) < 1.e-12
            or np.linalg.norm(np.cross(direction, up)) < 1.e-8 * np.linalg.norm(direction)):
        raise StorageError("Invalid simulation camera orientation or zoom.")


def write_sim(path, doc, part_path, source, document_id):
    """Write only to the caller's fresh staging path. Publishing is a paired operation."""
    path, part_path = Path(path).absolute(), Path(part_path).absolute()
    if getattr(doc, "is_motion", False):
        with _errors(), closing(_create(path, 9 if doc.camera_paths else 7)) as db, db:
            _write_motion(db, path, doc, part_path, source, document_id)
        return
    annotation_version = (8 if doc.camera_paths else 6 if doc.reports
                          else 5 if doc.scripts.extended else 4 if doc.scripts else None)
    with _errors(), closing(_create(path, annotation_version)) as db, db:
        UUID(document_id)
        if part_path.suffix.lower() != ".watpart" or source["document_id"] == document_id:
            raise StorageError("Invalid Part link in the simulation.")
        data = dict(doc.to_dict(), source=source)
        SimulationDocument.from_dict(data, scripts=doc.scripts, reports=doc.reports)
        _check_camera(data["view"])
        ids = {case["id"] for case in doc.cases}
        errors = {uid: message for uid, message in doc.errors.items() if uid in ids}
        db.execute("INSERT INTO document VALUES (1, 'Sim', ?, ?, ?, ?, ?)",
                   (document_id, str(uuid4()), os.path.relpath(part_path, path.parent), _encode(data), _encode(errors)))
        # Don't save deleted cases or meshes retained solely by Undo. A stale
        # result always retains its own original mesh, even after remeshing.
        wanted = set(data["last_mesh"].values())
        meshes = {k: v for k, v in doc.meshes.items() if k in wanted}
        results = {uid: r for uid, r in doc.results.items() if uid in ids}
        # Stale results can retain v3 inputs even when all new conditions were deleted.
        version = 3 if any(r.study["version"] == 3 for r in results.values()) else data["version"]
        if annotation_version:
            version = annotation_version
            library.write(db, doc.scripts, extended=version >= 5)
        if version >= 6:
            reports.check_space(path, doc.reports)
            reports.write(db, doc.reports)
        if version == 8:
            cameras.write(db, doc.camera_paths, "static")
        db.execute(f"PRAGMA user_version={version}")
        for result in results.values():
            meshes.setdefault(result.metrics["mesh_key"], result.mesh)
        for key, mesh in meshes.items():
            if not _is_key(key):
                raise StorageError("Invalid mesh identity.")
            values = mesh._read() if isinstance(mesh, _Arrays) else mesh
            validate_mesh(values)
            manifest = _store(db, "mesh/" + key, values, _mesh_fields(values["quality"]))
            db.execute("INSERT INTO meshes VALUES (?,?,?)", (key, _encode(values["quality"]), manifest))
        for uid, result in results.items():
            key = result.metrics["mesh_key"]
            mesh = meshes[key]
            _validate_result(key, result.study, result.metrics, mesh)
            values = result.arrays._read() if isinstance(result.arrays, _Arrays) else result.arrays
            _validate(mesh, values)
            manifest = _store(db, "result/" + uid, values, _solution_fields(mesh["quality"]))
            db.execute("INSERT INTO results VALUES (?,?,?,?,?,?)",
                       (uid, key, _encode(result.study), _encode(result.metrics), result.log, manifest))
        if db.execute("PRAGMA integrity_check(1)").fetchone() != ("ok",):
            raise StorageError("Simulation database integrity check failed.")


def _write_motion(db, path, doc, product, source, uid):
    from .mechanism.codec import encode
    from .mechanism.document import validate_source
    UUID(uid)
    validate_source(source)
    if (product.suffix.lower() != ".watproduct" or source != doc.source
            or uid == source["document_id"] or doc.session.source is None
            or doc.session.source.document_id != source["document_id"]):
        raise StorageError("Invalid Product link in the simulation.")
    _check_camera(doc.view)
    db.execute("PRAGMA user_version=9" if doc.camera_paths else "PRAGMA user_version=7")
    definitions, arrays = encode(doc.session)
    data = _encode(dict(analysis="kinematics", source=source, view=doc.view, session=definitions))
    if len(data.encode()) > _MAX_TEXT:
        raise StorageError("Kinematics definitions exceed the supported size.")
    relative = Path(os.path.relpath(product, path.parent)).as_posix()
    db.execute("INSERT INTO document VALUES (1,'Sim',?,?,?,?,?)",
               (uid, str(uuid4()), relative, data, "{}"))
    manifest = _store(db, "motion", arrays, set(arrays))
    db.execute("INSERT INTO motion VALUES (1,?,?)", (manifest, sha256((data + manifest).encode()).hexdigest()))
    library.write(db, doc.scripts)
    reports.check_space(path, doc.reports)
    reports.write(db, doc.reports)
    if doc.camera_paths:
        cameras.write(db, doc.camera_paths, "motion")
    if db.execute("PRAGMA integrity_check(1)").fetchone() != ("ok",):
        raise StorageError("Simulation database integrity check failed.")


def _read_motion(db, path, version):
    from .mechanism.codec import decode
    from .mechanism.document import MotionDocument
    (_, kind, uid, revision, relative, data, errors), = db.execute("SELECT * FROM document")
    UUID(uid)
    UUID(revision)
    (_, manifest, digest), = db.execute("SELECT * FROM motion")
    if (kind != "Sim" or errors != "{}" or "\0" in relative or Path(relative).is_absolute()
            or Path(relative).suffix.lower() != ".watproduct"
            or sha256((data + manifest).encode()).hexdigest() != digest):
        raise StorageError("Invalid kinematics data or external Product link.")
    info, fields = _decode(data), _decode(manifest)
    if (set(info) != {"analysis", "source", "view", "session"} or info["analysis"] != "kinematics"
            or info["session"]["product"] is not True or uid == info["source"]["document_id"]
            or not isinstance(info["view"], dict)
            or not isinstance(fields, dict)):
        raise StorageError("Invalid kinematics document.")
    _check_camera(info["view"])
    _check_manifest(fields, set(fields))
    if (any(d[0] != "<f8" for d in fields.values())
            or db.execute("SELECT count(*) FROM chunks").fetchone()[0]
            != sum((prod(d[1])*8 + _CHUNK - 1)//_CHUNK for d in fields.values())):
        raise StorageError("Unexpected kinematics array data.")
    arrays = {k: _unpack(db, "motion", k, d) for k, d in fields.items()}
    session = decode(info["session"], arrays)
    doc = MotionDocument(info["source"], session)
    doc.path, doc.document_id, doc.save_revision = path, uid, revision
    doc.view = info["view"]
    session._state.scripts, session._state.reports = library.read(db), reports.read(db)
    if version == 9:
        session._state.camera_paths = cameras.read(db, "motion")
    doc.scripts.validate(library.owners(doc))
    doc.reports.validate(library.owners(doc))
    doc.mark_saved()
    return doc, Path(os.path.abspath(path.parent / relative))


def _create(path, annotation_version):
    _check_path(path, "Sim")
    if path.exists() and (not path.is_file() or path.stat().st_size):
        raise StorageError("Use a fresh temporary file for the simulation.")
    db = sqlite3.connect(path)
    try:
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, _MAX_TEXT)
        db.execute(f"PRAGMA application_id={APPLICATION_ID}")
        db.execute("PRAGMA foreign_keys=ON")
        for sql in _SCHEMAS[annotation_version] if annotation_version else _SCHEMA:
            db.execute(sql)
        return db
    except Exception:
        db.close()
        raise


def _protect(db):
    db.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
    db.setconfig(sqlite3.SQLITE_DBCONFIG_TRUSTED_SCHEMA, False)
    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, _MAX_TEXT)
    db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 16384)
    db.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
    db.execute("PRAGMA query_only=ON")


def read_sim(path, *, snapshot=True):
    """Read definitions and metadata without requiring the reference Part or any FEM dependency."""
    path = Path(path).absolute()
    with _errors():
        _check_path(path, "Sim")
        if not stat.S_ISREG(path.lstat().st_mode):
            raise StorageError("Select a regular .watSim file.")
        with path.open("rb") as stream:
            header = stream.read(20)
        if not header.startswith(b"SQLite format 3\0") or header[18:20] != b"\1\1":
            raise StorageError("Select a complete .watSim file.")
        db = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, check_same_thread=False)
        try:
            _protect(db)
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if db.execute("PRAGMA application_id").fetchone() != (APPLICATION_ID,) or version not in _SCHEMAS:
                raise StorageError("Unsupported simulation file version.")
            expected = _SCHEMAS[version]
            schema = db.execute("SELECT sql FROM sqlite_schema WHERE sql IS NOT NULL").fetchmany(len(expected) + 1)
            if len(schema) != len(expected) or {sql for sql, in schema} != set(expected):
                raise StorageError("Unsupported or damaged simulation structure.")
            if version in (7, 9):
                with closing(db):
                    return _read_motion(db, path, version)
            if snapshot and db.execute("SELECT 1 FROM meshes LIMIT 1").fetchone():
                # macOS SQLite can return SQLITE_IOERR_VNODE on lazy reads after
                # os.replace. Back up compressed pages to an auto-deleted private
                # database. No uncompressed field arrays are allocated on open.
                with closing(db) as source:
                    db = sqlite3.connect("", check_same_thread=False)
                    source.backup(db)
                _protect(db)
            return _restore(db, path, version)
        except Exception:
            db.close()
            raise


def _restore(db, path, version):
    (_, kind, uid, revision, relative, data, errors), = db.execute("SELECT * FROM document")
    UUID(uid)
    UUID(revision)
    if (kind != "Sim" or not relative or "\0" in relative or Path(relative).is_absolute()
            or Path(relative).suffix.lower() != ".watpart"):
        raise StorageError("Invalid simulation document or external Part link.")
    definitions = _decode(data)
    scripts = library.read(db, extended=version >= 5) if version >= 4 else None
    if 4 <= version < 6 and not scripts:
        raise StorageError("Missing simulation Python Scripts.")
    annotations = reports.read(db) if version >= 6 else None
    if version == 6 and not annotations:
        raise StorageError("Missing simulation reports.")
    paths = cameras.read(db, "static") if version == 8 else ()
    doc = SimulationDocument.from_dict(definitions, scripts=scripts, reports=annotations, camera_paths=paths)
    _check_camera(doc.view)
    doc.path, doc.document_id, doc.save_revision = path, uid, revision
    ids = {case["id"] for case in doc.cases}
    doc.errors = _decode(errors)
    if (uid == doc.source["document_id"] or not isinstance(doc.errors, dict)
            or not doc.errors.keys() <= ids or not all(isinstance(m, str) for m in doc.errors.values())):
        raise StorageError("Invalid simulation identity or diagnostics.")
    for key, metadata, manifest in db.execute("SELECT * FROM meshes"):
        quality = _decode(metadata)
        if not _is_key(key) or not isinstance(quality, dict) or quality.get("identity", key) != key:
            raise StorageError("Invalid mesh metadata.")
        doc.meshes[key] = _Arrays(db, "mesh/" + key, manifest, quality=quality)
    if not set(doc.last_mesh.values()) <= doc.meshes.keys():
        raise StorageError("Missing generated mesh for a saved specification.")
    if definitions["version"] == 1:
        for case in doc.cases:
            key = doc.saved_mesh_key(case)
            if key:
                doc.last_mesh[case["mesh_id"]] = key
    for case_id, key, inputs, metrics, log, manifest in db.execute("SELECT * FROM results"):
        if case_id not in ids or key not in doc.meshes:
            raise StorageError("Invalid study result reference.")
        study, metrics, mesh = _decode(inputs), _decode(metrics), doc.meshes[key]
        _validate_result(key, study, metrics, mesh)
        arrays = _Arrays(db, "result/" + case_id, manifest, mesh=mesh)
        doc.results[case_id] = Result(study, metrics, mesh, arrays, log)
    if not doc.meshes:
        db.close()
    return doc, Path(os.path.abspath(path.parent / relative))
