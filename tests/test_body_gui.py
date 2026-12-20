"""Desktop integration of body clipboard, modal choices and reference picking."""

import sys

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtCore import QPoint, QTimer, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from gui_helpers import sample_window
from test_file_gui import choose, ready
from test_part_tree import capture, click
from watcad import external, sketch
from watcad.document import PartDocument, circle, rectangle, sample_document
from watcad.pasteui import PasteSpecial

BUTTON = QMessageBox.StandardButton


@pytest.fixture
def window(monkeypatch):
    app = QApplication.instance() or QApplication(["watcad-body-copy"])
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda typ, exc, tb: errors.append(exc))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: BUTTON.Cancel)
    w = sample_window()
    w.show()
    ready(w)
    yield w
    ready(w)
    if w.body_commands.dialog:
        w.body_commands.dialog.reject()
    w.close()
    app.processEvents()
    assert not errors, errors


def copy(w, *ids, shortcut=False):
    for i, owner in enumerate(ids):
        click(w, ("body", owner), Qt.KeyboardModifier.ControlModifier if i else Qt.KeyboardModifier.NoModifier)
    assert w.body_commands.copy_action.isEnabled()
    if shortcut:
        w.activateWindow()
        assert QTest.qWaitForWindowActive(w)
        QTest.keySequence(w.tree, QKeySequence(QKeySequence.StandardKey.Copy))
    else:
        w.body_commands.copy_action.trigger()
    ready(w)
    assert w.body_commands.clipboard
    assert {b["id"] for b in w.body_commands.clipboard.bodies} == set(ids)


def paste(w, *, shortcut=False):
    assert w.body_commands.paste_action.isEnabled()
    if shortcut:
        w.activateWindow()
        assert QTest.qWaitForWindowActive(w)
        QTest.keySequence(w.tree, QKeySequence(QKeySequence.StandardKey.Paste))
    else:
        w.body_commands.paste_action.trigger()
    ready(w)


def linked(w):
    doc = sample_document()
    owner = doc.add_body()["id"]
    profile = doc.add_sketch({"feature": doc.features[0]["id"], "role": 2},
                             [rectangle(28, 15, 36, 27)], body_id=owner)
    doc.add_feature("Pad", profile["id"], length=18)
    w._reset(doc)
    ready(w)
    copy(w, owner)
    return owner


def test_clipboard_shortcuts_and_paste_special(window):
    w = window
    copy(w, 0, shortcut=True)
    assert w.body_commands.clipboard.can_result
    w.remove_documents([w.active_key])
    assert not w.body_commands.paste_action.isEnabled()
    w.new_part()
    ready(w)
    paste(w, shortcut=True)
    first = w.active_body_id
    assert first and w.history.document.features[-1]["kind"] == "Pocket"
    assert w.part_tree.keys() == [("body", first)]
    w.undo()
    assert len(w.history.document.bodies) == 1
    w.redo()
    assert w.active_body_id == first
    w.start_feature("Pad", w.history.document.features[0]["id"])
    w.panel.length.setValue(12)
    w.evaluate_feature(True)
    ready(w)
    assert w.history.snapshot["bodies"][first]["metrics"]["bounds"][1][2] == pytest.approx(12)
    w.part_tree.menu(click(w, ("body", 0)))
    menu = QApplication.activePopupWidget()
    action = next(a for a in menu.actions() if a.text() == "Paste...")
    menu.close()
    seen = []

    def choose_result():
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, PasteSpecial):
            seen.append(dialog.history.isChecked())
            dialog.result.click()
            capture(w, "paste-special", dialog)
            dialog.accept()
        elif dialog:
            dialog.reject()

    QTimer.singleShot(60, choose_result)
    action.trigger()
    ready(w)
    assert seen == [True]
    new = w.active_body_id
    assert new != first and [b["id"] for b in w.history.document.bodies] == [0, new, first]
    result = w.history.document.features[-1]
    assert result["kind"] == "Solid"
    assert w.history.snapshot["bodies"][new]["metrics"]["face_count"] == 10
    w._edit_item(w.items["feature", result["id"]])
    w.manager.active.dialogs[-1].close()
    click(w, ("body", new))
    w.delete_selected()
    ready(w)
    assert not w.history.document.solids
    w.undo()
    assert w.history.document.solids


def test_decline_cancel_and_manual_repair(window, monkeypatch):
    w = window
    owner = linked(w)
    source = w.active_key
    w.activate_document(next(key for key in w.documents if key != source))
    original = w.history.document
    paste(w)
    assert w.history.document is original and not w.history.undo_stack
    monkeypatch.setattr(QMessageBox, "question", lambda *a: BUTTON.No)
    paste(w)
    broken = w.history.document.bodies[-1]
    ident = broken["id"]
    assert "pending" in broken and not w.history.snapshot["bodies"][ident]["mesh"]
    assert w.rebuild_warning.error and w.active_body_id == 0
    assert w.items["body", ident].child(0).child(0).child(0).text(0) == "Missing Support"
    w.define_in_work_object(ident)
    assert w.active_body_id == 0
    w.viewport.set_view("iso")
    w._edit_item(w.items["body", ident])
    diag = w.body_commands.dialog
    assert not w.can_switch() and not w.body_commands.copy_action.isEnabled()
    capture(w, "repair-body", diag)
    diag.replace.click()
    QTest.mouseClick(w.viewport.interactor, Qt.MouseButton.LeftButton,
                     pos=QPoint(*map(round, w.viewport.qt_position((54, 29, 10)))))
    assert diag.ok.isEnabled(), diag.message.text()
    diag.show_preview.click()
    ready(w)
    assert diag.preview and "pending" in w.history.document.body(ident)
    diag.ok.click()
    ready(w)
    assert w.history.document.sketches[-1]["support"] == {"feature": original.features[0]["id"], "role": 2}
    assert w.history.snapshot["bodies"][ident]["metrics"]["volume"] == pytest.approx(17496)
    w.undo()
    assert w.history.document.body(ident)["pending"]
    for action in ("retry", "convert"):
        w.body_commands.repair(ident)
        diag = w.body_commands.dialog
        getattr(diag, action).click()
        ready(w)
        assert diag.preview, diag.message.text()
        diag.ok.click()
        ready(w)
        assert w.history.document.features[-1]["kind"] == ("Solid" if action == "convert" else "Pad")
        w.undo()
    click(w, ("body", ident))
    assert not w.body_commands.copy_action.isEnabled()
    w.delete_selected()
    ready(w)
    assert w.history.document.bodies == original.bodies and not w.history.document.solids
    w.undo()
    assert "pending" in w.history.document.body(ident)


def test_same_part_isolate_and_replace(window, monkeypatch):
    w = window
    owner = linked(w)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: BUTTON.Yes)
    paste(w)
    new = w.active_body_id
    assert new != owner and "Isolated 1" in w.rebuild_warning.message.text()
    key = next(k for k in w.items if k[0] == "isolated")
    row = w.items[key]
    assert row.text(0) == "Isolated Plane.1"
    row.parent().parent().setExpanded(True)
    row.parent().setExpanded(True)
    click(w, key)
    assert w.viewport.overlays
    capture(w, "isolated-plane")
    w._edit_item(row)
    ready(w)
    diag = w.body_commands.dialog
    diag.pick_plane("XY")
    diag.ok.click()
    ready(w)
    assert w.history.document.sketches[-1]["support"] == {"plane": "XY"}
    assert key not in w.items
    w.undo()
    assert key in w.items
    w.undo()
    monkeypatch.setattr(QMessageBox, "question", lambda *a: BUTTON.No)
    paste(w)
    assert w.history.document.sketches[-1]["support"] == w.history.document.sketches[-2]["support"]


def test_paste_multiple_order_and_undo(window):
    w = window
    owner = linked(w)
    copy(w, owner, 0)
    assert not w.body_commands.clipboard.issues
    w.workspace.set_windowed(True)
    w.new_part()
    ready(w)
    assert w.workspace.windowed
    paste(w)
    assert len(w.history.undo_stack) == 1 and len(w.history.document.bodies) == 3
    assert w.history.document.sketches[-1]["support"]["feature"] == w.history.document.features[0]["id"]
    assert len(w.part_tree.keys()) == 2
    w.undo()
    assert not w.history.document.features and w.active_body_id == 0
    w.redo()
    assert w.active_body_id == w.history.document.bodies[-1]["id"]


def test_persist_pending_and_replace_support_and_projection(window, monkeypatch, tmp_path):
    w = window
    snap = w.history.snapshot
    doc = sample_document()
    i = next(i for i, e in enumerate(snap["boundary_refs"]) if e and e["kind"] == "circle")
    owner = doc.add_body()["id"]
    support = {"feature": doc.features[0]["id"], "role": 2}
    profile = sketch.normalize(doc.add_sketch(support, [], body_id=owner))
    doc.sketches[-1] = profile
    ref = external.external_candidate(snap, external.support_frame(snap, support), "edge", i)
    projection = external.attach(profile, ref)
    ring = sketch.add_circle(profile, ref["geometry"]["center"], 2)
    sketch.add_constraint(profile, "concentric", [ring, projection])
    doc.add_feature("Pad", profile["id"], length=2)
    w._reset(doc)
    ready(w)
    copy(w, owner)
    # The new reference is only circular on the NEW support plane.
    target = PartDocument()
    support = target.add_sketch({"plane": "YZ"}, [circle(90, 50, 6)])
    target.add_feature("Pad", support["id"])
    w._reset(target)
    ready(w)
    destination = w.active_key
    monkeypatch.setattr(QMessageBox, "question", lambda *a: BUTTON.No)
    paste(w)
    ident = w.history.document.bodies[-1]["id"]
    path = tmp_path / "Pending.watPart"
    choose(monkeypatch, path)
    w.save_as_action.trigger()
    ready(w)
    assert path.is_file()
    w.remove_documents([destination])
    w.open_action.trigger()
    ready(w)
    assert w.history.session.path == path and "pending" in w.history.document.body(ident)
    w.body_commands.repair(ident)
    diag = w.body_commands.dialog
    diag.retry.click()
    ready(w)
    assert diag.preview, diag.message.text()
    diag.cancel.click()
    assert not w.history.undo_stack and not w.history.snapshot["bodies"][ident]["mesh"]
    w.body_commands.repair(ident)
    diag = w.body_commands.dialog
    diag.replace.click()
    diag.pick_plane("YZ")
    diag.tree.setCurrentItem(diag.tree.topLevelItem(1))
    diag.replace.click()
    w.viewport.set_view("right")
    diag.pick(*map(round, w.viewport.qt_position((10, 93, 50))))
    assert diag.ok.isEnabled(), diag.message.text()
    diag.ok.click()
    ready(w)
    assert w.history.snapshot["bodies"][ident]["metrics"]["centroid"] == pytest.approx([1, 90, 50])
    assert w.history.document.sketches[-1]["external_refs"][projection[1]]["key"]


@pytest.mark.parametrize("feature,plane,axis", [("Pad", "ZX", "Z"), ("Shaft", "XY", "Y")])
def test_reassign_reference_to_global_axis(window, monkeypatch, feature, plane, axis):
    w = window
    doc = sample_document()
    guide = sketch.normalize(doc.add_sketch({"plane": plane}, []))
    doc.sketches[-1] = guide
    line = sketch.add_line(guide, [0, 0], [4, 0] if feature == "Pad" else [0, 4], construction=True)
    ident = doc.add_body()["id"]
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(4, 3, 2, 5)], body_id=ident)
    key = "direction_ref" if feature == "Pad" else "axis_ref"
    ref = dict(kind="line", sketch_id=guide["id"], entity_id=line[1])
    doc.add_feature(feature, profile["id"], **{key: ref})
    w._reset(doc)
    ready(w)
    copy(w, ident)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: BUTTON.Yes)
    paste(w)
    assert w.history.document.features[-1][key]["kind"] == "isolated"
    row = next(row for k, row in w.items.items() if k[0] == "isolated")
    w._edit_item(row)
    ready(w)
    diag = w.body_commands.dialog
    diag.choices.activated.emit(diag.choices.findText(axis + " Axis"))
    assert diag.ok.isEnabled()
    diag.ok.click()
    ready(w)
    assert w.history.document.features[-1][key] == {"kind": "global", "axis": axis}
