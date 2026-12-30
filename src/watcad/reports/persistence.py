"""Inert Markdown documents and deduplicated binary assets shared by all owners.

SQLite is only a transport. Snapshot bytes survive Save As, source replacement,
clipboard use and Undo. No open SQLite connection leaks into geometry workers.
"""
from __future__ import annotations

from functools import partial
from hashlib import sha256
from itertools import zip_longest
import os
from pathlib import Path
import shutil
import tempfile

from .library import Asset, Binding, Blob, Capture, Entry, Library, Usage

CHUNK = 1024**2
_IMAGE_WARNING = 2 * 1024**3
_FILE_WARNING = 4 * 1024**3
_MAX_ROWS = 250_000
_MAX_TEXT = 128 * 1024**2
SCHEMA = (
    "CREATE TABLE markdown_folders (uid TEXT PRIMARY KEY, parent_kind TEXT NOT NULL, parent_id ANY, "
    "position INTEGER NOT NULL, name TEXT NOT NULL, description TEXT NOT NULL, revision INTEGER NOT NULL, "
    "created_at TEXT NOT NULL, updated_at TEXT NOT NULL) STRICT",
    "CREATE TABLE markdown_documents (uid TEXT PRIMARY KEY, folder_id TEXT NOT NULL REFERENCES markdown_folders(uid), "
    "position INTEGER NOT NULL, name TEXT NOT NULL, description TEXT NOT NULL, source TEXT NOT NULL, "
    "revision INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, "
    "binding_count INTEGER NOT NULL, usage_count INTEGER NOT NULL) STRICT",
    "CREATE TABLE markdown_bindings (document_id TEXT NOT NULL REFERENCES markdown_documents(uid), "
    "position INTEGER NOT NULL, alias TEXT NOT NULL, kind TEXT NOT NULL, target TEXT NOT NULL, "
    "PRIMARY KEY(document_id,position)) STRICT, WITHOUT ROWID",
    "CREATE TABLE asset_usages (document_id TEXT NOT NULL REFERENCES markdown_documents(uid), "
    "position INTEGER NOT NULL, uid TEXT UNIQUE NOT NULL, asset TEXT NOT NULL, inserted_at TEXT NOT NULL, "
    "PRIMARY KEY(document_id,position)) STRICT, WITHOUT ROWID",
    "CREATE TABLE asset_blobs (digest TEXT PRIMARY KEY, size INTEGER NOT NULL) STRICT",
    "CREATE TABLE asset_chunks (digest TEXT NOT NULL REFERENCES asset_blobs(digest), position INTEGER NOT NULL, "
    "payload BLOB NOT NULL, PRIMARY KEY(digest,position)) STRICT, WITHOUT ROWID",
    "CREATE TABLE assets (uid TEXT PRIMARY KEY, name TEXT NOT NULL, mime TEXT NOT NULL, width INTEGER NOT NULL, "
    "height INTEGER NOT NULL, created_at TEXT NOT NULL, digest TEXT NOT NULL REFERENCES asset_blobs(digest), "
    "source TEXT NOT NULL, modified_at TEXT NOT NULL) STRICT",
    "CREATE TABLE capture_views (uid TEXT PRIMARY KEY, name TEXT NOT NULL, settings TEXT NOT NULL, "
    "fingerprint TEXT NOT NULL, asset TEXT NOT NULL, updated_at TEXT NOT NULL) STRICT",
)


def stored_size(library):
    return sum({a.blob.digest: a.blob.size for a in library.assets.values()}.values())


def size_warning(library, estimated_file_bytes=0, *, kind="Part"):
    """Advisory thresholds only, distinct from bytes available for safe staging."""
    total = stored_size(library)
    estimates = []
    if total >= _IMAGE_WARNING:
        estimates.append(f"{total / 1024**3:.2f} GiB of embedded images")
    if kind in ("Part", "Product") and max(total, estimated_file_bytes) >= _FILE_WARNING:
        estimates.append(f"estimated .wat{kind} size of at least 4 GiB")
    return ("Large document: " + ", ".join(estimates) + ". Consider Asset Manager to reduce the size."
            if estimates else "")


def check_space(path, library):
    size = stored_size(library)
    if size and shutil.disk_usage(Path(path).parent).free < size:
        raise ValueError("Not enough free space for the embedded images. Choose another volume.")


class _Snapshot:
    """Anonymous private file shared by immutable ranges, including across a Pipe."""

    def __init__(self, file=None):
        self.file = file if file is not None else tempfile.TemporaryFile(prefix="watcad-assets-")

    def chunks(self, offset, size):
        while size > 0:
            amount = min(CHUNK, size)
            if hasattr(os, "pread"):
                data = os.pread(self.file.fileno(), amount, offset)
            else:
                self.file.seek(offset)
                data = self.file.read(amount)
            if len(data) != amount:
                raise ValueError("Incomplete embedded image snapshot.")
            yield data
            offset += amount
            size -= amount

    def __reduce__(self):
        # The modeling process sends Part documents in both directions. A
        # shared descriptor avoids putting gigabytes of image data on the Pipe.
        from multiprocessing.reduction import DupFd
        return _from_handle, (DupFd(self.file.fileno()),)


def _from_handle(handle):
    return _Snapshot(os.fdopen(handle.detach(), "rb"))


def blob_from_bytes(data):
    snapshot = _Snapshot()
    snapshot.file.write(data)
    snapshot.file.flush()
    return Blob(sha256(data).hexdigest(), len(data), partial(snapshot.chunks, 0, len(data)))


def _write_blob(db, blob):
    size, check = 0, sha256()
    db.execute("INSERT INTO asset_blobs VALUES (?,?)", (blob.digest, blob.size))
    for i, chunk in enumerate(blob.chunks()):
        if not 0 < len(chunk) <= CHUNK or size + len(chunk) > blob.size:
            raise ValueError("Invalid image chunk size.")
        size += len(chunk)
        check.update(chunk)
        db.execute("INSERT INTO asset_chunks VALUES (?,?,?)", (blob.digest, i, chunk))
    if size != blob.size or check.hexdigest() != blob.digest:
        raise ValueError("Embedded image checksum mismatch.")


def write(db, library):
    library.validate()
    for e in library.items.values():
        if e.kind == "folder":
            db.execute("INSERT INTO markdown_folders VALUES (?,?,?,?,?,?,?,?,?)",
                       (e.uid, *e.parent, e.position, e.name, e.description, e.revision, e.created_at, e.updated_at))
    for e in library.items.values():
        if e.kind != "document":
            continue
        db.execute("INSERT INTO markdown_documents VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (e.uid, e.parent[1], e.position, e.name, e.description, e.source, e.revision, e.created_at,
                    e.updated_at, len(e.bindings), len(e.usages)))
        db.executemany("INSERT INTO markdown_bindings VALUES (?,?,?,?,?)",
                       ((e.uid, n, b.alias, b.kind, b.target) for n, b in enumerate(e.bindings)))
        db.executemany("INSERT INTO asset_usages VALUES (?,?,?,?,?)",
                       ((e.uid, n, u.uid, u.asset, u.inserted_at) for n, u in enumerate(e.usages)))
    seen = {}
    for a in library.assets.values():
        blob = a.blob
        existing = seen.get(blob.digest)
        if existing is None:
            _write_blob(db, blob)
            seen[blob.digest] = blob
        elif existing is not blob and (existing.size != blob.size or any(
                x != y for x, y in zip_longest(existing.chunks(), blob.chunks()))):
            raise ValueError("Conflicting embedded image data.")
        db.execute("INSERT INTO assets VALUES (?,?,?,?,?,?,?,?,?)",
                   (a.uid, a.name, a.mime, a.width, a.height, a.created_at, blob.digest, a.source, a.modified_at))
    db.executemany("INSERT INTO capture_views VALUES (?,?,?,?,?,?)", (
        (c.uid, c.name, c.settings, c.fingerprint, c.asset, c.updated_at) for c in library.captures.values()))


def _snapshot_blob(db, backing, digest, size):
    if not 0 < size <= 128 * CHUNK or len(digest) != 64:
        raise ValueError("Invalid embedded image descriptor.")
    offset, length, check = backing.file.tell(), 0, sha256()
    rows = db.execute("SELECT position,payload FROM asset_chunks WHERE digest=? ORDER BY position", (digest,))
    for i, (pos, data) in enumerate(rows):
        if i != pos or not 0 < len(data) <= CHUNK or length + len(data) > size:
            raise ValueError("Missing or invalid image chunk.")
        length += len(data)
        check.update(data)
        backing.file.write(data)
    if length != size or check.hexdigest() != digest:
        raise ValueError("Incomplete or damaged embedded image.")
    return Blob(digest, size, partial(backing.chunks, offset, size))


def read(db):
    library = Library()
    remaining, budget = _MAX_ROWS, _MAX_TEXT

    def rows(sql, *args):
        nonlocal remaining, budget
        for row in db.execute(sql, args):
            remaining -= 1
            budget -= sum(len(v.encode()) for v in row if isinstance(v, str))
            if remaining < 0 or budget < 0:
                raise ValueError("Too many report objects or excessive report metadata.")
            yield row

    def ordered(table, uid, count, factory):
        values = []
        for _, pos, *data in rows(f"SELECT * FROM {table} WHERE document_id=? ORDER BY position", uid):
            if pos != len(values) or pos >= count:
                raise ValueError("Invalid report reference sequence.")
            values.append(factory(*data))
        if len(values) != count:
            raise ValueError("Incomplete report references.")
        return tuple(values)

    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Orphaned report data.")
    for uid, kind, key, pos, name, desc, rev, created, updated in rows("SELECT * FROM markdown_folders"):
        if type(key) not in (int, str, type(None)) or len(kind) > 32 or isinstance(key, str) and len(key) > 128:
            raise ValueError("Invalid Markdown folder location.")
        library.items[uid] = Entry(uid, "folder", (kind, key), pos, name, desc, "", rev, created, updated)
    for uid, parent, pos, name, desc, source, rev, created, updated, nb, nu in rows("SELECT * FROM markdown_documents"):
        if uid in library.items:
            raise ValueError("Duplicate Markdown document ID.")
        bindings = ordered("markdown_bindings", uid, nb, Binding)
        usages = ordered("asset_usages", uid, nu, Usage)
        library.items[uid] = Entry(uid, "document", ("folder", parent), pos, name, desc, source,
                                   rev, created, updated, bindings, usages)
    blobs = {}
    backing = None
    for digest, size in rows("SELECT * FROM asset_blobs"):
        if backing is None:
            backing = _Snapshot()
        blobs[digest] = _snapshot_blob(db, backing, digest, size)
    if backing is not None:
        backing.file.flush()
    for uid, name, mime, width, height, created, digest, source, modified in rows("SELECT * FROM assets"):
        library.assets[uid] = Asset(uid, name, mime, width, height, created, blobs[digest], source, modified)
    if set(blobs) != {a.blob.digest for a in library.assets.values()}:
        raise ValueError("Unreferenced embedded image content.")
    for row in rows("SELECT * FROM capture_views"):
        library.captures[row[0]] = Capture(*row)
    library.validate()
    return library
