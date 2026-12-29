"""Python Scripts are inert document annotations, outside the physical model."""

from contextlib import closing
import sqlite3
from uuid import uuid4

import pytest

from watcad import partfile, productfile
from watcad.product import ProductHistory, ROOT
from watcad.pyscript.library import ROOT as SCRIPT_ROOT, ScriptLibrary
from watcad.samples import ROOT as SAMPLES
from watcad.sim import pair, storage
from watcad.sim.document import SimulationDocument
from watcad.storage import StorageError

from test_sim_document import _case, _history, _solved


def _folder(scripts, parent):
    outer = scripts.add_folder(parent)
    inner = scripts.add_folder(("folder", outer), "子フォルダ")
    script = scripts.add_script(inner, "計算", "raise RuntimeError('never run on load')", "説明")
    scripts.edit(script, source="raise RuntimeError('no automatic execution')")
    return outer, script


def _assembly(tmp_path):
    history = ProductHistory()
    doc = history.draft()
    sub = doc.add_node("Internal", name="Motor")["id"]
    ref = dict(document_id=str(uuid4()), revision=str(uuid4()), path=tmp_path / "Unit.watPart")
    part = doc.add_node("Part", sub, **ref)["id"]
    doc.add_node("Part", sub, **ref)
    doc.add_constraint("Fix", [dict(node=part)], sub)
    history.commit(doc)
    return history, sub, part


def test_product_scripts_are_per_occurrence_and_one_undo_keeps_active_assembly(tmp_path):
    history, sub, part = _assembly(tmp_path)
    revision = history.session.model_revision
    pending = history.document.pending
    scripts = history.document.scripts.copy()
    scripts.add_folder()
    folder, script = _folder(scripts, ("node", part))
    group = scripts.add_folder(("node", sub))
    assert history.commit_scripts(scripts)
    assert not history.commit_scripts(scripts)
    assert history.document.pending == pending
    assert history.session.model_revision == revision
    assert "no automatic execution" not in str(history.session.operations)
    history.active_id = sub
    assert history.scripts_only_step() and history.undo()
    assert history.active_id == sub and not history.document.scripts
    assert history.scripts_only_step(redo=True) and history.redo()
    assert history.active_id == sub and history.session.model_revision == revision

    draft = history.draft()
    draft.remove([sub])
    assert history.commit(draft) and history.active_id == ROOT
    saved = history.document.scripts
    assert len(saved.children(SCRIPT_ROOT)) == 3
    assert all(saved.items[uid].parent == SCRIPT_ROOT for uid in (group, folder))
    assert saved.items[script] == scripts.items[script]
    assert not history.scripts_only_step() and history.undo()
    assert history.document.scripts == scripts and history.active_id == sub


def test_product_storage_retains_scripts_without_putting_source_in_operations(tmp_path):
    history, sub, part = _assembly(tmp_path)
    scripts = history.document.scripts.copy()
    scripts.add_folder(("node", sub))
    _folder(scripts, ("node", part))
    history.commit_scripts(scripts)
    path = tmp_path / "Assembly.watProduct"
    record, stamp = productfile.save_candidate(history, path, {})
    productfile.mark_saved(history, path, record, stamp)
    restored, _ = productfile.read_product(path)
    assert restored.document == history.document and not restored.dirty
    assert restored.session.model_revision == history.session.model_revision
    assert not restored.undo_stack
    fork = tmp_path / "Fork.watProduct"
    productfile.save_candidate(restored, fork, {})
    copy, _ = productfile.read_product(fork)
    assert copy.document.scripts == scripts
    assert copy.session.document_id != restored.session.document_id
    with closing(sqlite3.connect(fork)) as db, db:
        assert db.execute("PRAGMA user_version").fetchone() == (2,)
        assert all("no automatic execution" not in p for p, in db.execute("SELECT payload FROM operations"))
        db.execute("UPDATE python_folders SET parent_id=? WHERE parent_kind='node'", (str(uuid4()),))
    with pytest.raises(StorageError):
        productfile.read_product(fork)
    restored.commit_scripts(ScriptLibrary())
    productfile.save_candidate(restored, path, {}, stamp)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (1,)
    assert not productfile.read_product(path)[0].document.scripts


def test_sim_scripts_leave_results_inputs_and_undo_selection_alone():
    doc = SimulationDocument(_history())
    case = _case(doc)
    other = doc.add_case(case["id"])
    _solved(doc, case)
    result = doc.results[case["id"]]
    doc.errors[other["id"]] = "Keep diagnostic"
    doc.mark_saved()
    scripts = doc.scripts.copy()
    _folder(scripts, ("results", case["id"]))
    assert doc.commit_scripts(scripts) and doc.dirty
    assert doc.status(case) == "Up to date" and doc.results[case["id"]] is result
    assert not doc.commit_scripts(scripts)
    doc.active_id = case["id"]
    assert doc.scripts_only_step() and doc.undo() and not doc.dirty
    assert doc.active is case and not doc.scripts
    assert doc.scripts_only_step(redo=True) and doc.redo() and doc.dirty
    assert doc.active is case and doc.results[case["id"]] is result
    assert doc.scripts == scripts and doc.errors[other["id"]] == "Keep diagnostic"
    scripts.add_folder(("spec", str(uuid4())))
    with pytest.raises(ValueError):
        doc.commit_scripts(scripts)
    assert len(doc.scripts.items) == 3


def test_study_copy_mesh_share_fork_and_parent_deletion():
    doc = SimulationDocument(_history())
    case = doc.add_case()
    case_id, mesh_id = case["id"], case["mesh_id"]
    scripts = doc.scripts.copy()
    study, _ = _folder(scripts, ("case", case_id))
    results, _ = _folder(scripts, ("results", case_id))
    mesh, _ = _folder(scripts, ("spec", mesh_id))
    doc.commit_scripts(scripts)
    copy = doc.add_case(case_id)
    assert copy["mesh_id"] == mesh_id
    assert len(doc.scripts.items) == 15
    for kind in ("case", "results"):
        cloned = doc.scripts.subset({(kind, copy["id"])})
        assert len(cloned.items) == 3 and cloned.items.keys().isdisjoint(scripts.items)
    forked = doc.edit_mesh(mesh_id, case["mesh"], case_id=copy["id"])
    duplicate = doc.add_mesh(copy_id=mesh_id)
    for item in (forked, duplicate):
        cloned = doc.scripts.subset({("spec", item["id"])})
        assert len(cloned.items) == 3 and cloned.items.keys().isdisjoint(scripts.items)
    before = doc.scripts.copy()
    doc.delete_case(case_id)
    assert all(doc.scripts.items[i].parent == SCRIPT_ROOT for i in (study, results))
    doc.delete_mesh(mesh_id)
    assert doc.scripts.items[mesh].parent == SCRIPT_ROOT
    assert not doc.scripts_only_step() and doc.undo() and doc.undo()
    assert doc.scripts == before


def test_local_mesh_edit_duplicates_scripts_and_bad_mesh_rolls_back():
    doc = SimulationDocument(_history())
    case = doc.add_case()
    second = doc.add_case(case["id"])
    scripts = doc.scripts.copy()
    _folder(scripts, ("spec", case["mesh_id"]))
    doc.commit_scripts(scripts)
    second["mesh"]["size_mm"] *= 2
    assert doc.commit()
    assert second["mesh_id"] != case["mesh_id"]
    assert len(doc.scripts.subset({("spec", second["mesh_id"])}).items) == 3
    before = doc.scripts.copy()
    with pytest.raises(ValueError, match="Duplicate name"):
        doc.add_mesh(case["mesh_id"], name=doc.spec(case["mesh_id"])["name"])
    assert doc.scripts == before and len(doc.specs) == 2
    assert doc.undo() and doc.scripts == scripts and len(doc.specs) == 1


def test_saved_results_and_legacy_file_round_trip_without_part(tmp_path):
    doc, _ = storage.read_sim(SAMPLES / "basics/Cantilever Bending.watSim")
    assert doc.results and not doc.scripts
    scripts = doc.scripts.copy()
    scripts.add_folder()
    _folder(scripts, ("spec", doc.active["mesh_id"]))
    _folder(scripts, ("results", doc.active_id))
    doc.commit_scripts(scripts)
    path = tmp_path / "Beam.watSim"
    missing = tmp_path / "Missing.watPart"
    pair.stage_sim(path, doc, missing, doc.source, str(uuid4()))
    restored, source = storage.read_sim(path)
    assert source == missing and not source.exists()
    assert restored.scripts == scripts and not restored.dirty and not restored.can_undo
    assert restored.results.keys() == doc.results.keys()
    assert (restored.results[doc.active_id].arrays["reaction_N"] ==
            doc.results[doc.active_id].arrays["reaction_N"]).all()
    with closing(sqlite3.connect(path)) as db, db:
        assert db.execute("PRAGMA user_version").fetchone() == (4,)
        assert "no automatic execution" not in db.execute("SELECT definitions FROM document").fetchone()[0]
        db.execute("UPDATE python_scripts SET source='changed'")
    with pytest.raises(StorageError):
        storage.read_sim(path)


def test_save_pair_keeps_libraries_separate(tmp_path):
    history = _history()
    doc = SimulationDocument(history)
    part_scripts = history.document.scripts.copy()
    _folder(part_scripts, SCRIPT_ROOT)
    history.commit_scripts(part_scripts)
    scripts = doc.scripts.copy()
    _folder(scripts, ("case", doc.add_case()["id"]))
    doc.commit_scripts(scripts)
    part, sim = tmp_path / "Plate.watPart", tmp_path / "Plate.watSim"
    pair.save_pair(history, doc, part, sim, {}, None, None)
    assert partfile.load_history(part)[0].document.scripts == part_scripts
    assert pair.open_sim(sim)[0].scripts == scripts


def test_worker_snapshot_omits_code(tmp_path):
    pytest.importorskip("PySide6.QtCore")
    from watcad.sim.compute import _snapshot

    history = _history()
    scripts = history.document.scripts.copy()
    _folder(scripts, SCRIPT_ROOT)
    history.commit_scripts(scripts)
    snapshot = tmp_path / "Worker.watPart"
    _snapshot(history, snapshot)
    assert not partfile.load_history(snapshot)[0].document.scripts
    assert b"no automatic execution" not in snapshot.read_bytes()
