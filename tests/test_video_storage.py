"""Camera metadata is inert and travels with its owning file, even after Save As."""
from contextlib import closing
from dataclasses import replace
import json
import sqlite3
from uuid import uuid4

import pytest

from watcad import partfile, productfile, session, storage
from watcad.product import ProductHistory
from watcad.saveexec import execute, inspect_plan
from watcad.sim import pair
from watcad.sim.document import SimulationDocument
from watcad.video.model import CameraPath, CameraPose, Keyframe

from test_bodyfile import VIEW
from test_mechanism_storage import assembly, reopen, save_plan
from test_report_storage import _book
from test_sim_document import _case, _history, _solved


def _path(mode, case="", mesh=""):
    return CameraPath(
        id=str(uuid4()), name="検査", mode=mode, case_id=case, mesh_id=mesh,
        keys=(Keyframe(0., CameraPose(), transition="Orbit", angle=-360., scale=0.),
              Keyframe(4., CameraPose(parallel_scale=9.), scale=20.)),
    )


def _version(file):
    with closing(sqlite3.connect(file)) as db:
        return db.execute("PRAGMA user_version").fetchone()[0]


@pytest.mark.parametrize("mode,version", [("part", 15), ("product", 5)])
def test_camera_annotation_history_schema_and_copy(tmp_path, mode, version):
    part = mode == "part"
    owner = _history() if part else ProductHistory()
    file = tmp_path / ("View.watPart" if part else "View.watProduct")
    view = VIEW if part else {}
    save = partfile.save_candidate if part else productfile.save_candidate
    load = partfile.load_history if part else productfile.read_product
    revision = owner.session.model_revision
    path = _path(mode)
    assert owner.commit_camera_paths((path,)) and owner.dirty and owner.scripts_only_step()
    assert not owner.commit_camera_paths((path,))
    assert owner.undo() and not owner.dirty and owner.redo()
    assert owner.session.model_revision == revision
    if part:
        work = session.prepare_save(owner, file, view, include_scripts=False)
        assert "camera_paths" not in work and all("camera_paths_changed" not in op for op in work["operations"])
        assert work["metadata"]["schema_version"] < version
    save(owner, file, view, None)
    assert _version(file) == version
    saved, _ = load(file)
    assert saved.document.camera_paths == (path,) and not saved.dirty
    assert not saved.document.reports and not saved.document.scripts
    assert saved.session.model_revision == revision
    assert saved.commit_reports(_book())
    fork = file.with_stem("Fork")
    save(saved, fork, view, None)
    copy, _ = load(fork)
    assert copy.session.document_id != saved.session.document_id
    assert copy.document.camera_paths == (path,) and copy.document.reports == saved.document.reports
    assert copy.commit_camera_paths(())
    save(copy, fork, view, copy.session.stamp)
    assert _version(fork) == version - 1
    assert load(fork)[0].document.camera_paths == ()
    assert load(file)[0].document.camera_paths == (path,)


def test_static_camera_undo_does_not_invalidate_results_or_advance_active_case():
    doc = SimulationDocument(_history())
    case = _case(doc)
    _solved(doc, case)
    result = doc.results[case["id"]]
    paths = (_path("results", case["id"], case["mesh_id"]),)
    doc.mark_saved()
    assert doc.commit_camera_paths(paths) and doc.dirty and doc.scripts_only_step()
    assert not doc.commit_camera_paths(paths)
    assert doc.commit_reports(_book())
    scripts = doc.scripts.copy()
    scripts.add_folder(("case", case["id"]))
    assert doc.commit_scripts(scripts)
    assert doc.undo() and doc.undo() and doc.camera_paths == paths
    assert doc.undo() and not doc.dirty and doc.camera_paths == ()
    assert doc.redo() and doc.redo() and doc.redo()
    assert doc.camera_paths == paths and doc.active is case
    assert doc.results[case["id"]] is result and doc.status(case) == "Up to date"


def test_static_save_as_preserves_local_ids_and_deleted_reference(tmp_path):
    history = _history()
    doc = SimulationDocument(history)
    case = _case(doc)
    paths = (_path("mesh", case["id"], case["mesh_id"]),)
    assert doc.commit_camera_paths(paths)
    part, sim = tmp_path / "Beam.watPart", tmp_path / "Beam.watSim"
    pair.save_pair(history, doc, part, sim, VIEW, None, None)
    assert _version(sim) == 8
    original, _ = pair.open_sim(sim)
    saved, _ = partfile.load_history(part)
    assert original.camera_paths == paths and not original.dirty
    original.bind(saved)
    fork = sim.with_stem("Copy")
    pair.save_pair(saved, original, part.with_stem("Copy"), fork, VIEW, None, None)
    duplicate, _ = pair.open_sim(fork)
    assert duplicate.document_id != original.document_id
    assert duplicate.camera_paths == paths
    assert duplicate.active["id"] == paths[0].case_id and duplicate.active["mesh_id"] == paths[0].mesh_id
    original.add_case(case["id"])
    original.delete_case(case["id"])
    missing = sim.with_stem("Removed")
    pair.stage_sim(missing, original, part, original.source, str(uuid4()))
    reopened = pair.open_sim(missing)[0]
    assert reopened.camera_paths == paths and reopened.active["id"] != paths[0].case_id
    assert reopened.commit_camera_paths(())
    legacy = sim.with_stem("No paths")
    pair.stage_sim(legacy, reopened, part, reopened.source, str(uuid4()))
    assert _version(legacy) <= 3 and pair.open_sim(legacy)[0].camera_paths == ()


def test_motion_product_save_as_and_solved_status(tmp_path):
    workspace = assembly(_history())
    doc = workspace.motion.doc
    uid = doc.session.active_id
    result = doc.session.active.last_result
    paths = (_path("motion", uid),)
    doc.mark_saved()
    assert doc.commit_camera_paths(paths) and doc.dirty and doc.scripts_only_step()
    assert not doc.commit_camera_paths(paths)
    assert doc.undo() and not doc.dirty and doc.redo()
    assert doc.session.active.last_result is result and doc.session.status(uid) == "Up to date"
    product_paths = (_path("product"),)
    assert workspace.history.commit_camera_paths(product_paths)
    original = tmp_path / "Original" / "Spin.watSim"
    plan = save_plan(workspace, original)
    execute(plan, inspect_plan(plan))
    assert _version(original) == 9
    saved = reopen(original)
    assert saved.motion.doc.camera_paths == paths and saved.history.document.camera_paths == product_paths
    fork = tmp_path / "Copy" / "Spin.watSim"
    plan = save_plan(saved, fork, fork=True)
    execute(plan, inspect_plan(plan))
    copied = reopen(fork)
    assert copied.motion.doc.source["document_id"] != saved.motion.doc.source["document_id"]
    assert copied.motion.doc.camera_paths == paths and copied.motion.doc.session.status(uid) == "Up to date"
    assert copied.motion.doc.session.active_id == uid and copied.history.document.camera_paths == product_paths


def test_reject_partial_or_invalid_path_definitions(tmp_path):
    product = ProductHistory()
    path = _path("product")
    for paths in [(path, path), (path, replace(path, id="new")), (_path("part"),)]:
        with pytest.raises(ValueError):
            product.commit_camera_paths(paths)
        assert not product.dirty
    assert product.commit_camera_paths((path,))
    file = tmp_path / "Damaged.watProduct"
    productfile.save_candidate(product, file, {})
    with closing(sqlite3.connect(file)) as db:
        for payload in ("[]", "null", "{}", "[{}]", json.dumps([_path("part").to_dict()]),
                        json.dumps([path.to_dict(), path.to_dict()]),
                        json.dumps([dict(path.to_dict(), fps=0)])):
            with db:
                db.execute("UPDATE camera_paths SET payload=?", (payload,))
            with pytest.raises(storage.StorageError):
                productfile.read_product(file)
        with db:
            db.execute("DELETE FROM camera_paths")
    with pytest.raises(storage.StorageError):
        productfile.read_product(file)
