"""SQLite assembly identities, portability and publication safety."""

from contextlib import closing
from copy import deepcopy
import os
from pathlib import Path
import sqlite3
from uuid import uuid4

import pytest

from watcad.assembly import capture_lock, solve_product
from watcad.product import ProductHistory
from watcad.productfile import inspect_path, mark_saved, read_product, save_candidate
from watcad.storage import APPLICATION_ID, StorageError, _lock_stream, read_part


VIEW = dict(style="soft", camera=dict(position=[20, 10, 40], focal_point=[1, 0, 0], up=[0, 1, 0],
                                      rotation_center=[1, 2, 3], parallel_scale=120))


def publish(h, path, expected=None):
    record, stamp = save_candidate(h, path, VIEW, expected)
    mark_saved(h, path, record, stamp)
    return stamp


def linked(folder):
    h = ProductHistory()
    doc = h.draft()
    parent = doc.add_node("Internal", name="Pins")["id"]
    link = dict(document_id=str(uuid4()), revision=str(uuid4()), path=folder / "Parts" / "ピン #1.watPart")
    first = doc.add_node("Part", parent, **link)
    second = doc.add_node("Part", parent, visible=False, **link)
    nested = doc.add_node("Product", path=folder / "Top.watProduct", document_id=str(uuid4()),
                          revision=str(uuid4()))
    c = doc.add_constraint("Fix", [dict(node=first["id"])], parent)
    capture_lock(doc, c)
    doc, _, _ = solve_product(doc, {})
    doc.add_constraint("Offset", [dict(node=second["id"], kind="geometry", id=14, edge=7, signature="e"),
                                  dict(node=nested["id"], path=["group", "screw"], kind="face",
                                       body=2, key=["face", [[3, 4611686018427387904]]],
                                       surface_type="cylinder")], value=3)
    h.commit(doc)
    h.active_id = parent
    return h


def test_first_save_keeps_uuid_and_writes_only_relative_references(tmp_path):
    h = linked(tmp_path)
    path = tmp_path / "Fixture.watProduct"
    uid, rev = h.session.document_id, h.session.model_revision
    assert inspect_path(path) is None
    record, stamp = save_candidate(h, path, VIEW, None)
    assert h.session.path is None and h.document.name == "Product" and h.dirty
    assert record["metadata"]["schema_version"] == 1
    mark_saved(h, path, record, stamp)
    assert not h.dirty and h.document.name == "Fixture"
    assert h.session.document_id == uid and h.session.model_revision == rev
    assert inspect_path(path) == stamp and list(tmp_path.iterdir()) == [path]
    assert str(tmp_path).encode() not in path.read_bytes()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA application_id").fetchone() == (APPLICATION_ID,)
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        rows = list(db.execute('SELECT relative_path, document_id FROM "references"'))
        assert rows[0] == rows[1] and rows[0][0] == "Parts/ピン #1.watPart"
        assert rows[2][0] == "Top.watProduct"
    # No source files exist. Opening the structure never evaluates links or a pending mate.
    restored, view = read_product(path)
    assert restored.document == h.document
    assert restored.document.pending and len(restored.document.applied) == 1
    assert len(restored.document.constraints) == 2
    assert not restored.undo_stack and not restored.redo_stack
    assert restored.session.operations == h.session.operations
    assert restored.active_id == h.active_id and view == dict(VIEW, active_id=h.active_id)
    renamed = path.rename(tmp_path / "Moved.WATPRODUCT")
    assert read_product(renamed)[0].document == h.document


def test_relocation_save_as_and_undo_preserve_the_intended_source(tmp_path):
    project = tmp_path / "Assembly"
    project.mkdir()
    h = linked(project)
    first = project / "A.watProduct"
    publish(h, first)
    assert h.undo() and h.document.name == "A" and h.redo() and not h.dirty
    parent = project.rename(tmp_path / "Renamed Folder")
    path = parent / first.name
    h, _ = read_product(path)
    reference = str(parent / "Parts" / "ピン #1.watPart")
    assert h.document.nodes[1]["path"] == reference
    previous = deepcopy(h.session)
    original = path.read_bytes()
    other = tmp_path / "B.watProduct"
    publish(h, other)
    assert h.session.document_id != previous.document_id
    assert h.session.source["source_document_id"] == previous.document_id
    assert h.session.source["source_save_revision"] == previous.save_revision
    assert h.document.name == "B" and path.read_bytes() == original
    reopened, _ = read_product(other)
    assert reopened.document.nodes[1]["path"] == reference
    assert reopened.session.model_revision == previous.model_revision
    assert reopened.document == h.document
    uid, revision = h.session.document_id, h.session.save_revision
    publish(h, other, h.session.stamp)
    assert h.session.document_id == uid and h.session.save_revision != revision


def test_named_root_and_empty_product(tmp_path):
    h = ProductHistory()
    doc = h.draft()
    doc.rename("root", "Main Assembly")
    h.commit(doc)
    path = tmp_path / "assembly.watProduct"
    publish(h, path)
    h, _ = read_product(path)
    assert h.document.name == "Main Assembly"
    assert not h.document.nodes and not h.document.constraints


def test_unsaved_external_and_direct_self_links_do_not_produce_a_file(tmp_path):
    h = ProductHistory()
    doc = h.draft()
    n = doc.add_node("Product", document_id=str(uuid4()), revision=str(uuid4()))
    h.commit(doc)
    path = tmp_path / "S.watProduct"
    with pytest.raises(StorageError, match="Save the source"):
        save_candidate(h, path, VIEW)
    n["path"] = str(path)
    h.commit(doc)
    with pytest.raises(StorageError, match="itself"):
        save_candidate(h, path, VIEW)
    n["document_id"] = h.session.document_id
    with pytest.raises(ValueError, match="itself"):
        h.commit(doc)
    assert not path.exists() and h.session.path is None


@pytest.mark.parametrize("sql", [
    "PRAGMA user_version=42",
    "PRAGMA application_id=0",
    "CREATE VIEW unknown AS SELECT * FROM document",
    "UPDATE document SET kind='Part'",
    "UPDATE document SET document_id='broken'",
    """UPDATE "references" SET relative_path='/tmp/file.watPart'""",
    """UPDATE "references" SET relative_path='other.watAnalysis'""",
    """UPDATE "references" SET document_id=(SELECT document_id FROM document)""",
    """DELETE FROM "references" """,
    """UPDATE model SET payload=json_set(payload, '$.nodes[0].parent', json_extract(payload, '$.nodes[0].id'))""",
    """UPDATE model SET payload=json_set(payload, '$.nodes[1].pose[6]', 2)""",
    """UPDATE model SET payload=json_set(payload, '$.constraints[1].targets[1].index', 3)""",
    """UPDATE model SET payload=json_set(payload, '$.constraints[1].targets[1].surface_type', '')""",
    """UPDATE model SET payload=json_set(payload, '$.constraints[1].targets[1].key[0]', 'arc')""",
    """UPDATE model SET payload=json_set(payload, '$.constraints[1].targets[0].path', json_array('sub'))""",
    """UPDATE model SET payload=json_set(payload, '$.constraints', json_object())""",
    """UPDATE model SET payload=json_set(payload, '$.applied[0].locks[0][6]', 3)""",
    """UPDATE metadata SET payload=json_set(payload, '$.schema_version', json('true'))""",
    """UPDATE operations SET payload=json_set(payload, '$.targets[0]', 2)""",
    """UPDATE view_state SET payload=json_set(payload, '$.camera.parallel_scale', 0)""",
    """UPDATE view_state SET payload=json_set(payload, '$.camera.position[1]', 'abc')""",
    """UPDATE view_state SET payload=json_set(payload, '$.active_id', 'missing')""",
])
def test_corrupt_products_cannot_open_or_replace(tmp_path, sql):
    h = linked(tmp_path)
    path = tmp_path / "P.watProduct"
    original = publish(h, path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(sql)
    bad = path.read_bytes()
    with pytest.raises(StorageError):
        inspect_path(path)
    with pytest.raises(StorageError):
        read_product(path)
    with pytest.raises(StorageError, match="changed"):
        save_candidate(h, path, VIEW, original)
    assert path.read_bytes() == bad


def test_overwrite_requires_acceptance_and_keeps_old_bytes_on_failure(tmp_path, monkeypatch):
    h = linked(tmp_path)
    path = tmp_path / "P.watProduct"
    original = publish(h, path)
    old = path.read_bytes()
    with pytest.raises(StorageError, match="changed"):
        save_candidate(h, path, VIEW, None)
    with path.open("r+b") as stream:
        _lock_stream(stream)
        with pytest.raises(StorageError):
            save_candidate(h, path, VIEW, original)
    alias = tmp_path / "Alias.watProduct"
    alias.symlink_to(path)
    with pytest.raises(StorageError, match="symbolic link"):
        read_product(alias)
    with pytest.raises(StorageError, match="symbolic link"):
        save_candidate(h, alias, VIEW, original)
    alias.unlink()

    def fail(*args):
        raise OSError("simulated failure")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(StorageError):
        save_candidate(h, path, VIEW, original)
    assert path.read_bytes() == old
    assert list(tmp_path.iterdir()) == [path]
    assert h.session.stamp == original


def test_part_and_product_extension_and_schema_both_matter(tmp_path):
    product = tmp_path / "P.watProduct"
    part = tmp_path / "P.watPart"
    publish(ProductHistory(), product)
    with pytest.raises(StorageError):
        read_part(product)
    with pytest.raises(StorageError):
        read_product(Path("sample.watPart"))
    part.write_bytes(product.read_bytes())
    with pytest.raises(StorageError):
        read_part(part)
    example = Path(__file__).resolve().parents[1] / "docs" / "m24" / "Plate R1.watPart"
    product.write_bytes(example.read_bytes())
    with pytest.raises(StorageError):
        read_product(product)
