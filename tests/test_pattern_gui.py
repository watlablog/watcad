"""Circular Pattern transactions, editable inputs, and real viewport selections."""

import math
import sys
import time

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

from gui_helpers import assert_ok_visible, sample_window
from watcad.document import History, PartDocument, circle, evaluate


def ready(w):
    deadline = time.monotonic() + 60
    while w.busy and time.monotonic() < deadline:
        QTest.qWait(20)
    assert not w.busy, w.statusBar().currentMessage()
    QApplication.processEvents()


@pytest.fixture
def window(monkeypatch):
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda kind, exc, tb: errors.append(exc))
    app = QApplication.instance() or QApplication(["watcad-circular-pattern"])
    w = sample_window()
    w.show()
    ready(w)
    yield w
    w.close()
    app.processEvents()
    assert not errors


def click(widget, xy=None):
    point = widget.rect().center() if xy is None else QPoint(*map(round, xy))
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=point)
    QApplication.processEvents()


def test_axis_picks_validation_and_cancel(window):
    w, view = window, window.viewport
    view.set_view("top")
    w.mode_combo.setCurrentIndex(w.mode_combo.findData("point"))
    button = w.part_toolbar.widgetForAction(w.pattern_action)
    click(button)
    panel = w.panel
    assert button.property("activeTool")
    assert view.mode == "all" and not panel.ok.isEnabled()
    pocket = w.history.document.features[-1]
    row = w.items["feature", pocket["id"]]
    w.tree.scrollToItem(row)
    QTest.mouseClick(w.tree.viewport(), Qt.MouseButton.LeftButton, pos=w.tree.visualItemRect(row).center())
    assert panel.feature["seed_id"] == pocket["id"]
    assert not panel.ok.isEnabled()
    click(view, view.qt_position([50, 0, 10]))
    assert panel.feature["axis_ref"]["kind"] == "edge"
    assert_ok_visible(panel)
    click(view, view.qt_position([13, 10, 10]))
    assert panel.feature["axis_ref"]["kind"] == "center_axis"
    assert panel.feature["axis_ref"]["target"]["kind"] == "edge"
    panel.mode.setCurrentIndex(panel.mode.findData("spacing"))
    panel.instances.setValue(5)
    panel.angle.setValue(90.)
    assert not panel.ok.isEnabled() and not panel.preview.isEnabled() and panel.error.text()
    panel.angle.setValue(45.)
    assert panel.ok.isEnabled() and not panel.error.text()
    panel.reverse.click()
    assert w.pattern_command.step == -45.
    panel.mode.setCurrentIndex(panel.mode.findData("total"))
    assert panel.angle.value() == 180. and w.pattern_command.step == -45.
    panel.angle.setValue(45.)
    assert w.pattern_command.step == -11.25
    panel.angle.setValue(360.)
    assert not panel.ok.isEnabled()
    panel.mode.setCurrentIndex(panel.mode.findData("complete"))
    assert panel.ok.isEnabled() and not panel.angle.isEnabled()
    assert panel.angle.value() == 72.
    QTest.keyClick(panel, Qt.Key.Key_Escape)
    assert w.state == "Idle" and not button.property("activeTool")
    assert not w.history.undo_stack and view.mode == "point"


def test_preselect_cylinder_and_recover_from_failed_pattern(window):
    w, view = window, window.viewport
    history = w.history
    before = history.snapshot
    # A cylindrical hole wall supplies its axis, even when picked before the command.
    index = next(f["index"] for f in before["faces"] if not f["planar"])
    w.part_selection.pick(("face", index))
    w.pattern_action.trigger()
    panel = w.panel
    assert panel.feature["axis_ref"]["target"]["kind"] == "face"
    assert not panel.ok.isEnabled()
    panel.seed.setCurrentIndex(panel.seed.findText("Pocket.1"))
    # The four-hole sample lies in the positive XY quadrant. Repeating the
    # through holes around the global origin misses the plate at instance 2.
    panel.axis.setCurrentIndex(panel.axis.findText("Z Axis"))
    click(panel.ok)
    ready(w)
    assert w.panel is panel and "Instance 2" in panel.error.text()
    assert not history.undo_stack and w.visible_snapshot is before
    assert panel.feature["seed_id"] == history.document.features[-1]["id"]
    panel.instances.setValue(3)
    assert not panel.error.text() and panel.ok.isEnabled()
    click(panel.cancel)
    assert view.selection.index == index and view.selection.kind == "face"


def test_preview_commit_edit_and_undo(window):
    w = window
    doc = PartDocument()
    sketch = doc.add_sketch({"plane": "XY"}, [circle(0, 0, 60)])
    pad = doc.add_feature("Pad", sketch["id"], length=5)
    hole = doc.add_sketch({"feature": pad["id"], "role": 2}, [circle(12, 0, 4)])
    pocket = doc.add_feature("Pocket", hole["id"], through_all=True)
    w.add_document(History(doc, evaluate(doc)))
    w.tree.setCurrentItem(w.items["feature", pocket["id"]])
    w.pattern_action.trigger()
    panel = w.panel
    assert panel.feature["seed_id"] == pocket["id"]
    panel.axis.setCurrentIndex(panel.axis.findText("Z Axis"))
    assert panel.angle.value() == 90. and panel.ok.isEnabled()
    assert len(w.pattern_command.guides.positions) == 4
    click(panel.preview)
    ready(w)
    assert w.preview_active, panel.error.text()
    assert w.visible_snapshot["metrics"]["volume"] == pytest.approx(math.pi*(900-4*4)*5)
    assert len(w.history.document.features) == 2
    panel.instances.setValue(6)
    assert not w.preview_active
    click(panel.preview)
    ready(w)
    assert w.preview_active, panel.error.text()
    QTest.keyClick(w.viewport, Qt.Key.Key_Return)
    ready(w)
    assert w.state == "Idle"
    pattern = w.history.document.features[-1]
    assert pattern["kind"] == "CircularPattern" and pattern["instances"] == 6
    assert len(w.history.undo_stack) == 1
    assert w.history.snapshot["metrics"]["volume"] == pytest.approx(math.pi*(900-6*4)*5)
    w._edit_item(w.items["feature", pattern["id"]])
    ready(w)
    assert w.panel.feature["axis_ref"] == {"kind": "global", "axis": "Z"}
    assert w.visible_snapshot["metrics"]["volume"] == pytest.approx(math.pi*(900-4)*5)
    w.panel.instances.setValue(7)
    click(w.panel.ok)
    ready(w)
    assert w.history.document.features[-1]["instances"] == 7
    w.undo()
    assert w.history.document.features[-1]["instances"] == 6
    w.undo()
    assert len(w.history.document.features) == 2
    w.redo()
    assert w.history.document.features[-1] == pattern


def test_current_solid_pitches_in_view_and_preview(window):
    w = window
    doc = PartDocument()
    owner = doc.add_body()["id"]
    profile = doc.add_sketch({"plane": "XY"}, [circle(12, 0, 4)], body_id=owner)
    doc.add_feature("Pad", profile["id"], length=5)
    w.add_document(History(doc, evaluate(doc)))
    w.viewport.set_view("top")
    w.tree.setCurrentItem(w.items["body", owner])
    w.pattern_action.trigger()
    panel = w.panel
    assert panel.seed.currentText() == "Current Solid"
    assert panel.feature["body_id"] == owner
    panel.axis.setCurrentIndex(panel.axis.findText("Z Axis"))
    panel.variable.click()
    dimensions = w.pattern_command.guides.dimensions
    assert dimensions.gaps == (90.,) * 4
    QTest.qWait(60)
    rect = dimensions.labels[0]
    QTest.mouseDClick(w.viewport, Qt.MouseButton.LeftButton, pos=rect.center().toPoint())
    QApplication.processEvents()
    assert dimensions.editing == 0 and dimensions.editor.isVisible()
    dimensions.editor.setText("270")
    QTest.keyClick(dimensions.editor, Qt.Key.Key_Return)
    assert dimensions.editing == 0 and dimensions.gaps == (90.,) * 4
    dimensions.editor.setText("60")
    QTest.keyClick(dimensions.editor, Qt.Key.Key_Return)
    assert dimensions.editing is None and dimensions.gaps == (60., 90., 90., 120.)
    assert panel.feature["pitches"] == {"0": 60.}
    click(panel.preview)
    ready(w)
    assert w.preview_active, panel.error.text()
    assert dimensions.gaps == (60., 90., 90., 120.)
    panel.interval.setCurrentIndex(1)
    panel.edit_pitch.click()
    dimensions.editor.setText("75")
    QTest.keyClick(dimensions.editor, Qt.Key.Key_Escape)
    assert w.preview_active and dimensions.editing is None
    panel.edit_pitch.click()
    dimensions.editor.setText("75")
    QTest.keyClick(dimensions.editor, Qt.Key.Key_Return)
    assert not w.preview_active and dimensions.gaps == (60., 75., 90., 135.)
    click(panel.ok)
    ready(w)
    assert w.state == "Idle" and not dimensions.labels
    assert w.history.snapshot["bodies"][owner]["metrics"]["volume"] == pytest.approx(math.pi * 4 * 4 * 5)
    pattern = w.history.document.features[-1]
    assert pattern["seed_id"] is None and pattern["pitches"] == {"0": 60., "1": 75.}
    w._edit_item(w.items["feature", pattern["id"]])
    ready(w)
    assert w.panel.variable.isChecked() and w.panel.interval.count() == 4
    assert w.pattern_command.guides.dimensions.gaps == (60., 75., 90., 135.)
    w.panel.reset_pitch.click()
    assert w.pattern_command.guides.dimensions.gaps == (90., 75., 90., 105.)
    dimensions = w.pattern_command.guides.dimensions
    w.panel.interval.setCurrentIndex(1)
    QTest.qWait(60)
    QTest.mouseClick(w.viewport, Qt.MouseButton.RightButton, pos=dimensions.labels[1].center().toPoint())
    menu = w.pattern_command.guides.findChild(QMenu)
    assert menu and menu.actions()[0].text() == "Reset to Automatic"
    menu.actions()[0].trigger()
    menu.close()
    assert dimensions.gaps == (90.,) * 4
    w.panel.variable.click()
    assert not w.pattern_command.guides.dimensions.gaps and "pitches" not in w.panel.feature
    w.panel.cancel.click()
    assert w.history.document.features[-1] == pattern


def test_pitch_selection_with_dense_and_partial_patterns(window):
    w = window
    w.pattern_action.trigger()
    panel = w.panel
    assert panel.feature["seed_id"] is None
    panel.axis.setCurrentIndex(panel.axis.findText("Z Axis"))
    panel.variable.click()
    panel.instances.setValue(360)
    panel.interval.setCurrentIndex(359)
    w.viewport.set_view("front")
    QTest.qWait(60)
    dims = w.pattern_command.guides.dimensions
    assert 359 in dims.labels and len(dims.labels) < 360
    panel.set_pitch(359, .75)
    assert dims.gaps[-2:] == (1.25, .75)
    panel.instances.setValue(4)
    assert panel.feature["pitches"] == {}
    panel.mode.setCurrentIndex(panel.mode.findData("total"))
    panel.angle.setValue(120)
    panel.set_pitch(1, 30)
    assert dims.gaps == (40., 30., 50.) and panel.interval.count() == 3
    panel.mode.setCurrentIndex(panel.mode.findData("spacing"))
    panel.angle.setValue(50)
    panel.reverse.click()
    assert dims.gaps == (50., 30., 50.)
    panel.angle.setValue(180)
    assert not panel.ok.isEnabled() and not dims.gaps
    panel.angle.setValue(60)
    assert panel.ok.isEnabled() and dims.gaps == (60., 30., 60.)
    panel.cancel.click()
    assert not w.history.undo_stack


def test_redundant_current_solid_gives_preview_warning(window):
    w = window
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [circle(0, 0, 12)])
    doc.add_feature("Pad", profile["id"])
    w.add_document(History(doc, evaluate(doc)))
    w.pattern_action.trigger()
    panel = w.panel
    panel.axis.setCurrentIndex(panel.axis.findText("Z Axis"))
    panel.preview.click()
    ready(w)
    assert w.preview_active, panel.error.text()
    assert not w.rebuild_warning.error and w.rebuild_warning.isVisible()
    assert "instances 2-4" in w.rebuild_warning.message.text()
    panel.cancel.click()
    assert not w.rebuild_warning.isVisible()
