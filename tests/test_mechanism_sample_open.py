"""Independent kinematics examples. Real documents and Qt, no native renderer."""
from pathlib import Path
from shutil import copytree

import numpy as np
import pytest
from PySide6.QtWidgets import QFileDialog

from watcad import samples
from watcad.measurecache import MeasureCache
from watcad.productlinks import ReadComponents, external_nodes
from watcad.sampleui import SampleCard, SampleGallery
from watcad.saveexec import execute, inspect_plan
from watcad.sim.mechanism import KinematicsStudy
from watcad.sim.pair import open_sim
from test_mechanism_product import plate
from test_mechanism_storage import assembly, save_plan
from test_mechanism_workbench import _wait_files, empty_window


def test_two_copies_keep_exact_placement_and_reject_replaced_sources(plate, tmp_path, monkeypatch):
    path = tmp_path / "Samples" / "Two copies.watSim"
    plan = save_plan(assembly(plate), path)
    execute(plan, inspect_plan(plan))
    original, product = open_sim(path)
    doc_key = original.source["document_id"]
    seen = {original.document_id, doc_key, plate.session.document_id}
    monkeypatch.setattr(samples, "ROOT", path.parent)

    def load():
        return ReadComponents([product]).run(MeasureCache())

    for _ in range(2):
        doc, history, _, catalog = samples.detach_motion(original, product, *load())
        ids = {doc.document_id, history.session.document_id, *catalog.templates}
        assert len(ids) == 3 and not seen.intersection(ids)
        seen.update(ids)
        session = doc.session
        assert session.status(session.active_id) == "Up to date"
        pick, = session.bindings(session.active.model).values()
        assert session.source.occurrences[pick.instance_id].name == "Rotor"
        assert session.active.last_result.body("Rotor").position.shape[1] == 3
        assert not history.dirty and not doc.dirty
    assert original.source["document_id"] == doc_key and original.path == path
    loaded, failed = load()
    loaded[str(product)].history.session.model_revision = "other"
    with pytest.raises(ValueError, match="original bundled Product"):
        samples.detach_motion(original, product, loaded, failed)
    loaded, failed = load()
    loaded[str(product)].history.document.nodes[0]["path"] = str(tmp_path / "External.watPart")
    with pytest.raises(ValueError, match="reference"):
        samples.detach_motion(original, product, loaded, failed)
    with pytest.raises(ValueError, match="missing part"):
        samples.detach_motion(original, product, {}, {"Plate": "missing part"})


def test_solved_mechanism_cards_follow_the_static_cases(empty_window):
    gallery = SampleGallery(empty_window)
    cards = [c for c in gallery.findChildren(SampleCard) if c.kind == "Simulation"]
    assert tuple(c.sample for c in cards) == samples.STATIC_SIMULATIONS + samples.MECHANISMS
    assert all(not c.preview.isNull() for c in cards)


@pytest.mark.parametrize("sample", samples.MECHANISMS + (samples.FAN_CAMERA, samples.CRANK_CAMERA),
                         ids=lambda item: item.title)
def test_sample_gallery_playback_save_and_reopen(empty_window, sample, monkeypatch, tmp_path):
    w = empty_window
    w.kernel.read_components = lambda paths, known, done: done(
        ReadComponents(paths, known).run(MeasureCache()), None)
    monkeypatch.setattr(KinematicsStudy, "solve", lambda *_: pytest.fail("Unexpected solve"))
    # Even the negative save test targets a disposable sample directory.
    bundle = tmp_path / "Samples"
    copytree(sample.path.parent, bundle / sample.path.parent.name)
    monkeypatch.setattr(samples, "ROOT", bundle)
    original, product = open_sim(sample.path)
    contents = {path: path.read_bytes() for path in product.parent.glob("*.wat*")}
    gallery = SampleGallery(w)
    card = next(c for c in gallery.findChildren(SampleCard) if c.sample == sample)
    is_camera = sample in samples.UTILITIES
    assert card.kind == ("Utilities" if is_camera else "Simulation")
    card.click()
    _wait_files(w)
    tab = w.active_motion
    assert tab and not w.rebuild_warning.error, w.statusBar().currentMessage()
    assert tab.doc.document_id != original.document_id and tab.doc.path is None and tab.doc.stamp is None
    assert w.history.session.document_id == tab.doc.source["document_id"] != original.source["document_id"]
    assert not w.history.session.path and not tab.ws.dirty and not tab.playback.active
    assert not any(n["path"] for n in external_nodes(w.history.document))
    assert all(not ref.history.session.path for ref in tab.ws.catalog.templates.values())
    uid = tab.session.active_id
    assert tab.doc.camera_paths == original.camera_paths
    if is_camera:
        paths = tab.doc.camera_paths
        expected = ([("Fan spin", .6, 30), ("Fan real time", 1., 50)]
                    if sample == samples.FAN_CAMERA else [("Piston travel", .6, 30)])
        assert [(p.name, p.speed, p.fps) for p in paths] == expected
        assert all(p.mode == "motion" and p.loop and p.case_id == uid for p in paths)
        assert tab.tree.currentItem().text(0) == paths[0].name
        tab.tree.setCurrentItem(tab.tree.rows[("results", uid, uid)])
    else:
        assert not tab.doc.camera_paths
    assert tab.tree.key() == ("results", uid, uid)
    assert tab.session.status(uid) == "Up to date"
    row = tab.tree.currentItem()
    tab.tree.itemDoubleClicked.emit(row, 0)
    assert tab.playback.active
    tab.playback.slider.setValue(1)
    assert tab.playback.index == 1
    w.escape()
    assert not tab.playback.active and not tab.ws.dirty

    folder = tmp_path / "Working copy"
    choices = iter([product.parent / "Protected", folder])
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(next(choices)), ""))
    w.files.save(save_as=True)
    _wait_files(w)
    assert w.rebuild_warning.error and not (product.parent / "Protected").exists()
    assert tab.doc.path is None and w.history.session.path is None
    w.files.save()
    _wait_files(w)
    target = folder / "Working copy.watSim"
    assert tab.doc.path == target and w.history.session.path == folder / "Working copy.watProduct"
    assert not tab.ws.dirty and tab.session.status(uid) == "Up to date"
    assert all(Path(n["path"]).parent == folder / "Parts" for n in external_nodes(w.history.document))
    assert len(list((folder / "Parts").glob("*.watPart"))) == len(tab.ws.catalog.templates)
    assert w.files.close_document(w.active_key)

    moved = folder.rename(tmp_path / "Moved")
    w.files.open_paths([moved / target.name])
    _wait_files(w)
    restored = w.active_motion
    assert restored and not restored.missing and restored.session.status(uid) == "Up to date"
    assert restored.doc.camera_paths == original.camera_paths
    assert not restored.ws.dirty and w.history.session.path.parent == moved
    for body in original.session.active.last_result.bodies:
        np.testing.assert_array_equal(restored.session.active.last_result.body(body.id).position,
                                      original.session.active.last_result.body(body.id).position)
    assert all(path.read_bytes() == data for path, data in contents.items())
