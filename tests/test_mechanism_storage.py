"""Product → mechanism → project file transactions, entirely headless."""
from contextlib import closing
from dataclasses import replace
import sqlite3
from types import SimpleNamespace

import numpy as np
import pytest

from watcad import storage
from watcad.assemblyrefs import make_target
from watcad.measurecache import MeasureCache
from watcad.product import ProductHistory
from watcad.productlinks import Catalog, ReadComponents, Reference, history_key
from watcad.pyscript.records import Reference as ScriptRef
from watcad.saveexec import execute, inspect_plan
from watcad.saveplan import DocumentGraph, SavePlan
from watcad.sim.mechanism.document import MotionDocument
from watcad.sim.mechanism.product import ProductSource
from watcad.sim.pair import open_sim
from watcad.sim.storage import read_sim
from test_mechanism_product import _place, plate


def assembly(plate):
    product, catalog = ProductHistory(), Catalog()
    catalog.register(Reference.capture(plate))
    _place(product, plate, name="Base")
    rotor = _place(product, plate, name="Rotor")
    uid = product.session.document_id
    source = ProductSource(product.document, catalog.resolve(product.document, uid), uid)
    doc = MotionDocument.create(product, source)
    pick = source.pick(make_target(rotor["id"], [], plate.snapshot, "edge", 17))
    model = source.model(instance_ids=[pick.instance_id])
    joint = model.revolute("Spin", model.ground, "Rotor", **pick.frame())
    case = doc.session.add_study(model)
    with doc.session.edit_model(case.model) as draft:
        doc.session.bindings(draft)[joint.b] = pick
    with doc.session.edit_study(case) as edit:
        edit.drive(joint, rz=60)
        edit.time(end_s=.125, output_step_s=.025, max_step_s=.01)
    doc.session.solve(case.id)
    return workspace(product, catalog, doc)


def workspace(product, catalog, doc):
    return SimpleNamespace(key=1, history=product, catalog=catalog, simulation=None,
                           motion=SimpleNamespace(doc=doc, missing=False))


def save_plan(ws, path, *, fork=False):
    plan = SavePlan(DocumentGraph.collect([ws], lambda ws: None))
    key = history_key(ws.history)
    sim, = plan.graph.parents[key]
    plan.save(sim, path)
    if fork:
        plan.propagate(sim, flatten=True)
    else:
        assert plan.action(key) == "Save auto"
        assert plan.destination(key) == path.parent / "Product.watProduct"
        part, = plan.graph.children[key]
        plan.save(part, path.parent / "Parts" / "Plate.watPart")
    return plan


def reopen(path):
    doc, product_path = open_sim(path)
    assert doc.is_motion and not doc.dirty
    assert doc.session.status(doc.session.active_id) == "Missing Reference"
    assert doc.session.active.last_result is not None
    loaded, errors = ReadComponents([product_path]).run(MeasureCache())
    assert not errors
    product = loaded.pop(str(product_path)).history
    catalog = Catalog()
    catalog.accept(loaded, errors)
    uid = product.session.document_id
    doc.bind(ProductSource(product.document, catalog.resolve(product.document, uid), uid))
    assert not doc.dirty
    return workspace(product, catalog, doc)


def test_rebinding_same_cad_target_ignores_only_roundoff(plate, tmp_path, monkeypatch):
    path = tmp_path / "Linked.watSim"
    ws = assembly(plate)
    plan = save_plan(ws, path)
    execute(plan, inspect_plan(plan))
    source = ws.motion.doc.session.source
    resolve = source.pick

    def perturbed(target):
        pick = resolve(target)
        return replace(pick, origin_m=tuple(np.nextafter(pick.origin_m, np.inf)),
                       axis=tuple(np.nextafter(pick.axis, np.inf)))

    monkeypatch.setattr(source, "pick", perturbed)
    doc, _ = open_sim(path)
    doc.bind(source)
    assert doc.session.status(doc.session.active_id) == "Up to date"
    assert not doc.dirty

    def moved(target):
        pick = resolve(target)
        return replace(pick, origin_m=tuple(np.asarray(pick.origin_m) + [1.e-5, 0., 0.]))

    monkeypatch.setattr(source, "pick", moved)
    doc, _ = open_sim(path)
    doc.bind(source)
    assert doc.session.status(doc.session.active_id) == "Update Required"
    assert doc.session.active.last_result is not None


def test_save_reopen_fork_and_restore_assembly_references(plate, tmp_path):
    ws = assembly(plate)
    original = ws.motion.doc
    session = original.session
    uid = session.active_id
    scripts = original.scripts.copy()
    folder = scripts.add_folder(("results", uid))
    rotor = next(o for o in session.source.occurrences.values() if o.name == "Rotor")
    scripts.add_script(folder, "Plot", "raise RuntimeError('must not run')",
                       references=(ScriptRef("study", "case:" + uid, numerical=True),
                                   ScriptRef("base", "product", session.source.document_id),
                                   ScriptRef("placed", "node:" + rotor.node,
                                             rotor.node + ":" + rotor.document_id)))
    assert original.commit_scripts(scripts)
    reports = original.reports.copy()
    reports.add_document(reports.add_folder(("case", uid)), "Note", "# Motion")
    assert original.commit_reports(reports)
    assert original.scripts_only_step() and original.undo() and not original.reports
    assert original.redo() and original.reports == reports
    duplicate = session.duplicate_study(uid)
    assert len(original.scripts.items) == len(original.reports.items) == 4
    assert any(e.references and e.references[0].key == "case:" + duplicate.id
               for e in original.scripts.items.values())
    session.delete_study(duplicate)
    assert len(original.scripts.items) == 4
    assert original.undo() and session.active_id == duplicate.id
    session.select(uid)
    target = tmp_path / "Original" / "運動.watSim"
    plan = save_plan(ws, target)
    saved = execute(plan, inspect_plan(plan))
    assert len(saved) == 3 and original.dirty and original.path is None
    opened = reopen(target)
    doc = opened.motion.doc
    assert doc.scripts == original.scripts and doc.reports == original.reports
    assert doc.session.active.model is doc.session.studies[duplicate.id].model
    assert doc.session.status(uid) == "Up to date"
    before = target.read_bytes()
    other_path = tmp_path / "Copy" / "Motion.watSim"
    fork = save_plan(opened, other_path, fork=True)
    execute(fork, inspect_plan(fork))
    copied = reopen(other_path)
    new = copied.motion.doc
    assert new.document_id != doc.document_id and new.source["document_id"] != doc.source["document_id"]
    assert new.session.status(uid) == "Up to date"
    assert {o.instance_id for o in new.session.source.occurrences.values()}.isdisjoint(
        doc.session.source.occurrences)
    for s in (new.session, doc.session):
        solved = s.active.last_result
        np.testing.assert_array_equal(solved.joint("Spin").angle, session.active.last_result.joint("Spin").angle)
        pick, = s.bindings(s.active.model).values()
        instance = s.source.occurrences[pick.instance_id]
        assert instance.name == "Rotor"
        for entry in s.scripts.items.values():
            if entry.references:
                assert entry.references[1].document == s.source.document_id
                assert entry.references[2].document == instance.node + ":" + instance.document_id
    with pytest.raises(ValueError, match="IDs"):
        doc.bind(new.session.source, relink=True)
    assert not doc.dirty and target.read_bytes() == before


def test_rollback_corrupt_and_stale(plate, tmp_path, monkeypatch):
    target = tmp_path / "Motion.watSim"
    plan = save_plan(assembly(plate), target)
    execute(plan, inspect_plan(plan))
    ws = reopen(target)
    doc = ws.motion.doc
    uid = doc.session.active_id
    with doc.session.edit_study(uid) as edit:
        edit.set_drive("Spin", rz=30)
    assert doc.session.status(uid) == "Update Required"
    plan = SavePlan(DocumentGraph.collect([ws], lambda ws: None))
    plan.all_modified()
    plan.save(history_key(ws.history))
    before = {p: p.read_bytes() for p in (ws.history.session.path, target)}
    publish = storage._publish

    def fail(temp, path, expected, kind):
        if kind == "Sim":
            raise OSError("Sim publish failed")
        publish(temp, path, expected, kind)
    with monkeypatch.context() as m:
        m.setattr(storage, "_publish", fail)
        with pytest.raises(OSError, match="publish failed"):
            execute(plan, inspect_plan(plan))
    assert doc.dirty and all(p.read_bytes() == data for p, data in before.items())
    execute(plan, inspect_plan(plan))
    stale = reopen(target).motion.doc.session
    assert stale.status(uid) == "Update Required"
    np.testing.assert_array_equal(stale.active.last_result.time, doc.session.active.last_result.time)
    with closing(sqlite3.connect(target)) as db, db:
        db.execute("UPDATE chunks SET payload = X'00'")
    with pytest.raises(storage.StorageError):
        read_sim(target)
