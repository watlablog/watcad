"""Inert Part scripts, transactional edits, and clipboard ownership."""

from contextlib import closing
import json
import sqlite3

import pytest

from watcad import bodycopy, elementcopy
from watcad.dependencies import Deletion
from watcad.document import History, PartDocument, evaluate, sample_document
from watcad.partfile import load_history, save_candidate
from watcad.pyscript.library import ROOT, ScriptLibrary, owners
from watcad.session import mark_saved, prepare_save
from watcad.storage import StorageError, read_part, write_part

from test_bodyfile import VIEW
from test_boolean_file import block, nested
from test_codehistory import generated


def library(parent=ROOT):
    scripts = ScriptLibrary()
    folder = scripts.add_folder(parent)
    sub = scripts.add_folder(("folder", folder), "収束")
    uid = scripts.add_script(sub, "計算", "print(1)", "説明文")
    scripts.edit(uid, source="raise RuntimeError('never run on load')")
    return scripts, folder, uid


def test_script_edits_do_not_rebuild_or_advance_the_part_revision(monkeypatch):
    doc = sample_document()
    snapshot = evaluate(doc)
    history = History(doc, snapshot)
    revision = history.session.model_revision
    monkeypatch.setattr("watcad.document._resolved_document", lambda *a: pytest.fail("unexpected rebuild"))
    monkeypatch.setattr("watcad.session._changes", lambda *a: pytest.fail("unexpected CAD diff"))
    scripts, folder, uid = library(("body", 0))
    assert history.commit_scripts(scripts) and history.dirty
    assert not history.commit_scripts(scripts)
    assert history.scripts_only_step() and not history.scripts_only_step(redo=True)
    scripts.remove([folder])
    assert uid in history.document.scripts.items
    assert history.undo() and not history.dirty and not history.document.scripts
    assert history.scripts_only_step(redo=True)
    assert history.redo() and history.dirty and history.snapshot is snapshot
    assert history.session.model_revision == revision and history.revision == 3
    for op in history.session.operations:
        assert op["before"] == op["after"] == revision and op["targets"] == []
        assert op["script_ids"] == sorted(history.document.scripts.items)
        assert "RuntimeError" not in json.dumps(op)
    invalid = ScriptLibrary()
    invalid.add_folder(("body", 9999))
    with pytest.raises(ValueError):
        history.commit_scripts(invalid)
    assert history.revision == 3


def test_script_tables_roundtrip_and_script_free_snapshots(tmp_path):
    doc = PartDocument()
    history = History(doc, evaluate(doc))
    scripts, folder, uid = library()
    empty = scripts.add_folder(("body", 0))
    history.commit_scripts(scripts)
    path = tmp_path / "First.watPart"
    record, stamp = save_candidate(history, path, VIEW, None)
    mark_saved(history, path, record, stamp)
    assert not history.dirty
    assert record["metadata"]["schema_version"] == 12
    assert record["scripts"] == scripts and "scripts" not in record["model"]
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM python_folders").fetchone() == (3,)
        assert db.execute("SELECT uid,revision FROM python_scripts").fetchall() == [(uid, 2)]
    original = path.read_bytes()
    opened, _ = load_history(path)
    assert opened.document.scripts == scripts and not opened.dirty and not opened.undo_stack
    fork, _ = save_candidate(opened, tmp_path / "Fork.watPart", VIEW, None)
    assert fork["document"]["document_id"] != stamp.document_id and fork["scripts"] == scripts
    assert path.read_bytes() == original
    worker = prepare_save(history, path, VIEW, include_scripts=False)
    assert worker["metadata"]["schema_version"] == 1 and "scripts" not in worker
    assert "script_ids" not in worker["operations"][0] and history.session.operations[0]["script_ids"]
    scripts.remove([folder, empty])
    history.commit_scripts(scripts)
    old, _ = save_candidate(history, path, VIEW, stamp)
    assert old["metadata"]["schema_version"] == 1 and "scripts" not in read_part(path)[0]
    assert not load_history(path)[0].document.scripts


def test_invalid_script_records_fail_before_evaluation(tmp_path):
    doc = PartDocument()
    doc.scripts, _, _ = library(("body", 0))
    path = tmp_path / "Bad.watPart"
    record, stamp = save_candidate(History(doc, evaluate(doc)), path, VIEW, None)
    record["scripts"].add_folder(("group", 99))
    write_part(path, record, stamp)
    with pytest.raises(ValueError, match="location"):
        load_history(path, evaluator=lambda _: pytest.fail("unexpected CAD evaluation"))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE python_scripts SET source='changed'")
    with pytest.raises(StorageError):
        load_history(path, evaluator=lambda _: pytest.fail("unexpected CAD evaluation"))


def test_general_scripts_coexist_with_inert_cad_python_sources(tmp_path):
    history = generated()
    original = history.document.source_versions
    revision = history.session.model_revision
    scripts, _, _ = library()
    history.commit_scripts(scripts)
    path = tmp_path / "Combined.watPart"
    save_candidate(history, path, VIEW, None)
    opened, _ = load_history(path)
    assert opened.document.scripts == scripts
    assert opened.document.source_versions == original
    assert opened.session.model_revision == revision
    assert opened.session.operations[0]["source_versions"]
    assert "source_versions" not in opened.session.operations[-1]
    assert "script_ids" not in opened.session.operations[0]


@pytest.mark.parametrize("kind", ["body", "group"])
def test_delete_owner_rescues_nested_folders_in_one_undo(kind):
    doc = PartDocument()
    body = doc.add_body()["id"]
    group = doc.add_group(body_id=body)["id"]
    doc.scripts, folder, uid = library(("group", group))
    body_folder = doc.scripts.add_folder(("body", body))
    doc.scripts.add_folder()
    history = History(doc, evaluate(doc))
    selected = ("body", body) if kind == "body" else ("group", group)
    draft = Deletion(history.document, history.snapshot, [selected]).draft()
    history.commit(draft, evaluate(draft))
    rescued = history.document.scripts
    assert not history.scripts_only_step()
    assert rescued.items[folder].parent == ROOT and rescued.items[uid] == doc.scripts.items[uid]
    assert rescued.items[body_folder].parent == (ROOT if kind == "body" else ("body", body))
    rescued.validate(owners(history.document))
    assert history.undo() and history.document.scripts == doc.scripts
    assert history.redo() and history.document.scripts == rescued


def test_body_and_shapeset_copy_remap_only_included_anchors():
    src = sample_document()
    top = src.add_group(body_id=0)["id"]
    child = src.add_group(parent_id=top)["id"]
    src.scripts, _, uid = library(("group", child))
    src.scripts.add_folder(("body", 0))
    src.scripts.add_folder()
    snapshot = evaluate(src, export_bodies=(0,))
    clip = bodycopy.capture(src, snapshot, [0])
    draft, _, (owner,) = bodycopy.paste(PartDocument(), clip)
    assert len(draft.scripts.items) == 4 and draft.scripts.items.keys().isdisjoint(src.scripts.items)
    assert len(draft.scripts.children(("body", owner))) == 1 and not draft.scripts.children(ROOT)
    assert len(draft.scripts.children(("group", draft.geometry_groups[1]["id"]))) == 1
    assert [e.source for e in draft.scripts.items.values() if e.kind == "script"] == [src.scripts.items[uid].source]
    result, _, _ = bodycopy.paste(PartDocument(), clip, mode="result")
    assert not result.scripts
    group = elementcopy.capture(src, snapshot, [("group", top)])
    copy = elementcopy.prepare(src, group, target=("body", 0)).draft
    copy.scripts.validate(owners(copy))
    assert len(copy.scripts.items.keys() - src.scripts.items.keys()) == 3
    assert len(copy.scripts.children(("group", copy.geometry_groups[-1]["id"]))) == 1


def test_pending_shapeset_scripts_are_rescued_once_through_repair(tmp_path):
    src = PartDocument()
    base = block(src, 0, (0, 0, 20, 20), 4)
    owner = src.add_body()["id"]
    group = src.add_group(body_id=owner)["id"]
    src.scripts, _, _ = library(("group", group))
    block(src, owner, (2, 2, 5, 3), 6, support={"feature": base["id"], "role": 2})
    draft, snap, (pending,) = bodycopy.paste(PartDocument(), bodycopy.capture(src, evaluate(src), [owner]))
    assert "pending" in draft.body(pending)
    assert len(draft.scripts.children(ROOT)) == 1 and len(draft.scripts.items) == 3
    assert "RuntimeError" not in json.dumps(draft.body(pending))
    path = tmp_path / "Pending.watPart"
    save_candidate(History(draft, snap), path, VIEW, None)
    loaded, _ = load_history(path)
    repaired, _, _ = bodycopy.repair(loaded.draft(), pending, auto=True)
    assert repaired.scripts == draft.scripts


def test_replacing_uncommitted_boolean_tool_drops_its_temporary_scripts():
    src, tool, child = nested()
    src.scripts, _, _ = library(("body", child))
    src.scripts.add_folder(("body", tool))
    operation = next(f for f in src.features if f["kind"] == "Add")
    clip = elementcopy.capture(src, evaluate(src), [("feature", operation["id"])])
    dst = PartDocument()
    block(dst, 0, (0, 0, 40, 30), 10)
    spare = dst.add_body()["id"]
    block(dst, spare, (39, 10, 6, 4), 5)
    dst.scripts.add_folder(("body", spare))
    plan = elementcopy.prepare(dst, clip)
    assert len(plan.draft.scripts.items) == len(src.scripts.items) + 1
    plan.items[plan.keys[0][1]]["tool_body_id"] = spare
    plan.prune_inputs(plan.draft)
    assert plan.draft.scripts == dst.scripts
