"""Actual Mac desktop integration for the CAD workbench."""

from copy import deepcopy
import os
from pathlib import Path
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from PySide6.QtWidgets import QToolButton

from watcad.document import PartDocument, rectangle
from watcad.panels import SketchPanel, FeaturePanel
from watcad.ui import ViewerWindow
from watcad.viewdata import Selection


def wait_ready(window):
    deadline = time.monotonic() + 60
    while (window.busy or window.history is None) and time.monotonic() < deadline:
        QTest.qWait(20)
    assert window.history is not None, window.statusBar().currentMessage()
    assert not window.busy, window.statusBar().currentMessage()
    QApplication.processEvents()


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["watcad-test"])


@pytest.fixture
def window(app):
    window = ViewerWindow()
    window.confirm_discard = lambda: True
    window.show()
    wait_ready(window)
    yield window
    window.close()
    app.processEvents()


def test_english_sample_tree_and_transparent_overlay(window):
    root = window.tree.topLevelItem(0)
    assert root.text(0) == "Part1"
    assert [root.child(i).text(0) for i in range(4)] == ["XY plane","YZ plane","ZX plane","PartBody"]
    body = root.child(3)
    assert [body.child(i).text(0) for i in range(2)] == ["Pad.1","Pocket.1"]
    assert body.child(0).child(0).text(0) == "Sketch.1"
    assert body.child(1).child(0).text(0) == "Sketch.2"
    assert not hasattr(window,"case_combo")
    assert not window.tree.viewport().autoFillBackground()
    assert not window.tree.mask().contains(QPoint(20,window.tree.height()-20))
    assert window.viewport.isValid()
    assert window.history.snapshot["metrics"]["volume"] == pytest.approx(58869.026645, rel=1e-6)
    QTest.keyClick(window.viewport,Qt.Key.Key_F3)
    assert not window.tree.isVisible()
    QTest.keyClick(window.viewport,Qt.Key.Key_F3)
    assert window.tree.isVisible()
    if os.environ.get("WATCAD_GUI_ARTIFACTS"):
        directory=Path(os.environ["WATCAD_GUI_ARTIFACTS"])
        directory.mkdir(parents=True,exist_ok=True)
        window.grab().save(str(directory/"workbench.png"))


@pytest.mark.parametrize("select_first",[True,False])
def test_sketch_support_both_orders_and_cancel(window,select_first):
    if select_first:
        window.tree.setCurrentItem(window.items[("plane","XY")])
        window.start_sketch()
    else:
        window.start_sketch()
        assert "Select a plane" in window.statusBar().currentMessage()
        window.tree.setCurrentItem(window.items[("plane","XY")])
    assert isinstance(window.panel,SketchPanel)
    assert window.viewport.sketch_frame["o"] == [0,0,0]
    assert window.workbench.text().strip() == "Sketcher"
    original=window.history.document.clone()
    window.cancel_command()
    assert window.panel is None and window.history.document == original


def test_pad_edit_preview_cancel_commit_and_undo(window):
    pad=window.history.document.features[0]
    original=window.history.document.clone()
    window.start_feature("Pad",pad["id"])
    window.panel.length.setValue(15)
    window.evaluate_feature(False)
    wait_ready(window)
    assert window.history.document == original
    assert window.visible_snapshot["frames"][original.sketches[1]["id"]]["o"][2] == pytest.approx(15)
    window.panel.length.setValue(16)
    assert not window.preview_active
    assert window.visible_snapshot is window.history.snapshot
    window.cancel_command()
    assert window.history.document == original
    window.start_feature("Pad",pad["id"])
    window.panel.length.setValue(15)
    window.evaluate_feature(True)
    wait_ready(window)
    assert window.history.document.features[0]["length"] == 15
    window.undo()
    assert window.history.document == original
    window.redo()
    assert window.history.document.features[0]["length"] == 15


def test_new_part_numeric_sketch_pad_and_instruction(window):
    window.new_part(); wait_ready(window)
    assert window.history.snapshot["metrics"] is None
    window.tree.setCurrentItem(window.items[("plane","XY")])
    window.start_sketch()
    window.set_sketch_tool("rectangle")
    assert "first corner" in window.statusBar().currentMessage()
    window.panel.width_input.setValue(20); window.panel.height_input.setValue(10)
    window.panel.numeric_apply()
    assert len(window.panel.sketch["entities"]) == 1
    window.panel.undo()
    assert not window.panel.sketch["entities"]
    window.panel.redo()
    window.finish_sketch(); wait_ready(window)
    sketch=window.history.document.sketches[0]
    window.tree.setCurrentItem(window.items[("sketch",sketch["id"])])
    window.start_feature("Pad")
    assert window.panel.sketch.currentData() == sketch["id"]
    window.evaluate_feature(True); wait_ready(window)
    assert window.history.snapshot["metrics"]["volume"] == pytest.approx(2000)
    window.undo()
    assert window.history.snapshot["metrics"] is None


def test_planar_face_support_and_cylindrical_rejection(window):
    window.start_sketch()
    cylindrical=next(f for f in window.history.snapshot["faces"] if not f["planar"])
    window.viewport.select(Selection(window.viewport.generation,"face",cylindrical["index"]))
    assert window.panel is None and window.state == "AwaitSupport"
    top=next(f for f in window.history.snapshot["faces"] if f["planar"] and f["role"] == 2)
    window.viewport.select(Selection(window.viewport.generation,"face",top["index"]))
    assert isinstance(window.panel,SketchPanel)
    assert window.panel.sketch["support"] == {"feature":top["feature"],"role":2}


def test_failed_update_keeps_document_and_cancel_invalidates_job(window):
    original=window.history.document.clone()
    pocket=original.features[1]
    window.start_feature("Pocket",pocket["id"])
    window.panel.reverse.setChecked(True)
    window.evaluate_feature(True); wait_ready(window)
    assert window.history.document == original
    assert window.panel.error.text()
    window.panel.reverse.setChecked(False)
    window.evaluate_feature(True)
    window.cancel_command()
    QTest.qWait(1000)
    assert window.history.document == original and window.panel is None


def click_sketch(window, point):
    from watcad.cadview import to_world
    screen=window.viewport.qt_position(to_world(window.viewport.sketch_frame,[point])[0])
    QTest.mouseClick(window.viewport,Qt.MouseButton.LeftButton,pos=QPoint(round(screen[0]),round(screen[1])))


def test_mouse_sketch_tools_and_handle_edit(window):
    from watcad.cadview import to_world
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    window.new_part(); wait_ready(window)
    window.tree.setCurrentItem(window.items[("plane","XY")]); window.start_sketch()
    window.set_sketch_tool("rectangle")
    click_sketch(window,[-10,-5]); click_sketch(window,[10,5])
    window.set_sketch_tool("circle")
    click_sketch(window,[-30,0]); click_sketch(window,[-27,0])
    window.set_sketch_tool("profile")
    for point in ([-60,-5],[-50,-5],[-55,5]):
        click_sketch(window,point)
    QTest.keyClick(window.viewport,Qt.Key.Key_Return)
    assert [e["kind"] for e in window.panel.sketch["entities"]] == ["rectangle","circle","profile"]
    window.set_sketch_tool("axis")
    click_sketch(window,[-10,-20]); click_sketch(window,[10,-20])
    assert window.panel.sketch["axis"] == [[-10,-20],[10,-20]]
    original=deepcopy(window.panel.sketch)
    window.set_sketch_tool("Select")
    start=window.viewport.qt_position(to_world(window.viewport.sketch_frame,[[10,5]])[0])
    end=window.viewport.qt_position(to_world(window.viewport.sketch_frame,[[20,10]])[0])
    for kind,position,button,buttons in ((QEvent.Type.MouseButtonPress,start,Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton),
                                       (QEvent.Type.MouseMove,end,Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton),
                                       (QEvent.Type.MouseButtonRelease,end,Qt.MouseButton.LeftButton,Qt.MouseButton.NoButton)):
        QApplication.sendEvent(window.viewport,QMouseEvent(kind,QPointF(*position),QPointF(*position),button,buttons,Qt.KeyboardModifier.NoModifier))
    assert window.panel.sketch["entities"][0]["points"][2] == [20,10]
    window.panel.undo()
    assert window.panel.sketch == original
    if os.environ.get("WATCAD_GUI_ARTIFACTS"):
        path=Path(os.environ["WATCAD_GUI_ARTIFACTS"])
        window.grab().save(str(path/"sketcher.png"))
        window.panel.grab().save(str(path/"sketch-definition.png"))
    window.cancel_command()
    assert not window.history.document.sketches


def test_shaft_and_groove_from_gui(window):
    import math
    window.new_part(); wait_ready(window)
    for kind,x,y,width,height in (("Shaft",0,0,10,5),("Groove",4,4,2,2)):
        window.tree.setCurrentItem(window.items[("plane","ZX")]); window.start_sketch()
        window.set_sketch_tool("rectangle")
        panel=window.panel
        panel.h.setValue(x); panel.v.setValue(y)
        panel.width_input.setValue(width); panel.height_input.setValue(height)
        panel.numeric_apply()
        window.finish_sketch(); wait_ready(window)
        sketch=window.history.document.sketches[-1]
        window.start_feature(kind)
        window.tree.setCurrentItem(window.items[("sketch",sketch["id"])])
        window.panel.axis.setCurrentIndex(window.panel.axis.findData("H"))
        window.evaluate_feature(True); wait_ready(window)
        assert window.panel is None, window.statusBar().currentMessage()
    assert window.history.snapshot["metrics"]["volume"] == pytest.approx(232*math.pi,rel=1e-6)
    if os.environ.get("WATCAD_GUI_ARTIFACTS"):
        window.viewport.set_view("iso")
        window.grab().save(str(Path(os.environ["WATCAD_GUI_ARTIFACTS"])/"shaft-groove.png"))


def test_feature_flyout_opens_toward_model(window):
    button=window.findChild(QToolButton,"FeaturePalette")
    menu=button.menu()
    menu.popup(button.mapToGlobal(QPoint(0,0)))
    QTest.qWait(50)
    assert menu.isVisible()
    assert menu.pos().x() < button.mapToGlobal(QPoint(0,0)).x()
    assert [action.text() for action in menu.actions()] == ["Pad","Pocket","Shaft","Groove"]
    menu.hide()


def test_escape_cancels_feature_or_active_sketch_tool(window):
    original = window.history.document.clone()
    window.start_feature("Pad", original.features[0]["id"])
    QTest.keyClick(window.panel, Qt.Key.Key_Escape)
    assert window.panel is None and window.history.document == original
    window.tree.setCurrentItem(window.items[("plane", "XY")])
    window.start_sketch()
    window.set_sketch_tool("rectangle")
    click_sketch(window,[0,0])
    QTest.keyClick(window.panel, Qt.Key.Key_Escape)
    assert isinstance(window.panel,SketchPanel) and window.panel.tool.currentData() == "Select"
    assert not window.pending and window.history.document == original
    window.panel.cancel_requested.emit()
    assert window.panel is None
