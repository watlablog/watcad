"""Exercise the actual gallery, Product workspace, and first-save callbacks."""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel, QScrollArea

from test_documents_gui import window
from test_file_gui import choose, ready
from watcad.productlinks import external_nodes, link_key
from watcad.samples import (
    BEAM_PYTHON, BEAM_REPORT, BEAM_SIMULATION, MARKDOWN, PARTS, PRODUCTS, PYTHON_SCRIPTS, SIMULATIONS, UTILITIES,
)
from watcad.sampleui import SampleCard, SampleGallery
from watcad.sim.pair import open_sim


def open_sample(w, sample):
    w.samples_action.trigger()
    QApplication.processEvents()
    dialog = next(d for d in w.findChildren(SampleGallery) if d.isVisible())
    cards = dialog.findChildren(SampleCard)
    groups = PARTS, PRODUCTS, SIMULATIONS, PYTHON_SCRIPTS, MARKDOWN, UTILITIES
    assert [c.sample for c in cards] == [sample for group in groups for sample in group]
    headings = ["Parts", "Products", "Simulation", "Python Scripts", "Markdown", "Utilities"]
    assert [h.text() for h in dialog.findChildren(QLabel, "heading")] == headings
    positions = {c.sample: c.y() for c in cards}
    for before, after in zip(groups, groups[1:]):
        assert positions[before[-1]] < positions[after[0]]
    assert all(not c.preview.isNull() for c in cards)
    card = next(c for c in cards if c.sample == sample)
    dialog.findChild(QScrollArea).ensureWidgetVisible(card)
    QTest.mouseClick(card, Qt.MouseButton.LeftButton)
    ready(w)
    assert w.history and not w.history.session.path and not w.history.dirty
    assert not w.rebuild_warning.error


def test_help_gallery_and_protected_sample(window, tmp_path, monkeypatch):
    w = window
    menus = {a.text().replace("&", ""): a.menu() for a in w.menuBar().actions()}
    assert w.samples_action in menus["Help"].actions()
    assert not any("Sample" in a.text() for a in menus["File"].actions())
    open_sample(w, PARTS[4])
    first = w.history
    assert len(first.document.features) == 2
    choose(monkeypatch, PARTS[4].path)
    w.save_action.trigger()
    ready(w)
    assert not first.session.path and w.rebuild_warning.error
    choose(monkeypatch, tmp_path / "My Plate")
    w.save_action.trigger()
    ready(w)
    assert first.session.path == tmp_path / "My Plate.watPart"
    open_sample(w, PARTS[4])
    assert first.session.document_id != w.history.session.document_id


def test_solved_beam_opens_independently_and_saves_both_files(window, tmp_path, monkeypatch):
    w = window
    sample = BEAM_SIMULATION
    original, part = open_sim(sample.path)
    originals = part.read_bytes(), sample.path.read_bytes()
    open_sample(w, sample)
    first = w.active_simulation
    assert first.scene.mode == "results" and first.queue is None
    doc = first.doc
    assert not doc.dirty and doc.path is None and doc.stamp is None
    assert doc.source["document_id"] == w.history.session.document_id != original.source["document_id"]
    assert [doc.status(c) for c in doc.cases] == ["Up to date", "Up to date"]
    assert [c["loads"][0]["vector_N"][2] for c in doc.cases] == [-100, -50]
    first.compare_pair(*(c["id"] for c in doc.cases))
    a, b = first.scene.results
    assert a.mesh is b.mesh
    assert a.max_displacement_mm == pytest.approx(.776224, abs=1e-6)
    assert b.max_displacement_mm == pytest.approx(.388112, abs=1e-6)

    open_sample(w, sample)
    second = w.active_simulation
    assert second is not first and second.doc.source["document_id"] != doc.source["document_id"]
    second.command("force", second.doc.active["loads"][0])
    second.editor.numbers[2].setValue(-75)
    second.editor.ok.click()
    assert second.doc.status(second.doc.active) == "Out of date"
    assert doc.status(doc.active) == "Up to date" and not doc.dirty
    w.undo()
    assert not second.doc.dirty
    second.command("results")

    new_part, new_sim = tmp_path / "Beam.watPart", tmp_path / "Trial.watSim"
    choices = iter((new_part, sample.path, new_part, new_sim))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(next(choices)), ""))
    w.save_action.trigger()
    ready(w)
    assert w.rebuild_warning.error and not new_part.exists()
    w.save_action.trigger()
    ready(w)
    copy, ref = open_sim(new_sim)
    assert ref == new_part and copy.document_id != original.document_id
    assert copy.source["document_id"] == second.doc.source["document_id"]
    assert originals == (part.read_bytes(), sample.path.read_bytes())
    w.close_action.trigger()
    ready(w)
    w.files.open_paths([new_sim])
    ready(w)
    restored = w.active_simulation
    assert restored.scene.mode == "results" and w.history.session.path == new_part
    assert [restored.doc.status(c) for c in restored.doc.cases] == ["Up to date", "Up to date"]


@pytest.mark.parametrize("sample, kind", [(BEAM_PYTHON, "script_output"), (BEAM_REPORT, "markdown_document")])
def test_beam_lesson_reveals_result_in_simulation_without_opening_an_editor(window, sample, kind):
    open_sample(window, sample)
    tab = window.active_simulation
    assert tab.scene.mode == "results" and not tab.doc.dirty
    assert not window.scripts.editors() and not window.reports.pages
    tree = tab.tree
    assert tree.key()[0] == kind
    row = tree.currentItem()
    assert tree.viewport().rect().intersects(tree.visualItemRect(row))
    while row.parent():
        row = row.parent()
        assert row.isExpanded()


def test_constraints_and_first_sample_save(window, tmp_path, monkeypatch):
    w = window
    open_sample(w, PRODUCTS[1])
    ws = w.active_product
    h = ws.history
    assert len(ws.parts) == 5 and not ws.errors
    uid = h.session.document_id
    revision = h.session.model_revision
    original = h.draft()
    ws.tree.select([("constraints", "root")])
    QTest.keyClick(ws.tree, Qt.Key.Key_Space)
    assert not any(c["visible"] for c in h.document.constraints)
    assert not h.document.pending and revision == h.session.model_revision
    w.undo_action.trigger()
    assert h.document == original
    w.redo_action.trigger()
    bolt = h.document.nodes[1]
    ws.open_node(bolt["id"])
    ready(w)
    source = w.history
    assert source.session.document_id == bolt["document_id"]
    w.activate_document(ws.key)
    choose(monkeypatch, "")
    w.save_action.trigger()
    ready(w)
    assert not h.session.path and not source.session.path and h.dirty
    choose(monkeypatch, tmp_path / "Test Assembly.watProduct")
    w.save_as_action.trigger()
    ready(w)
    folder = tmp_path / "Test Assembly"
    assert h.session.path == folder / "Test Assembly.watProduct", w.statusBar().currentMessage()
    assert h.session.document_id == uid and not h.dirty and not ws.errors
    assert source.session.path == folder / "Parts/Bolt.watPart"
    assert all(Path(n["path"]).is_file() for n in external_nodes(h.document))
    assert len({link_key(n) for n in external_nodes(h.document)}) == 2
    ws.open_node(bolt["id"])
    assert w.history is source and len(w.documents) == 2
    w.activate_document(ws.key)
    ws.tree.toggle([("constraints", "root")])
    w.save_action.trigger()
    ready(w)
    assert not h.dirty
    w.close_all_action.trigger()
    assert not w.documents
    w.files.open_paths([h.session.path])
    ready(w)
    assert w.history.session.document_id == uid and not w.active_product.errors
    assert all(c["visible"] for c in w.history.document.constraints)


def test_fan_rotate_edit_update_save_reopen(window, tmp_path, monkeypatch):
    w = window
    open_sample(w, PRODUCTS[0])
    ws = w.active_product
    h = ws.history
    assert not ws.stale and not ws.errors and not h.document.pending
    assert not any(c["visible"] for c in h.document.constraints)
    assert not ws.items["constraints", "root"].isExpanded()
    assert len(ws.parts) == 7 and len({link_key(n) for n in external_nodes(h.document)}) == 4
    rotor = next(n["id"] for n in h.document.nodes if n["name"] == "Impeller.1")
    original = h.document.node(rotor)["pose"]
    ws.tree.select([("node", rotor)])
    w.assembly.actions["Manipulation"].trigger()
    panel = w.assembly.panel
    panel.mode.setCurrentIndex(panel.mode.findData("ry"))
    panel.values[0].setValue(20)
    assert panel.respect.isChecked() and panel.ok.isEnabled(), panel.error.text()
    panel.ok.click()
    ready(w)
    assert h.document.node(rotor)["pose"] != original
    ws.open_node(rotor)
    ready(w)
    part = w.history
    pattern = part.document.features[-1]
    assert pattern["instances"] == 7
    w._edit_item(w.items["feature", pattern["id"]])
    ready(w)
    w.panel.instances.setValue(9)
    w.panel.ok.click()
    ready(w)
    assert part.document.features[-1]["instances"] == 9
    w.activate_document(ws.key)
    assert rotor in ws.stale
    w.assembly.update_button.click()
    ready(w)
    assert not ws.errors and not ws.stale and not ws.warnings
    assert ws.dof[rotor] == sum(ws.dof.values()) == 1
    assert ws.parts[rotor, ()][0].features[-1]["instances"] == 9
    choose(monkeypatch, tmp_path / "My Fan.watProduct")
    w.save_action.trigger()
    ready(w)
    assert not h.dirty and not part.dirty and not ws.errors
    assert h.session.path == tmp_path / "My Fan/My Fan.watProduct"
    assert part.session.path == tmp_path / "My Fan/Parts/Impeller.watPart"
    assert len(list(part.session.path.parent.glob("*.watPart"))) == 4
    w.undo_action.trigger()
    assert ws.parts[rotor, ()][0].features[-1]["instances"] == 7
    w.redo_action.trigger()
    assert ws.parts[rotor, ()][0].features[-1]["instances"] == 9
    w.close_all_action.trigger()
    w.files.open_paths([h.session.path])
    ready(w)
    ws = w.active_product
    assert not ws.errors and not ws.stale
    assert ws.parts[rotor, ()][0].features[-1]["instances"] == 9
    assert ws.history.document.node(rotor)["pose"] == h.document.node(rotor)["pose"]


def test_assembly_forks_a_part_saved_before_the_bundle(window, tmp_path, monkeypatch):
    w = window
    open_sample(w, PRODUCTS[1])
    ws = w.active_product
    bolt = ws.history.document.nodes[1]
    ws.open_node(bolt["id"])
    ready(w)
    source = w.history
    choose(monkeypatch, tmp_path / "Standalone.watPart")
    w.save_action.trigger()
    ready(w)
    standalone = source.session.path
    assert standalone == tmp_path / "Standalone.watPart"
    original = standalone.read_bytes()
    w.activate_document(ws.key)
    choose(monkeypatch, tmp_path / "Unit.watProduct")
    w.save_action.trigger()
    ready(w)
    assert not ws.errors and not ws.stale
    assert ws.history.session.path == tmp_path / "Unit/Unit.watProduct"
    linked = ws.history.document.node(bolt["id"])
    assert linked["document_id"] != source.session.document_id
    assert Path(linked["path"]) == tmp_path / "Unit/Parts/Bolt.watPart"
    assert source.session.path == standalone and standalone.read_bytes() == original
    ws.open_node(bolt["id"])
    ready(w)
    assert w.history is not source and w.history.session.document_id == linked["document_id"]
