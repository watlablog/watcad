"""The WATCAD SQLite container is independent of model evaluation."""

from contextlib import closing
from copy import deepcopy
import os
import sqlite3
from uuid import uuid4

import pytest

from watcad import storage
from watcad.storage import StorageError, inspect_path, read_part, write_part


def _uuid():
    return str(uuid4())


@pytest.fixture
def record():
    return {
        "document": {"document_id": _uuid(), "save_revision": _uuid(), "model_revision": _uuid(),
                     "kind": "Part", "name": "ブラケット A", "created_at": "2026-12-19T10:00:00Z",
                     "updated_at": "2026-12-19T10:15:00Z"},
        "metadata": {"schema_version": 1, "units": "mm", "kernel_commit": "test"},
        "model": {"angles": [12.5], "roles": [4605976100651988699, 2**63 - 1]},
        "appearance": [{"color": "#102030"}],
        "view_state": {"hidden_bodies": [10], "parallel_scale": 42.5},
        "validation": {"volume": 34.7},
        "operations": [
            {"operation_id": _uuid(), "action": "Edit", "targets": [{"id": 2}, {"id": 1}]},
            {"operation_id": _uuid(), "action": "Undo", "targets": [{"id": 2}]},
            {"operation_id": _uuid(), "action": "Save As", "targets": []},
        ],
    }


def _execute(path, statement):
    with closing(sqlite3.connect(path)) as db, db:
        return db.execute(statement).fetchall()


def test_movable_closed_file_and_change_records(tmp_path, record):
    path = tmp_path / "ブラケット A.watPart"
    assert inspect_path(path) is None
    stamp = write_part(path, record, None)
    assert stamp.document_id == record["document"]["document_id"]
    assert list(tmp_path.iterdir()) == [path]
    assert _execute(path, "PRAGMA integrity_check") == [("ok",)]
    assert _execute(path, "PRAGMA user_version") == [(1,)]
    assert _execute(path, "PRAGMA application_id") == [(storage.APPLICATION_ID,)]
    assert _execute(path, "SELECT count(*) FROM operation_targets") == [(3,)]
    assert _execute(path, 'SELECT * FROM "references"') == []
    # Exercise URI escaping, including '?' where the filesystem permits it.
    label = "移動 #2 %3f.WATPART" if os.name == "nt" else "moved #2 ?.WATPART"
    path = path.rename(tmp_path / label)
    assert inspect_path(path) == stamp
    assert read_part(path) == (record, stamp)
    record["document"]["save_revision"] = _uuid()
    updated = write_part(path, record, stamp)
    assert updated.document_id == stamp.document_id
    assert updated.save_revision != stamp.save_revision
    assert read_part(path) == (record, updated)
    assert list(tmp_path.iterdir()) == [path]


def test_replace_requires_exact_target_even_when_revision_kept(tmp_path, record):
    path = tmp_path / "existing.watPart"
    old = write_part(path, record, None)
    other = deepcopy(record)
    other["document"].update(document_id=_uuid(), source_document_id=old.document_id,
                             source_save_revision=old.save_revision)
    with pytest.raises(StorageError, match="changed"):
        write_part(path, other, None)
    _execute(path, """UPDATE document SET name='externally changed'""")
    with pytest.raises(StorageError, match="changed"):
        write_part(path, other, old)
    assert read_part(path)[0]["document"]["name"] == "externally changed"
    new = write_part(path, other, inspect_path(path))
    assert read_part(path) == (other, new)
    assert new.document_id != old.document_id
    path.unlink()
    with pytest.raises(StorageError, match="changed"):
        write_part(path, record, new)
    assert not path.exists()


def test_concurrent_writer_and_newer_schema_both_protect_the_existing_file(tmp_path, record):
    path = tmp_path / "locked.watPart"
    stamp = write_part(path, record, None)
    record["document"]["save_revision"] = _uuid()
    with path.open("r+b") as stream:
        storage._lock_stream(stream)
        with pytest.raises(StorageError):
            write_part(path, record, stamp)
    assert inspect_path(path) == stamp
    _execute(path, "PRAGMA user_version=2")
    with pytest.raises(StorageError, match="changed"):
        write_part(path, record, stamp)
    assert _execute(path, "PRAGMA user_version") == [(2,)]


def test_other_save_cannot_interleave_between_validation_and_replace(tmp_path, record, monkeypatch):
    path = tmp_path / "Race #1.watPart"
    stamp = write_part(path, record, None)
    record["document"]["save_revision"] = _uuid()
    other = deepcopy(record)
    other["document"]["save_revision"] = _uuid()
    replace = os.replace
    attempts = []

    def publish(temp, target):
        # On Windows the destination stream has already been closed here.
        attempts.append(target)
        if len(attempts) == 1:
            alias = path.with_name(path.name.lower()) if os.name == "nt" else path
            with pytest.raises(StorageError):
                write_part(alias, other, stamp)
            assert path.read_bytes()  # target still exists
        replace(temp, target)

    monkeypatch.setattr(os, "replace", publish)
    new = write_part(path, record, stamp)
    assert attempts == [path]
    assert read_part(path) == (record, new)
    assert list(tmp_path.iterdir()) == [path]


def test_unrecognized_truncated_or_oversize_input(tmp_path, record):
    path = tmp_path / "input.watPart"
    write_part(path, record, None)
    path.write_bytes(path.read_bytes()[:4096])
    with pytest.raises(StorageError):
        read_part(path)
    path.write_bytes(b"Not a SQLite part")
    with pytest.raises(StorageError):
        inspect_path(path)
    with path.open("r+b") as stream:
        stream.truncate(storage.MAX_BYTES + 1)
    with pytest.raises(StorageError, match="size limit"):
        read_part(path)


@pytest.mark.parametrize("sql", [
    "PRAGMA user_version=2",
    "PRAGMA application_id=0",
    "UPDATE document SET kind='Product'",
    "UPDATE document SET document_id='bad id'",
    "UPDATE document SET extra='{not json}'",
    """UPDATE model SET payload='{"x":1, "x":2}'""",
    """UPDATE model SET payload='{"x":1e900}'""",
    """UPDATE metadata SET payload='{"schema_version":1, "units":"cm"}'""",
    """UPDATE metadata SET payload='{"schema_version":1, "units":"mm", "api_version":2}'""",
    "DELETE FROM model",
    "DELETE FROM operations WHERE position=0",
    "UPDATE operation_targets SET operation_id='orphan' WHERE position=1",
    """INSERT INTO "references" VALUES ('a', 'b', 'c', 'd', NULL, NULL)""",
    "CREATE VIEW unexpected AS SELECT 1",
])
def test_unknown_or_corrupt_files_are_not_accepted_for_open_or_replace(tmp_path, record, sql):
    path = tmp_path / "input.watPart"
    write_part(path, record, None)
    _execute(path, sql)
    image = path.read_bytes()
    with pytest.raises(StorageError):
        inspect_path(path)
    with pytest.raises(StorageError):
        read_part(path)
    assert path.read_bytes() == image


@pytest.mark.parametrize("failure", ["fsync", "replace", "serialization", "verify", "read_only"])
def test_failed_save_preserves_exact_bytes_and_cleans_up(tmp_path, record, monkeypatch, failure):
    path = tmp_path / "safe.watPart"
    stamp = write_part(path, record, None)
    image = path.read_bytes()
    record["document"]["save_revision"] = _uuid()

    def fail(*args):
        raise OSError("simulated disk failure")

    if failure == "serialization":
        record["model"]["angles"].append(float("nan"))
    elif failure == "verify":
        monkeypatch.setattr(storage, "_read", lambda p: ({}, stamp))
    elif failure == "read_only":
        path.chmod(0o444)
    else:
        monkeypatch.setattr(storage.os, failure, fail)
    with pytest.raises(StorageError):
        write_part(path, record, stamp)
    assert path.read_bytes() == image
    assert list(tmp_path.iterdir()) == [path]


def test_fsync_uses_writable_handle(tmp_path, record, monkeypatch):
    fsync = os.fsync
    flushed = []

    def check(fd):
        os.write(fd, b"")  # _commit / FlushFileBuffers requires write access.
        fsync(fd)
        flushed.append(fd)

    monkeypatch.setattr(os, "fsync", check)
    write_part(tmp_path / "Sync.watPart", record, None)
    assert len(flushed) == 1


def test_wrong_suffix_sidecar_or_symlink_cannot_redirect_a_save(tmp_path, record):
    path = tmp_path / "part.watPart"
    with pytest.raises(StorageError, match="watPart"):
        write_part(path.with_suffix(".watProduct"), record, None)
    stamp = write_part(path, record, None)
    alias = tmp_path / "link.watPart"
    alias.symlink_to(path)
    with pytest.raises(StorageError, match="symbolic link"):
        write_part(alias, record, stamp)
    (tmp_path / "part.watPart-wal").touch()
    with pytest.raises(StorageError, match="pending"):
        write_part(path, record, stamp)
    assert alias.is_symlink()
