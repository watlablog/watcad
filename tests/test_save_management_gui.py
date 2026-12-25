"""Real Qt document selectors, request review, commit and independent Save As."""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtWidgets import QDialog, QFileDialog

from test_documents_gui import window
from test_file_gui import ready, save
from test_product_gui import copy_part
from test_sim_files_gui import choose_pair, open_files
from test_sim_workbench import _start
from watcad.productfile import read_product
from watcad.productlinks import link_key
from watcad.savedialog import ROLE, SaveManagementDialog
from watcad.sim.pair import open_sim
from watcad.storage import read_part


def _choose(dialog, kind):
    row = next(row for row in range(dialog.table.rowCount()) if dialog.table.item(row, 2).text() == kind)
    dialog.table.selectRow(row)
    key = dialog.table.item(row, 0).data(ROLE)
    assert dialog.selected() == [key]
    return key


def _manage(window, monkeypatch, review, *, save_all=False):
    failures = []

    def run(dialog):
        try:
            return review(dialog)
        except BaseException as exc:
            failures.append(exc)
            return QDialog.DialogCode.Rejected

    monkeypatch.setattr(SaveManagementDialog, "exec", run)
    action = window.save_all_action if save_all else window.save_management_action
    action.trigger()
    ready(window)
    if failures:
        raise failures[0]


@pytest.mark.parametrize("save_all", [False, True], ids=["management", "save-all"])
def test_sim_save_as_automatically_places_new_part_beside_it(window, tmp_path, monkeypatch, save_all):
    tab = _start(window)
    assert window.history.session.path is None and tab.doc.path is None
    sim = tmp_path / "Static Analysis.watSim"
    part = tmp_path / (window.history.document.name + ".watPart")
    picker_calls = []

    def choose(*args, **kwargs):
        picker_calls.append(args[1])
        return str(sim), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)

    def review(dialog):
        if save_all:
            assert ".watSim to save" in dialog.status.text()
        _choose(dialog, "Sim")
        dialog.actions["Save As…"].click()
        assert dialog.ok.isEnabled(), dialog.status.text()
        _choose(dialog, "Part")
        row = dialog.table.selectionModel().selectedRows()[0].row()
        assert [dialog.table.item(row, col).text() for col in (4, 5, 6)] == [
            "Save auto", part.name, str(part.parent)]
        assert str(part) in dialog.preview.toPlainText()
        assert not sim.exists() and not part.exists()
        return QDialog.DialogCode.Accepted

    _manage(window, monkeypatch, review, save_all=save_all)
    assert len(picker_calls) == 1
    assert window.history.session.path == part and tab.doc.path == sim
    assert not tab.ws.dirty
    stored, reference = open_sim(sim)
    assert reference == part and stored.source["document_id"] == read_part(part)[1].document_id
    window.close_action.trigger()
    ready(window)
    assert not window.documents
    open_files(window, sim)
    assert not window.active_simulation.missing and window.history.session.path == part
    assert len(window.active_simulation.doc.cases) == 1


def test_save_management_cancel_individual_save_and_keep_old_sim(window, tmp_path, monkeypatch):
    w = window
    tab = _start(w)
    part = tmp_path / "Source.watPart"
    sim = tmp_path / "Study.watSim"
    choose_pair(monkeypatch, part, sim)
    w.save_action.trigger()
    ready(w)
    tab.command("case")
    w.benches.switch("Part Design")
    w.insert_body()
    initial = part.read_bytes(), sim.read_bytes()
    reviewed = []

    def cancel(dialog):
        reviewed.append(True)
        assert dialog.table.columnCount() == 8 and dialog.table.rowCount() == 2
        key = _choose(dialog, "Sim")
        dialog.actions["Save"].click()
        assert dialog.selected() == [key] and dialog.ok.isEnabled()
        child, = dialog.plan.graph.children[key]
        assert dialog.plan.action(child) == "Save auto"
        assert str(part) in dialog.preview.toPlainText()
        dialog.actions["Reset All"].click()
        assert not dialog.ok.isEnabled()
        return QDialog.DialogCode.Rejected

    _manage(w, monkeypatch, cancel)
    assert reviewed and w.history.dirty and tab.doc.dirty
    assert initial == (part.read_bytes(), sim.read_bytes())

    def part_only(dialog):
        _choose(dialog, "Part")
        dialog.actions["Save"].click()
        assert len(dialog.plan.order()) == 1 and dialog.ok.isEnabled()
        return QDialog.DialogCode.Accepted

    _manage(w, monkeypatch, part_only)
    assert not w.history.dirty and tab.doc.dirty and part.read_bytes() != initial[0]
    assert sim.read_bytes() == initial[1]
    w.save_all_action.trigger()
    ready(w)
    assert not tab.doc.dirty and len(open_sim(sim)[0].cases) == 2

    fork = tmp_path / "Copy.watPart"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(fork), ""))

    def copy(dialog):
        _choose(dialog, "Part")
        dialog.actions["Save As…"].click()
        assert dialog.ok.isEnabled() and len(dialog.plan.order()) == 1
        assert dialog.actions["Switch References…"].isEnabled()
        assert "Study.watSim" in dialog.preview.toPlainText()
        return QDialog.DialogCode.Accepted

    _manage(w, monkeypatch, copy)
    assert len(w.documents) == 2 and w.history.session.path == fork
    assert tab.ws.history.session.path == part and open_sim(sim)[1] == part
    assert read_part(part)[1].document_id != read_part(fork)[1].document_id


def test_save_all_new_document_requires_destination(window, tmp_path, monkeypatch):
    window.new_part()
    ready(window)
    window.insert_body()
    target = tmp_path / "New.watPart"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(target), ""))

    def choose(dialog):
        part = _choose(dialog, "Part")
        assert dialog.plan.action(part) == "Save" and not dialog.ok.isEnabled()
        dialog.actions["Save As…"].click()
        assert dialog.plan.action(part) == "Save As" and dialog.ok.isEnabled()
        assert not target.exists()
        return QDialog.DialogCode.Accepted

    _manage(window, monkeypatch, choose, save_all=True)
    assert target.exists() and not window.history.dirty


def test_propagate_with_multiple_occurrences(window, tmp_path, monkeypatch):
    w = window
    w.new_part()
    ready(w)
    w.insert_body()
    part = tmp_path / "Parts" / "Beam.watPart"
    part.parent.mkdir()
    save(w, monkeypatch, part)
    source = w.manager.active
    copy_part(w)
    w.new_product()
    product = w.manager.active
    for _ in range(2):
        w.body_commands.paste_action.trigger()
    assert len(product.history.document.nodes) == 2
    path = tmp_path / "Product.watProduct"
    save(w, monkeypatch, path)
    old = path.read_bytes(), part.read_bytes()
    target = tmp_path / "Copies" / "Assembly.watProduct"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(target), ""))

    def propagate(dialog):
        _choose(dialog, "Product")
        dialog.actions["Save As…"].click()
        dialog.actions["Propagate Directory"].click()
        assert dialog.ok.isEnabled() and len(dialog.plan.order()) == 2
        assert not target.parent.exists()
        return QDialog.DialogCode.Accepted

    _manage(w, monkeypatch, propagate)
    assert target.is_file() and old == (path.read_bytes(), part.read_bytes())
    saved = read_product(target)[0]
    links = {link_key(node) for node in saved.document.nodes}
    assert len(links) == 1
    uid, file = links.pop()
    assert Path(file) == target.parent / "Parts" / part.name
    assert source.history.session.document_id == uid
    assert not product.errors and not product.history.dirty
    w.undo()
    assert link_key(product.history.document.nodes[0]) == (uid, file)
    w.redo()
    assert not product.history.dirty
