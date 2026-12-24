"""Clipboard workflows against the real Part editor and modeling worker."""

import sys
import traceback

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gui_helpers import sample_window
from test_circular_pattern import disk, Z
from test_file_gui import ready
from test_part_tree import click
from watcad.document import PartDocument, circle, rectangle


@pytest.fixture
def window(monkeypatch):
    app = QApplication.instance() or QApplication(["watcad-elements"])
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: errors.append("".join(traceback.format_exception(*args))))
    w = sample_window()
    w.show()
    ready(w)
    yield w
    for _ in range(4):
        if w.state != "Idle":
            w.escape()
    w.close()
    app.processEvents()
    assert not errors, "\n".join(errors)


def copy(w, *keys):
    for n, key in enumerate(keys):
        click(w, key, Qt.KeyboardModifier.ControlModifier if n else Qt.KeyboardModifier.NoModifier)
    cmd = w.body_commands
    assert cmd.copy_action.isEnabled()
    cmd.copy_action.trigger()
    assert cmd.elements, w.rebuild_warning.message.text()


def paste(w, key):
    if key:
        click(w, key)
    w.body_commands.paste_action.trigger()
    ready(w)
    assert w.body_commands.workflow, w.rebuild_warning.message.text()
    return w.panel or w.body_commands.dialog


def test_variable_pattern_alone_or_with_input(window):
    w = window
    src = disk()
    seed = src.features[-1]["id"]
    pat = src.add_pattern(seed, Z, variable_pitch=True, pitches={"0": 60.})
    w._reset(src)
    ready(w)
    copy(w, ("feature", pat["id"]))
    target = PartDocument()
    s = target.add_sketch({"plane": "XY"}, [rectangle(10, 0, 5, 7)])
    target.add_feature("Pad", s["id"])
    w._reset(target)
    ready(w)
    h = w.history
    before = h.document
    panel = paste(w, ("body", 0))
    assert panel.feature["seed_id"] is None
    assert panel.feature["pitches"] == {"0": 60.}
    panel.preview.click()
    ready(w)
    assert w.preview_active and h.document is before
    panel.cancel.click()
    assert not w.body_commands.workflow and h.document is before
    panel = paste(w, ("body", 0))
    panel.ok.click()
    ready(w)
    assert h.document.features[-1]["seed_id"] is None
    assert h.snapshot["metrics"]["solid_count"] == 4
    w.undo()
    assert h.document == before

    w._reset(disk())
    ready(w)
    f = w.history.document.features[-1]
    panel = paste(w, ("feature", f["id"]))
    assert panel.feature["seed_id"] == f["id"]
    panel.ok.click()
    ready(w)
    assert w.history.document.features[-1]["pitches"] == {"0": 60.}


def test_copy_pad_rebind_profile_and_support(window):
    w = window
    f = w.history.document.features[0]
    copy(w, ("feature", f["id"]))
    w.new_part()
    ready(w)
    h = w.history
    before = h.document
    panel = paste(w, ("body", 0))
    assert panel.sketch.currentData() and panel.ok.isEnabled()
    panel.change_support.click()
    dialog = w.body_commands.dialog
    dialog.pick_plane("YZ")
    dialog.show_preview.click()
    ready(w)
    assert dialog.preview and h.document is before
    dialog.ok.click()
    ready(w)
    assert h.document.sketches[-1]["support"] == {"plane": "YZ"}
    assert len(h.undo_stack) == 1
    w.undo()
    assert h.document == before

    doc = PartDocument()
    sketch = doc.add_sketch({"plane": "XY"}, [circle(0, 0, 10)])
    w._reset(doc)
    ready(w)
    w.items["body", 0].setExpanded(True)
    panel = paste(w, ("sketch", sketch["id"]))
    panel.length.setValue(4.)
    panel.ok.click()
    ready(w)
    assert len(w.history.document.sketches) == 1
    assert w.history.document.features[-1]["length"] == 4.


def test_batch_copy_one_undo_and_preview(window):
    w = window
    copy(w, *(("feature", f["id"]) for f in w.history.document.features))
    w.new_part()
    ready(w)
    h = w.history
    original = h.document
    dialog = paste(w, ("body", 0))
    assert not dialog.ok.isEnabled()
    dialog.show_preview.click()
    ready(w)
    assert dialog.preview and h.document is original, dialog.message.text()
    dialog.ok.click()
    ready(w)
    assert len(h.document.features) == 2 and len(h.document.sketches) == 2
    assert len(h.undo_stack) == 1
    w.undo()
    assert h.document == original


def test_construction_and_associative_measure(window):
    w = window
    doc = PartDocument()
    point = doc.add_geometry("Point", method="coordinates", x=1., y=2., z=3.)
    w._reset(doc)
    ready(w)
    copy(w, ("geometry", point["id"]))
    panel = paste(w, ("group", point["group_id"]))
    panel.ok.click()
    ready(w)
    assert len(w.history.document.geometry_features) == 2
    w._reset(disk())
    ready(w)
    w.start_measure("inertia")
    w.panel.keep_box.setChecked(True)
    w.panel.ok.click()
    ready(w)
    m = w.history.document.measures[0]
    copy(w, ("measure", m["id"]))
    panel = paste(w, ("body", 0))
    panel.ok.click()
    ready(w)
    assert len(w.history.document.measures) == 2


def test_boolean_copy_with_its_tool(window):
    w = window
    doc = PartDocument()
    for owner, x in ((0, 0), (doc.add_body()["id"], 7)):
        sid = doc.add_sketch({"plane": "XY"}, [rectangle(x, 0, 10, 10)], body_id=owner)["id"]
        doc.add_feature("Pad", sid)
    op = doc.add_boolean("Add", owner)
    w._reset(doc)
    ready(w)
    copy(w, ("feature", op["id"]))
    w.new_part()
    ready(w)
    h = w.history
    panel = paste(w, ("body", 0))
    assert len(panel.tools) == 1 and len(h.document.bodies) == 1
    panel.ok.click()
    ready(w)
    assert len(h.document.bodies) == 2 and h.document.features[-1]["kind"] == "Add"
    assert len(h.undo_stack) == 1


def test_sketch_empty_target_cancel_then_commit(window):
    w = window
    doc = PartDocument()
    s = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 10, 10)])
    w._reset(doc)
    ready(w)
    copy(w, ("sketch", s["id"]))
    w.new_part()
    ready(w)
    h = w.history
    dialog = paste(w, None)
    dialog.cancel.click()
    ready(w)
    assert w.can_switch() and not h.undo_stack
    dialog = paste(w, ("plane", "ZX"))
    dialog.show_preview.click()
    ready(w)
    dialog.ok.click()
    ready(w)
    assert h.document.sketches[-1]["support"] == {"plane": "ZX"}


def test_copy_chamfer_accepts_preselection_and_cancels(window):
    from watcad.document import evaluate
    from watcad.dressup import candidate

    w = window
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 15, 12)])
    doc.add_feature("Pad", profile["id"])
    basic = doc.clone()
    snapshot = evaluate(doc)
    op = doc.add_dress_up("Chamfer", mode="lengths", length1=.4, length2=.7)
    op["targets"] = [candidate(snapshot, op, "face", 0)]
    w._reset(doc)
    ready(w)
    copy(w, ("feature", op["id"]))
    w._reset(basic)
    ready(w)
    w.part_selection.pick(("face", 0))
    panel = paste(w, None)
    assert panel.feature["length2"] == .7 and panel.ok.isEnabled()
    panel.ok.click()
    ready(w)
    assert w.history.document.features[-1]["kind"] == "Chamfer"


def test_extract_reassign_and_paste_group(window):
    from watcad.document import evaluate, sample_document
    from watcad.measurement import solid_target

    w = window
    src = sample_document()
    obj = src.add_geometry("Extract", surface=solid_target(evaluate(src), "face", 0))
    w._reset(src)
    ready(w)
    copy(w, ("geometry", obj["id"]))
    w._reset(sample_document())
    ready(w)
    panel = paste(w, ("body", 0))
    assert w.geometry_command
    w.geometry_command.pick(("face", 2))
    panel.ok.click()
    ready(w)
    assert w.history.document.geometry_features, w.statusBar().currentMessage()
    group = w.history.document.geometry_groups[-1]
    copy(w, ("group", group["id"]))
    dialog = paste(w, ("part", None))
    dialog.show_preview.click()
    ready(w)
    assert dialog.preview, dialog.message.text()
    dialog.ok.click()
    ready(w)
    assert len(w.history.document.geometry_groups) == 2


def test_measure_cross_part_forces_new_input(window):
    w = window
    w.start_measure("item")
    from watcad.measurement import solid_target
    w.measure_command.choose(solid_target(w.visible_snapshot, "edge", 0))
    w.panel.keep_box.setChecked(True)
    w.panel.ok.click()
    ready(w)
    m = w.history.document.measures[0]
    copy(w, ("measure", m["id"]))
    w._reset(disk())
    ready(w)
    panel = paste(w, ("part", None))
    assert not panel.ok.isEnabled()
    w.measure_command.choose(solid_target(w.visible_snapshot, "face", 0))
    panel.ok.click()
    ready(w)
    assert w.history.document.measures[0]["targets"][0]["kind"] == "face"


def test_batch_edit_and_cancel_preview(window):
    w = window
    copy(w, *(("feature", f["id"]) for f in w.history.document.features))
    w.new_part()
    ready(w)
    h = w.history
    original = h.document
    dialog = paste(w, ("body", 0))
    dialog.edit.click()
    ready(w)
    w.panel.length.setValue(14.)
    w.panel.ok.click()
    ready(w)
    assert w.body_commands.dialog is dialog and not h.undo_stack
    dialog.show_preview.click()
    ready(w)
    assert dialog.preview and h.document is original, dialog.message.text()
    assert dialog.preview[0].features[0]["length"] == 14.
    dialog.cancel.click()
    assert h.document is original and not h.undo_stack


def test_batch_change_variable_pattern_to_equal_before_commit(window):
    w = window
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [circle(10, 0, 4)])
    pad = doc.add_feature("Pad", profile["id"])
    pattern = doc.add_pattern(pad["id"], Z, variable_pitch=True, pitches={"0": 60.})
    w._reset(doc)
    ready(w)
    copy(w, ("feature", pad["id"]), ("feature", pattern["id"]))
    w.new_part()
    ready(w)
    dialog = paste(w, ("body", 0))
    dialog.tree.setCurrentItem(dialog.tree.topLevelItem(1))
    dialog.edit.click()
    ready(w)
    assert w.panel.variable.isChecked()
    w.panel.variable.setChecked(False)
    w.panel.ok.click()
    ready(w)
    dialog.show_preview.click()
    ready(w)
    assert dialog.preview, dialog.message.text()
    dialog.ok.click()
    ready(w)
    pad, pattern = w.history.document.features
    assert pattern["seed_id"] == pad["id"]
    assert "variable_pitch" not in pattern and "pitches" not in pattern
    assert len(w.history.undo_stack) == 1


def test_sketch_paste_uses_selected_planar_face(window):
    w = window
    s = w.history.document.sketches[0]
    w.items["feature", w.history.document.features[0]["id"]].setExpanded(True)
    copy(w, ("sketch", s["id"]))
    w._reset(disk())
    ready(w)
    face = next(f for f in w.visible_snapshot["faces"] if f["role"] == 2)
    w.part_selection.pick(("face", face["index"]))
    support = w.selected_support
    assert support and "feature" in support
    dialog = paste(w, None)
    dialog.ok.click()
    ready(w)
    assert w.history.document.sketches[-1]["support"] == support


def test_failed_batch_preserves_destination(window):
    w = window
    copy(w, *(("feature", f["id"]) for f in w.history.document.features))
    w.new_part()
    ready(w)
    h = w.history
    original = h.document
    dialog = paste(w, ("body", 0))
    # Invalid downstream input must keep the entire preview private.
    dialog.plan.draft.features[-1]["sketch_id"] = 99999
    dialog.show_preview.click()
    ready(w)
    assert dialog.message.text() and not dialog.ok.isEnabled()
    assert h.document is original and not h.undo_stack
    dialog.cancel.click()
    assert w.can_switch() and h.document is original


def test_close_source_and_change_profile_in_pasted_pad(window):
    w = window
    copy(w, ("feature", w.history.document.features[0]["id"]))
    original = w.active_key
    w.new_part()
    ready(w)
    assert w.files.close_document(original)
    ready(w)
    doc = PartDocument()
    existing = doc.add_sketch({"plane": "XY"}, [circle(5, 5, 4)])
    w._reset(doc)
    ready(w)
    panel = paste(w, ("body", 0))
    panel.sketch.setCurrentIndex(panel.sketch.findData(existing["id"]))
    assert not panel.change_support.isEnabled()
    panel.ok.click()
    ready(w)
    assert w.history.document.sketches == [existing]
    assert w.history.document.features[-1]["sketch_id"] == existing["id"]


def test_replace_input_in_pasted_set_requires_matching_geometry(window):
    from watcad.document import evaluate, sample_document
    from watcad.measurement import solid_target

    w = window
    doc = sample_document()
    doc.add_geometry("Extract", surface=solid_target(evaluate(doc), "face", 0))
    w._reset(doc)
    ready(w)
    copy(w, ("group", doc.active_geometry_group_id))
    w._reset(sample_document())
    ready(w)
    dialog = paste(w, ("part", None))
    assert not dialog.ok.isEnabled()
    dialog.replace.click()
    dialog.pick_plane("XY")
    assert dialog.message.text() and dialog.picking and not dialog.ok.isEnabled()
    assert dialog._geometry_pick(("face", 0))
    dialog.show_preview.click()
    ready(w)
    assert dialog.preview, dialog.message.text()
    dialog.ok.click()
    ready(w)
    assert w.history.document.geometry_features[-1]["kind"] == "Extract"


def test_unresolved_body_keeps_its_nested_sets_visible_in_tree(window):
    from watcad import bodycopy
    from watcad.document import History, evaluate
    from test_boolean_file import block

    src = PartDocument()
    pad = block(src, 0, (0, 0, 20, 20), 4)
    owner = src.add_body()["id"]
    group = src.add_group(body_id=owner)
    subgroup = src.add_group(parent_id=group["id"])
    point = src.add_geometry("Point", method="coordinates", x=0, y=0, z=0)
    block(src, owner, (2, 2, 5, 3), 6, support={"feature": pad["id"], "role": 2})
    clip = bodycopy.capture(src, evaluate(src), [owner])
    draft, snap, (pending,) = bodycopy.paste(PartDocument(), clip)
    w = window
    w.add_document(History(draft, snap))
    ready(w)
    row = w.items["body", pending]
    for entry in (group, subgroup, point):
        row, = [row.child(i) for i in range(row.childCount()) if row.child(i).text(0) == entry["name"]]
        assert row.data(0, Qt.ItemDataRole.UserRole)[0] == "pending"
