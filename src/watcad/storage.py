"""Single-file WATCAD part storage. Only closed, verified images reach the destination."""

from contextlib import closing, contextmanager, suppress
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
from uuid import UUID

from .pyscript import library
from .reports import persistence as reports
from .video import persistence as cameras

SCHEMA_VERSION = 15
APPLICATION_ID = int.from_bytes(b"WATC", "big")
MAX_BYTES = 64 * 1024 * 1024
_SECTIONS = ("metadata", "model", "appearance", "view_state", "validation")
_FIELDS = ("document_id", "save_revision", "model_revision", "kind", "name", "created_at", "updated_at")
_SCHEMA_V1 = (
    "CREATE TABLE document (id INTEGER PRIMARY KEY CHECK(id=1), "
    + ", ".join(f"{key} TEXT NOT NULL" for key in _FIELDS) + ", extra TEXT NOT NULL) STRICT",
    *(f"CREATE TABLE {key} (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL) STRICT"
      for key in _SECTIONS),
    "CREATE TABLE operations (position INTEGER PRIMARY KEY, operation_id TEXT UNIQUE NOT NULL, "
    "payload TEXT NOT NULL) STRICT",
    "CREATE TABLE operation_targets (operation_id TEXT NOT NULL REFERENCES operations(operation_id), "
    "position INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(operation_id, position)) STRICT",
    'CREATE TABLE "references" (reference_id TEXT PRIMARY KEY, document_id TEXT NOT NULL, '
    'relative_path TEXT NOT NULL, model_revision TEXT NOT NULL, occurrence_path TEXT, element_key TEXT) STRICT',
)
_SCHEMA_V2 = (*_SCHEMA_V1, "CREATE TABLE solids (solid_id TEXT PRIMARY KEY, payload BLOB NOT NULL) STRICT")
# A pending repair has its own local element namespace. Scope zero is the live
# model. Every other scope is the ID of a pending Body in that model.
_SCHEMA_V5 = (*_SCHEMA_V2,
    "CREATE TABLE code_sources (scope INTEGER NOT NULL, source_id TEXT NOT NULL, "
    "current_version INTEGER NOT NULL, version_count INTEGER NOT NULL CHECK(version_count>0), "
    "PRIMARY KEY(scope,source_id), FOREIGN KEY(scope,source_id,current_version) "
    "REFERENCES code_versions(scope,source_id,version) DEFERRABLE INITIALLY DEFERRED) STRICT",
    "CREATE TABLE code_versions (scope INTEGER NOT NULL, source_id TEXT NOT NULL, "
    "version INTEGER NOT NULL CHECK(version>0), position INTEGER NOT NULL, api_version INTEGER NOT NULL, "
    "origin TEXT NOT NULL CHECK(origin IN ('python','ai')), code TEXT NOT NULL, "
    "partial INTEGER NOT NULL CHECK(partial IN (0,1)), outputs TEXT NOT NULL, "
    "binding_count INTEGER NOT NULL CHECK(binding_count>0), PRIMARY KEY(scope,source_id,version), "
    "UNIQUE(scope,position), FOREIGN KEY(scope,source_id) REFERENCES code_sources(scope,source_id)) STRICT",
    "CREATE TABLE code_bindings (scope INTEGER NOT NULL, source_id TEXT NOT NULL, "
    "version INTEGER NOT NULL, position INTEGER NOT NULL, kind TEXT NOT NULL, "
    "element_id INTEGER NOT NULL, line INTEGER NOT NULL, role TEXT NOT NULL, "
    "PRIMARY KEY(scope,source_id,version,position), FOREIGN KEY(scope,source_id,version) "
    "REFERENCES code_versions(scope,source_id,version)) STRICT",
)
_SCHEMAS = {1: _SCHEMA_V1, 2: _SCHEMA_V2, 3: _SCHEMA_V2, 4: _SCHEMA_V2,
            **dict.fromkeys(range(5, 12), _SCHEMA_V5),
            12: _SCHEMA_V5 + library.LEGACY_SCHEMA, 13: _SCHEMA_V5 + library.SCHEMA,
            14: _SCHEMA_V5 + library.SCHEMA + reports.SCHEMA}
_SCHEMAS[15] = _SCHEMAS[14] + cameras.SCHEMA


class StorageError(ValueError):
    """A failed file operation with a user-facing message."""


@dataclass(frozen=True)
class FileStamp:
    document_id: str
    save_revision: str
    digest: str


@contextmanager
def _errors(action):
    try:
        yield
    except StorageError:
        raise
    except OSError as error:
        raise StorageError(f"Could not {action} the part. {error.strerror or error}") from error
    except (sqlite3.Error, ValueError, TypeError, KeyError, RecursionError, OverflowError) as error:
        if getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL:
            raise StorageError("Not enough disk space or the Part exceeds its database limits.") from error
        raise StorageError(f"Could not {action} the part. Invalid or damaged WATCAD data.") from error


def _check_path(path, kind="Part"):
    if path.suffix.lower() != ".wat" + kind.lower():
        raise StorageError(f"Select a .wat{kind} file.")
    if os.name == "nt" and (path.is_reserved() or ":" in path.name):
        raise StorageError("Choose an ordinary file name on a local drive.")
    if path.is_symlink():
        raise StorageError(f"Select the original {kind.lower()} file instead of a symbolic link.")
    if any(path.with_name(path.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise StorageError(f"The {kind.lower()} has pending database files. Close other editors before continuing.")


def _check_id(value):
    if not isinstance(value, str):
        raise StorageError("Invalid identifier in the part file.")
    UUID(value)


def check_solids(solids):
    """Only the supported single-BRep container can be sent to the modeler."""
    if not isinstance(solids, dict):
        raise StorageError("Invalid result solid table.")
    total = 0
    for key, data in solids.items():
        if not isinstance(data, bytes):
            raise StorageError("Invalid result solid data.")
        total += len(data)
        if total > MAX_BYTES:
            raise StorageError("This part exceeds the 64 MiB file size limit.")
        if (not data.startswith(b"Version 42\nHealer Version 10\n//Brep Starts\n")
                or b"\n//Face Data\n" not in data or b"\0" in data
                or hashlib.sha256(data).hexdigest() != key):
            raise StorageError("Invalid or damaged result solid data.")


def _check_record(record, *, file_version=None):
    metadata = record["metadata"]
    version = metadata["schema_version"]
    api = metadata.get("api_version", 1)
    if (type(version) is not int or version not in _SCHEMAS
            or file_version is not None and version != file_version
            or type(api) is not int or api != 1):
        raise StorageError("Unsupported WATCAD file version.")
    sections = {"document", "operations", *_SECTIONS}
    if version >= 2:
        sections.add("solids")
        check_solids(record["solids"])
    if version >= 12:
        sections.add("scripts")
    if version >= 14:
        sections.add("reports")
    if version >= 15:
        sections.add("camera_paths")
    if set(record) != sections:
        raise StorageError("Unexpected sections in the part file.")
    for section in record:
        expected = list if section in ("appearance", "operations") else dict
        if section == "scripts":
            expected = library.ScriptLibrary
        elif section == "reports":
            expected = reports.Library
        elif section == "camera_paths":
            expected = tuple
        if not isinstance(record[section], expected):
            raise StorageError(f"Invalid {section} section in the part file.")
    document = record["document"]
    if document["kind"] != "Part":
        raise StorageError("This document is not a WATCAD Part.")
    if metadata["units"] != "mm":
        raise StorageError("Unsupported part units.")
    if any(not isinstance(document[key], str) or not document[key] for key in _FIELDS):
        raise StorageError("Invalid part identification.")
    for key in ("document_id", "save_revision", "model_revision", "source_document_id", "source_save_revision"):
        if document.get(key) is not None:
            _check_id(document[key])
    for operation in record["operations"]:
        _check_id(operation["operation_id"])
        if not isinstance(operation["targets"], list) or not all(isinstance(t, dict) for t in operation["targets"]):
            raise StorageError("Invalid change record.")


def _encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _number(text):
    value = float(text)
    if not math.isfinite(value):
        raise StorageError("Invalid number in the part file.")
    return value


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise StorageError("Duplicate field in the part file.")
    return result


def _decode(text):
    return json.loads(text, parse_float=_number, parse_constant=_number, object_pairs_hook=_unique_object)


def _code_scopes(model):
    if not isinstance(model, dict):
        raise StorageError("Invalid Python source model.")
    scopes = {0: model}
    for body in model.get("bodies", ()):
        if "pending" in body:
            owner = body["id"]
            if (type(owner) is not int or owner <= 0 or owner in scopes
                    or not isinstance(body["pending"]["model"], dict)):
                raise StorageError("Invalid pending Python source scope.")
            scopes[owner] = body["pending"]["model"]
    return scopes


def _write_code(db, model):
    """Keep only the ordered revision keys in the model. No source text in JSON."""
    payload = deepcopy(model)
    for scope, part in _code_scopes(payload).items():
        if "code_index" in part:
            raise StorageError("Unexpected Python source index.")
        revisions = part.pop("source_versions", ())
        if not revisions:
            continue
        index, groups = [], {}
        for row in revisions:
            ident, number = row["source_id"], row["version"]
            index.append([ident, number])
            groups.setdefault(ident, []).append(number)
        part["code_index"] = index
        db.executemany("INSERT INTO code_sources VALUES (?,?,?,?)", (
            (scope, ident, numbers[-1], len(numbers)) for ident, numbers in groups.items()))
        for i, row in enumerate(revisions):
            key = scope, row["source_id"], row["version"]
            bindings = row["bindings"]
            if any(type(b["id"]) is not int or type(b["line"]) is not int for b in bindings):
                raise StorageError("Invalid Python source binding.")
            db.execute("INSERT INTO code_versions VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (*key, i, row["api_version"], row["origin"], row["code"],
                        row["partial"], _encode(row["outputs"]), len(bindings)))
            db.executemany("INSERT INTO code_bindings VALUES (?,?,?,?,?,?,?,?)", (
                (*key, j, b["kind"], b["id"], b["line"], b["role"]) for j, b in enumerate(bindings)))
    return payload


def _read_code(db, model):
    """Rejoin inert rows and reject missing tails, gaps, reordering and orphans."""
    scopes = _code_scopes(model)
    indices = {}
    for scope, part in scopes.items():
        if "source_versions" in part:
            raise StorageError("Inline Python source is not supported.")
        keys = part.pop("code_index", [])
        if not isinstance(keys, list) or any(
                not isinstance(k, list) or len(k) != 2 or type(k[1]) is not int for k in keys):
            raise StorageError("Invalid Python source index.")
        indices[scope] = keys
    groups = {}
    records = {}
    for scope, ident, version, pos, api, origin, code, partial, outputs, count in db.execute(
            "SELECT * FROM code_versions ORDER BY scope,position"):
        _check_id(ident)
        part = scopes[scope]
        rows = part.setdefault("source_versions", [])
        if (pos != len(rows) or pos >= len(indices[scope])
                or indices[scope][pos] != [ident, version]):
            raise StorageError("Invalid Python source version order.")
        last, n = groups.get((scope, ident), (0, 0))
        if version <= last:
            raise StorageError("Non-increasing Python source version.")
        groups[scope, ident] = version, n + 1
        bindings = []
        records[scope, ident, version] = bindings, count
        rows.append(dict(source_id=ident, version=version, api_version=api, origin=origin, code=code,
                         partial=bool(partial), outputs=_decode(outputs), bindings=bindings))
    if (len(records) != sum(map(len, indices.values())) or groups != {
            (s, i): (v, n) for s, i, v, n in db.execute("SELECT * FROM code_sources")}):
        raise StorageError("Incomplete Python source history.")
    for scope, ident, version, pos, kind, item, line, role in db.execute(
            "SELECT * FROM code_bindings ORDER BY scope,source_id,version,position"):
        bindings, count = records[scope, ident, version]
        if pos != len(bindings) or pos >= count:
            raise StorageError("Invalid Python source binding order.")
        bindings.append(dict(kind=kind, id=item, line=line, role=role))
    if any(len(items) != count for items, count in records.values()):
        raise StorageError("Incomplete Python source bindings.")
    for part in scopes.values():
        for source in part.get("source_versions", ()):
            outputs = {(o["kind"], o["id"]) for o in source["outputs"]}
            if outputs != {(b["kind"], b["id"]) for b in source["bindings"]}:
                raise StorageError("A Python binding does not match its source outputs.")


def _serialize(path, record):
    _check_record(record)
    version = record["metadata"]["schema_version"]
    with closing(sqlite3.connect(path)) as db:
        db.execute(f"PRAGMA application_id={APPLICATION_ID}")
        db.execute(f"PRAGMA user_version={version}")
        db.execute("PRAGMA foreign_keys=ON")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_BYTES)
        if version < 14:
            db.execute(f"PRAGMA max_page_count={MAX_BYTES // db.execute('PRAGMA page_size').fetchone()[0]}")
        with db:
            for statement in _SCHEMAS[version]:
                db.execute(statement)
            if version >= 2:
                db.executemany("INSERT INTO solids VALUES (?, ?)", record["solids"].items())
            if version >= 12:
                library.write(db, record["scripts"], extended=version >= 13)
            if version >= 14:
                reports.write(db, record["reports"])
            if version >= 15:
                cameras.write(db, record["camera_paths"], "part")
            doc = record["document"]
            extra = {k: v for k, v in doc.items() if k not in _FIELDS}
            db.execute("INSERT INTO document VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)",
                       [*(doc[k] for k in _FIELDS), _encode(extra)])
            for key in _SECTIONS:
                section = record[key]
                if key == "model" and version >= 5:
                    section = _write_code(db, section)
                db.execute(f"INSERT INTO {key} VALUES (1, ?)", (_encode(section),))
            for i, operation in enumerate(record["operations"]):
                oid = operation["operation_id"]
                fields = {k: v for k, v in operation.items() if k not in ("operation_id", "targets")}
                db.execute("INSERT INTO operations VALUES (?, ?, ?)", (i, oid, _encode(fields)))
                db.executemany("INSERT INTO operation_targets VALUES (?, ?, ?)",
                               ((oid, j, _encode(t)) for j, t in enumerate(operation["targets"])))


@contextmanager
def _reader(path, schemas, report_version, kind):
    """Read without materializing the file. Always stamp the same generation.

    WATCAD publishes by replacing a closed file. SQLite must never create
    journals or replay a source WAL. A changed generation aborts the read.
    """
    path = path.absolute()
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise StorageError("Select a regular WATCAD file.")
    with path.open("rb") as stream:
        header = stream.read(100)
        version = int.from_bytes(header[60:64], "big")
        if info.st_size > MAX_BYTES and (version not in schemas or version < report_version):
            raise StorageError("This document exceeds the 64 MiB file size limit.")
        if not header.startswith(b"SQLite format 3\0") or header[18:20] != b"\1\1":
            raise StorageError(f"Select a complete, single-file WATCAD {kind}.")
        stream.seek(0)
        digest = hashlib.file_digest(stream, "sha256").hexdigest()

    def unchanged():
        current = path.lstat()
        if (not os.path.samestat(info, current) or info.st_size != current.st_size
                or info.st_mtime_ns != current.st_mtime_ns or info.st_ctime_ns != current.st_ctime_ns):
            raise StorageError("The file changed while reading. Try again.")

    unchanged()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
        db.setconfig(sqlite3.SQLITE_DBCONFIG_TRUSTED_SCHEMA, False)
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_BYTES)
        db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 16384)
        db.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        db.execute("PRAGMA query_only=ON")
        if db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
            raise StorageError("This is not a WATCAD file.")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in schemas:
            raise StorageError(f"Unsupported WATCAD {kind} file version.")
        schema = schemas[version]
        statements = db.execute("SELECT sql FROM sqlite_schema WHERE sql IS NOT NULL").fetchmany(len(schema) + 1)
        if len(statements) != len(schema) or {s for s, in statements} != set(schema):
            raise StorageError(f"Unsupported or damaged WATCAD {kind} structure.")
        if db.execute("PRAGMA integrity_check(1)").fetchone() != ("ok",):
            raise StorageError(f"The {kind} failed the database integrity check.")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise StorageError(f"The {kind} contains an orphaned record.")
        if info.st_size > MAX_BYTES:
            # Report images may span GiBs. Bound the original CAD records
            # before allocating any lists, including models with many rows.
            _check_core_size(db, kind)
        yield db, version, digest
    unchanged()


def _check_core_size(db, kind):
    tables = ("document", "metadata", "model", "view_state", "operations", "references")
    if kind == "Part":
        tables += ("appearance", "validation", "solids", "operation_targets",
                   "code_sources", "code_versions", "code_bindings")
    remaining = MAX_BYTES
    for table in tables:
        columns = db.execute(f'PRAGMA table_info("{table}")')
        terms = "+".join(f'coalesce(length(CAST("{row[1]}" AS BLOB)),0)' for row in columns)
        remaining -= db.execute(f'SELECT coalesce(sum(16+{terms}),0) FROM "{table}"').fetchone()[0]
        if remaining < 0:
            raise StorageError(f"The {kind} model data exceeds the 64 MiB size limit.")


def _read(path):
    with _reader(path, _SCHEMAS, 14, "Part") as (db, version, digest):
        if db.execute('SELECT 1 FROM "references" LIMIT 1').fetchone():
            raise StorageError("External documents are not supported by this version.")

        row, = db.execute("SELECT * FROM document")
        doc = _decode(row[-1])
        if not isinstance(doc, dict) or doc.keys() & set(_FIELDS):
            raise StorageError("Invalid part identification.")
        doc.update(zip(_FIELDS, row[1:-1], strict=True))
        operations = {}
        for position, oid, data in db.execute("SELECT * FROM operations ORDER BY position"):
            fields = _decode(data)
            if (position != len(operations) or not isinstance(fields, dict)
                    or {"operation_id", "targets"} & fields.keys()):
                raise StorageError("Invalid change record.")
            operations[oid] = dict(fields, operation_id=oid, targets=[])
        for oid, position, data in db.execute("SELECT * FROM operation_targets ORDER BY operation_id, position"):
            targets = operations[oid]["targets"]
            if position != len(targets):
                raise StorageError("Invalid change target.")
            targets.append(_decode(data))
        record = {"document": doc, "operations": list(operations.values())}
        for key in _SECTIONS:
            (data,), = db.execute(f"SELECT payload FROM {key}")
            record[key] = _decode(data)
        if version >= 2:
            record["solids"] = dict(db.execute("SELECT solid_id, payload FROM solids"))
        if version >= 5:
            _read_code(db, record["model"])
        if version >= 12:
            record["scripts"] = library.read(db, extended=version >= 13)
        if version >= 14:
            record["reports"] = reports.read(db)
        if version >= 15:
            record["camera_paths"] = cameras.read(db, "part")
        _check_record(record, file_version=version)
        return record, FileStamp(doc["document_id"], doc["save_revision"], digest)


def inspect_path(path: Path) -> FileStamp | None:
    """Return None only for an absent target. Unknown files cannot be replaced."""
    with _errors("inspect"):
        _check_path(path)
        return _read(path)[1] if path.exists() else None


def read_part(path: Path) -> tuple[dict, FileStamp]:
    with _errors("open"):
        _check_path(path)
        return _read(path)


@contextmanager
def _publication_lock(path):
    """Keep Windows writers serialized after closing the target for replacement.

    Use a short, directory-local key so drive aliases and case variants share
    a lock. Exclusive creation never truncates an existing file. Windows
    removes the lock on last close, including after a worker crash.
    """
    if os.name != "nt":
        yield
        return
    key = hashlib.sha256(os.fsencode(os.path.normcase(path.resolve().name))).hexdigest()
    lock = path.with_name(f".watcad-{key}.lock")
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_TEMPORARY, 0o600)
    except FileExistsError as exc:
        raise StorageError("Another writer is saving this document. Try again.") from exc
    try:
        yield
    finally:
        os.close(fd)


def _lock_stream(stream):
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _publish(temp, path, expected, kind):
    _check_path(path, kind)
    conflict = "The file changed outside WATCAD. Choose Save As to keep your changes."
    if expected is None:
        # Atomic create without clobbering a file created after the picker closed.
        try:
            os.link(temp, path)
        except FileExistsError as error:
            raise StorageError(conflict) from error
        return
    if not path.is_file():
        raise StorageError(conflict)
    # Serialize the compare-and-replace step between WATCAD writers. Verify
    # the locked inode is still at this path and all its bytes are unchanged.
    with _publication_lock(path), path.open("r+b") as stream:
        _lock_stream(stream)
        original = os.fstat(stream.fileno())
        if not original.st_mode & 0o222:
            raise StorageError(f"This {kind.lower()} is read-only. Choose Save As.")
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected.digest:
            raise StorageError(conflict)
        temp.chmod(stat.S_IMODE(original.st_mode) & 0o777)
        current = path.lstat()
        if not os.path.samestat(original, current) or original.st_mtime_ns != current.st_mtime_ns:
            raise StorageError(conflict)
        if os.name == "nt":
            # Windows cannot replace the file while this handle is open.
            stream.close()
        os.replace(temp, path)


def write_part(path: Path, record: dict, expected: FileStamp | None) -> FileStamp:
    """Publish a validated snapshot, replacing only an explicitly accepted file."""
    with _errors("save"):
        _check_path(path)
        return _write_checked(path, record, expected, _serialize, _read, "Part")


def _write_checked(path, record, expected, writer, reader, kind):
    """Share the same validated, atomic publication protocol across document types."""
    if record.get("reports"):
        reports.check_space(path, record["reports"])
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".watcad-", delete=False) as stream:
        temp = Path(stream.name)
    try:
        writer(temp, record)
        # Windows _commit requires a handle opened for writing.
        with temp.open("r+b") as output:
            os.fsync(output.fileno())
            digest = hashlib.file_digest(output, "sha256").hexdigest()
        restored, stamp = reader(temp)
        if restored != record or stamp.digest != digest:
            raise StorageError(f"The temporary file failed verification. The {kind.lower()} was not saved.")
        _publish(temp, path, expected, kind)
        return stamp
    finally:
        with suppress(OSError):
            temp.unlink()
