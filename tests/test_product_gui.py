"""Desktop assembly, linked source management and file round trips."""
import os
from pathlib import Path
import shutil
import sys

import pytest
pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtTest import QTest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from gui_helpers import sample_window
from test_assembly import pin_document, target
from test_file_gui import ready, save
from watcad.assembly import IDENTITY
from watcad.document import History, evaluate
from watcad.productfile import read_product


@pytest.fixture
def window(monkeypatch):
    app = QApplication.instance() or QApplication(["watcad-assembly"])
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda t, exc, tb: errors.append(exc))
    w = sample_window()
    w.show()
    ready(w)
    yield w
    w.assembly.cancel()
    ready(w)
    w.close()
    app.processEvents()
    assert not errors


def copy_part(w):
    w.tree.setCurrentItem(w.items["part", None])
    QApplication.processEvents()
    assert w.body_commands.copy_action.isEnabled()
    w.body_commands.copy_action.trigger()
    assert w.body_commands.component


def test_fasten_four_bolts_save_pending_reopen_and_update(window, tmp_path, monkeypatch):
    w = window
    plate_path, bolt_path, path = [tmp_path / s for s in ("Plate.watPart", "Bolt.watPart", "Assembly.watProduct")]
    save(w, monkeypatch, plate_path)
    part_key = w.active_key
    copy_part(w)
    w.new_product_action.trigger()
    ws = w.active_product
    assert ws and w.workbench.text().strip() == "Assembly Design"
    assert w.tree.topLevelItemCount() == 1 and w.tree.topLevelItem(0).childCount() == 0
    assert not w.part_toolbar.isVisible() and not w.sketch_action.isEnabled()
    assert w.body_commands.paste_action.isEnabled()
    w.body_commands.paste_action.trigger()
    plate = w.history.document.nodes[0]["id"]
    w.assembly.actions["Fix"].trigger()
    assert w.history.document.constraints[0]["kind"] == "Fix"
    ws.tree.select([("node", plate)])
    w.benches.actions["Part Design"].trigger()
    assert w.active_key == part_key and w.part_toolbar.isVisible()
    pin = pin_document()
    w.add_document(History(pin, evaluate(pin)))
    save(w, monkeypatch, bolt_path)
    copy_part(w)
    w.benches.actions["Assembly Design"].trigger()
    assert w.active_product is ws
    for i in range(4):
        w.body_commands.paste_action.trigger()
    nodes = w.history.document.nodes
    bolts = [n["id"] for n in nodes[1:]]
    assert len(bolts) == 4
    assert len({id(ws.parts[i, ()][1]) for i in bolts}) == 1
    before = ws.scene
    for i, bolt in enumerate(bolts):
        for kind, face_a, face_b in (("Coincidence", 6 + i, 0), ("Contact", 5, 4)):
            ws.set_selection([target(ws.parts, plate, "face", face_a), target(ws.parts, bolt, "face", face_b)])
            w.assembly.start(kind)
            panel = w.assembly.panel
            assert panel.ok.isEnabled(), panel.error.text()
            panel.ok.click()
    assert all(n["pose"] == IDENTITY for n in w.history.document.nodes)
    assert ws.scene is before
    save(w, monkeypatch, path)
    assert w.work_object.text().strip().endswith("Assembly")
    assert read_product(path)[0].document.pending
    w.files.close_all()
    w.files.open_paths([path])
    ready(w)
    ws = w.active_product
    assert ws and not ws.errors, w.rebuild_warning.diagnostic
    assert w.history.document.pending and not w.history.document.applied
    w.assembly.update_button.click()
    ready(w)
    assert not ws.errors and not w.history.document.pending, w.rebuild_warning.diagnostic
    for i, (x, y) in zip(bolts, [(10, 10), (10, 50), (90, 10), (90, 50)], strict=True):
        assert w.history.document.node(i)["pose"][:3] == pytest.approx([x, y, 14])
        assert ws.dof[i] == 1
    w.undo()
    assert w.history.document.pending and w.history.document.node(bolts[0])["pose"] == IDENTITY
    w.redo()
    assert not w.history.document.pending
    w.viewport.fit()
    w.files.save()
    ready(w)
    assert not w.history.dirty
    if folder := os.environ.get("WATCAD_ASSEMBLY_ARTIFACTS"):
        QTest.qWait(300)
        folder = Path(folder)
        folder.mkdir(exist_ok=True, parents=True)
        assert w.grab().save(str(folder / "assembly.png"))
        for file in (plate_path, bolt_path, path):
            shutil.copyfile(file, folder / file.name)
    ws.open_node(plate)
    ready(w)
    assert not w.active_product
    draft = w.history.draft()
    draft.features[0]["length"] = 15
    w.history.commit(draft, evaluate(draft))
    w._show_document()
    w.benches.actions["Assembly Design"].trigger()
    assert w.active_product is ws and plate in ws.stale
    assert ws.history.document.node(bolts[0])["pose"][2] == pytest.approx(14)
    ws.update_product()
    ready(w)
    assert not ws.errors and not ws.stale
    for bolt in bolts:
        assert ws.history.document.node(bolt)["pose"][2] == pytest.approx(19)

    # Lose the four hole axes. Keep every last valid pose and allow repair
    # against the new, unperforated plate. Restoring the Part recovers all mates.
    previous = ws.history.document.clone()
    ws.open_node(plate)
    draft = w.history.draft()
    draft.features.pop()
    w.history.commit(draft, evaluate(draft))
    w._show_document()
    w.activate_document(ws.key)
    assert len(ws.parts[plate, ()][1]["faces"]) == 10
    ws.update_product()
    ready(w)
    mate = previous.constraints[1]["id"]
    assert mate in ws.errors and ws.history.document == previous
    assert len(ws.parts[plate, ()][1]["faces"]) == 6
    w.assembly.edit(mate)
    assert not w.assembly.panel.ok.isEnabled()
    w.assembly.cancel()
    ws.open_node(plate)
    w.undo()
    w.activate_document(ws.key)
    ws.update_product()
    ready(w)
    assert not ws.errors and not ws.stale
    assert ws.history.document == previous


def test_insert_nested_move_relink_and_save_unsaved(window, tmp_path, monkeypatch):
    w = window
    copy_part(w)
    w.new_product()
    ws = w.active_product
    ws.new_child()
    child = ws.history.document.nodes[0]["id"]
    w.body_commands.paste_action.trigger()
    node = w.history.document.nodes[1]
    assert node["parent"] == child
    ws.open_node(child)
    assert ws.history.active_id == child
    ws.tree._move([("node", node["id"])], ("node", "root"))
    assert ws.history.document.nodes[1]["parent"] == "root"
    plate, assembly = tmp_path / "Plate.watPart", tmp_path / "Sub.watProduct"
    queue = iter([plate, assembly])
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kw: (str(next(queue)), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Save)
    w.files.save()
    ready(w)
    assert plate.exists() and assembly.exists(), w.rebuild_warning.diagnostic
    w.files.close_all()
    moved = plate.rename(tmp_path / "Moved.watPart")
    w.files.open_paths([assembly])
    ready(w)
    ws = w.active_product
    assert node["id"] in ws.errors
    ws.relink(node["id"], moved)
    ready(w)
    assert not ws.errors and len(ws.parts) == 1
    ws.update_product()
    ready(w)
    w.files.save()
    ready(w)
    w.new_product()
    outer = w.active_product
    outer.insert([assembly, assembly])
    ready(w)
    assert len(outer.parts) == 2 and not outer.errors, outer.errors
    first = outer.history.document.nodes[0]["id"]
    outer.open_node(first)
    assert w.active_product is ws
    ws.new_child()
    w.activate_document(outer.key)
    assert len(outer.stale) == 2
    outer.update_product()
    ready(w)
    assert not outer.stale and len(outer.parts) == 2


def test_mixed_windows_double_click_and_closed_unsaved_reference(window, tmp_path, monkeypatch):
    w = window
    part = w.manager.active
    copy_part(w)
    w.new_product()
    ws = w.active_product
    w.body_commands.paste_action.trigger()
    key = ws.history.document.nodes[0]["id"]
    w.workspace.set_windowed(True)
    w.workspace.arrange("horizontal")
    QTest.qWait(70)
    # First click in the other workbench has to be delivered to that view.
    for doc in (part, ws):
        doc.viewport.fit()
        point = QPoint(*map(round, doc.viewport.qt_position((50, 30, 10))))
        QTest.mouseClick(doc.viewport, Qt.MouseButton.LeftButton, pos=point)
        assert w.manager.active is doc
    assert ws.selection[0]["node"] == key
    assert w.assembly.toolbar.isVisible()
    w.workspace.set_windowed(False)
    w.files.close_document(part.key)
    ws.open_node(key)
    assert not w.active_product and w.history is not ws.resolved.sources[key, ()].history
    assert w.history.session.document_id == part.history.session.document_id
    w.files.close_document(w.active_key)
    assert w.active_product is ws
    paths = [tmp_path / s for s in ("Source.watPart", "Recovered.watProduct")]
    queue = iter(paths)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kw: (str(next(queue)), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Save)
    monkeypatch.setattr(w, "confirm_discard", lambda: QMessageBox.StandardButton.Save)
    w.files.close_all()
    ready(w)
    assert not w.documents and all(p.exists() for p in paths)
    w.files.open_paths([paths[1]])
    ready(w)
    assert not w.active_product.errors and len(w.active_product.parts) == 1


def test_prevent_circular_insertion(window, tmp_path, monkeypatch):
    w = window
    a, b = tmp_path / "A.watProduct", tmp_path / "B.watProduct"
    w.new_product()
    first = w.active_product
    save(w, monkeypatch, a)
    w.new_product()
    second = w.active_product
    second.insert([a])
    ready(w)
    save(w, monkeypatch, b)
    w.activate_document(first.key)
    first.insert([b])
    ready(w)
    assert not first.history.document.nodes
    assert "Circular" in str(w.rebuild_warning.diagnostic)
