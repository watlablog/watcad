"""Single-file WATCAD part storage. Only closed, verified images reach the destination."""

from contextlib import closing, contextmanager, suppress
from dataclasses import dataclass
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
from uuid import UUID


SCHEMA_VERSION = 4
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
# Versions 3 and 4 extend the typed model payload with Booleans and measures.
_SCHEMAS = {1: _SCHEMA_V1, 2: _SCHEMA_V2, 3: _SCHEMA_V2, SCHEMA_VERSION: _SCHEMA_V2}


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
            raise StorageError("This part exceeds the 64 MiB file size limit.") from error
        raise StorageError(f"Could not {action} the part. Invalid or damaged WATCAD data.") from error


def _check_path(path):
    if path.suffix.lower() != ".watpart":
        raise StorageError("Select a .watPart file.")
    if path.is_symlink():
        raise StorageError("Select the original part file instead of a symbolic link.")
    if any(path.with_name(path.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise StorageError("The part has pending database files. Close other editors before continuing.")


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
    if set(record) != sections:
        raise StorageError("Unexpected sections in the part file.")
    for section in record:
        expected = list if section in ("appearance", "operations") else dict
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


def _serialize(record):
    _check_record(record)
    version = record["metadata"]["schema_version"]
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(f"PRAGMA application_id={APPLICATION_ID}")
        db.execute(f"PRAGMA user_version={version}")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute(f"PRAGMA max_page_count={MAX_BYTES // db.execute('PRAGMA page_size').fetchone()[0]}")
        with db:
            for statement in _SCHEMAS[version]:
                db.execute(statement)
            if version >= 2:
                db.executemany("INSERT INTO solids VALUES (?, ?)", record["solids"].items())
            doc = record["document"]
            extra = {k: v for k, v in doc.items() if k not in _FIELDS}
            db.execute("INSERT INTO document VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)",
                       [*(doc[k] for k in _FIELDS), _encode(extra)])
            for key in _SECTIONS:
                db.execute(f"INSERT INTO {key} VALUES (1, ?)", (_encode(record[key]),))
            for i, operation in enumerate(record["operations"]):
                oid = operation["operation_id"]
                fields = {k: v for k, v in operation.items() if k not in ("operation_id", "targets")}
                db.execute("INSERT INTO operations VALUES (?, ?, ?)", (i, oid, _encode(fields)))
                db.executemany("INSERT INTO operation_targets VALUES (?, ?, ?)",
                               ((oid, j, _encode(t)) for j, t in enumerate(operation["targets"])))
        return db.serialize()


def _deserialize(image):
    if not image.startswith(b"SQLite format 3\0") or image[18:20] != b"\1\1":
        raise StorageError("Select a complete, single-file WATCAD part.")
    # Read the exact bytes that were stamped. No SQL, triggers or extensions
    # supplied by a file are used as a loading protocol.
    with closing(sqlite3.connect(":memory:")) as db:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
        db.setconfig(sqlite3.SQLITE_DBCONFIG_TRUSTED_SCHEMA, False)
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_BYTES)
        db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 16384)
        db.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        db.deserialize(image)
        db.execute("PRAGMA query_only=ON")
        if db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
            raise StorageError("This is not a WATCAD file.")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in _SCHEMAS:
            raise StorageError("Unsupported WATCAD file version.")
        schema = _SCHEMAS[version]
        statements = db.execute("SELECT sql FROM sqlite_schema WHERE sql IS NOT NULL").fetchmany(len(schema) + 1)
        if len(statements) != len(schema) or {s for s, in statements} != set(schema):
            raise StorageError("Unsupported or damaged WATCAD file structure.")
        if db.execute("PRAGMA integrity_check(1)").fetchone() != ("ok",):
            raise StorageError("The part failed the database integrity check.")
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
        _check_record(record, file_version=version)
        return record


def _read(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise StorageError("Select a regular part file.")
    if info.st_size > MAX_BYTES:
        raise StorageError("This part exceeds the 64 MiB file size limit.")
    with path.open("rb") as stream:
        image = stream.read(info.st_size + 1)
    if len(image) != info.st_size:
        raise StorageError("The part changed while reading. Try again.")
    record = _deserialize(image)
    doc = record["document"]
    return record, FileStamp(doc["document_id"], doc["save_revision"], hashlib.sha256(image).hexdigest())


def inspect_path(path: Path) -> FileStamp | None:
    """Return None only for an absent target. Unknown files cannot be replaced."""
    with _errors("inspect"):
        _check_path(path)
        return _read(path)[1] if path.exists() else None


def read_part(path: Path) -> tuple[dict, FileStamp]:
    with _errors("open"):
        _check_path(path)
        return _read(path)


def _publish(temp, path, expected):
    _check_path(path)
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
    with path.open("r+b") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        original = os.fstat(stream.fileno())
        if not original.st_mode & 0o222:
            raise StorageError("This part is read-only. Choose Save As.")
        if original.st_size > MAX_BYTES or hashlib.file_digest(stream, "sha256").hexdigest() != expected.digest:
            raise StorageError(conflict)
        temp.chmod(stat.S_IMODE(original.st_mode) & 0o777)
        current = path.lstat()
        if not os.path.samestat(original, current) or original.st_mtime_ns != current.st_mtime_ns:
            raise StorageError(conflict)
        os.replace(temp, path)


def write_part(path: Path, record: dict, expected: FileStamp | None) -> FileStamp:
    """Publish a validated snapshot, replacing only an explicitly accepted file."""
    with _errors("save"):
        _check_path(path)
        image = _serialize(record)
        stream = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".watcad-", delete=False)
        temp = Path(stream.name)
        try:
            with stream as output:
                output.write(image)
                output.flush()
                os.fsync(output.fileno())
            restored, stamp = _read(temp)
            if restored != record or stamp.digest != hashlib.sha256(image).hexdigest():
                raise StorageError("The temporary file failed verification. The part was not saved.")
            _publish(temp, path, expected)
            return stamp
        finally:
            with suppress(OSError):
                temp.unlink()
