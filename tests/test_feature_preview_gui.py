"""Reuse only successful, unchanged solid previews when the user clicks OK."""
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QSignalBlocker

from test_dressup_gui import ready, window
from watcad.document import PartDocument, rectangle


def start(w, kind):
    if kind in ("Pad", "Pocket"):
        feature = next(f for f in w.history.document.features if f["kind"] == kind)
        w.start_feature(kind, feature["id"])
        if kind == "Pocket":
            w.panel.first.type.setCurrentText("Length")
        w.panel.length.setValue(15 if kind == "Pad" else 3)
    elif kind in ("Shaft", "Groove"):
        doc = PartDocument()
        support = {"plane": "XY"}
        if kind == "Groove":
            plate = doc.add_sketch(support, [rectangle(0, 0, 30, 30)])
            pad = doc.add_feature("Pad", plate["id"])
            support = {"feature": pad["id"], "role": 2}
        profile = doc.add_sketch(support, [rectangle(5, 3, 10, 4)])
        w._reset(doc)
        ready(w)
        w.tree.setCurrentItem(w.items["sketch", profile["id"]])
        w.start_feature(kind)
        w.panel.set_reference({"kind": "global", "axis": "X"})
        w.panel.angle.setValue(30)
        w.panel.reverse.setChecked(kind == "Groove")
    else:
        w.start_feature(kind)
        w.dressup_command.toggle(("edge", 2))
    assert w.panel.preview.isEnabled(), w.panel.error.text()


@pytest.mark.parametrize("kind", ["Pad", "Pocket", "Shaft", "Groove", "EdgeFillet", "Chamfer"])
def test_preview_and_ok_submit_one_job(window, kind):
    w = window
    start(w, kind)
    original = w.history.snapshot
    before = w.kernel.counter
    w.panel.preview.click()
    ready(w)
    assert w.preview_active and w.history.snapshot is original, w.panel.error.text()
    preview = w.manager.active.source_snapshot
    if kind == "Pad":
        w.part_tree.set_visibility([("body", 0)], False)
        assert not w.visible_snapshot["mesh"]
    w.panel.ok.click()
    ready(w)
    assert w.kernel.counter == before + 1
    assert w.history.snapshot is preview and preview["mesh"]
    assert w.state == "Idle" and len(w.history.undo_stack) == 1
    w.undo()
    assert w.history.snapshot is original
    w.redo()
    assert w.history.snapshot is preview


@pytest.mark.parametrize("action", ["change", "silent_change", "cancel", "exit"])
def test_edited_or_closed_preview_requires_new_evaluation(window, action):
    w = window
    start(w, "Chamfer" if action == "exit" else "Pad")
    w.panel.preview.click()
    ready(w)
    assert w.preview_active
    previous = w.manager.active.source_snapshot
    if action == "change":
        w.panel.length.setValue(16)
        w.panel.length.setValue(15)
    elif action == "silent_change":
        # Guard against draft differences even without a parameters_changed signal.
        with QSignalBlocker(w.panel.length):
            w.panel.length.setValue(17)
        assert w.preview_active
    elif action == "cancel":
        w.panel.cancel.click()
        start(w, "Pad")
    else:
        w.panel.preview.click()
    before = w.kernel.counter
    w.panel.ok.click()
    ready(w)
    assert w.kernel.counter == before + 1
    assert w.state == "Idle" and w.history.snapshot is not previous
    if action == "silent_change":
        assert w.history.snapshot["frames"][w.history.document.sketches[1]["id"]]["o"][2] == pytest.approx(17)
