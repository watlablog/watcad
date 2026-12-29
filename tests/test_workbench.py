"""Actual Mac desktop integration for the CAD workbench."""

from copy import deepcopy
import os
from pathlib import Path
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEvent, QPoint, QSize, Qt
from PySide6.QtGui import QHelpEvent, QPainter
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QToolButton, QToolTip

from watcad.document import PartDocument, rectangle
from watcad.panels import FeaturePanel
from watcad.sketchui import SketchEditor
from watcad import sketch as sk
from gui_helpers import activate_window, sample_window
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
    window = sample_window()
    window.show()
    wait_ready(window)
    yield window
    window.close()
    app.processEvents()


def test_english_sample_tree_and_transparent_overlay(window):
    insert = next(action.menu() for action in window.menuBar().actions() if action.text() == "Insert")
    assert insert.actions() == [window.body_action, window.group_action]
    tools = window.part_toolbar.actions()
    assert len(tools) == 11 and tools[0] == window.sketch_action
    assert tools[5].isSeparator()
    assert [window.part_toolbar.widgetForAction(t) for t in tools[6:]] == [
        palette.opener for palette in window.geometry_palettes]
    assert [p.opener.toolTip() for p in window.geometry_palettes] == [
        "Plane", "Circle", "Projection", "Extrude", "Join"]
    assert tools[3] is window.pattern_action and tools[3].toolTip() == "Circular Pattern"
    assert not tools[3].icon().isNull()
    assert window.part_toolbar.widgetForAction(tools[4]) is window.boolean_palette.opener
    assert window.boolean_palette.opener.toolTip() == "Add"
    assert window.part_toolbar.widgetForAction(tools[2]) is window.dressup_palette.opener
    assert window.dressup_palette.opener.toolTip() == "Edge Fillet"
    opener = window.part_toolbar.widgetForAction(tools[1])
    assert opener is window.feature_palette.opener
    assert opener.toolTip() == opener.accessibleName() == "Pad"
    assert opener.icon().cacheKey() == window.feature_actions[0].icon().cacheKey()
    assert not opener.icon().isNull() and opener.iconSize() == QSize(26, 26)
    assert not window.feature_palette.isVisible()
    modes = window.mode_combo
    assert [modes.itemText(i) for i in range(modes.count())] == ["All", "Face", "Edge", "Point"]
    assert modes.currentData() == window.viewport.mode == "all"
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
    # F3 is a window shortcut. After the viewer tests macOS may still be
    # activating this window even though the modeling worker has finished.
    activate_window(window, window.viewport)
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
        assert not window.feature_palette.opener.isEnabled()
        window.tree.setCurrentItem(window.items[("plane","XY")])
    assert isinstance(window.panel,SketchEditor)
    assert not window.part_toolbar.isVisible() and window.sketch_toolbar.isVisible()
    assert window.viewport.sketch_frame["o"] == [0,0,0]
    assert window.workbench.text().strip() == "Sketcher"
    original=window.history.document.clone()
    window.cancel_command()
    assert window.panel is None and window.history.document == original
    assert window.feature_palette.opener.isVisible() and window.feature_palette.opener.isEnabled()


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
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("point"))
    window.new_part(); wait_ready(window)
    assert window.mode_combo.currentData() == window.viewport.mode == "point"
    assert window.history.snapshot["metrics"] is None
    window.tree.setCurrentItem(window.items[("plane","XY")])
    window.start_sketch()
    window.set_sketch_tool("rectangle")
    assert "first corner" in window.statusBar().currentMessage()
    numeric_rectangle(window,[0,0],20,10)
    assert len(window.panel.sketch["entities"]) == 4
    window.panel.undo()
    assert not window.panel.sketch["entities"]
    window.panel.redo()
    window.finish_sketch(); wait_ready(window)
    sketch=window.history.document.sketches[0]
    assert window.selected_key == ("sketch", sketch["id"])
    QTest.mouseClick(open_palette(window)[0], Qt.MouseButton.LeftButton)
    assert window.panel.sketch.currentData() == sketch["id"]
    window.evaluate_feature(True); wait_ready(window)
    assert window.history.snapshot["metrics"]["volume"] == pytest.approx(2000)
    window.undo()
    assert window.history.snapshot["metrics"] is None
    window.redo()
    assert window.history.snapshot["metrics"]["volume"] == pytest.approx(2000)


def test_planar_face_support_and_cylindrical_rejection(window):
    window.start_sketch()
    cylindrical=next(f for f in window.history.snapshot["faces"] if not f["planar"])
    window.viewport.select(Selection(window.viewport.generation,"face",cylindrical["index"]))
    assert window.panel is None and window.state == "AwaitSupport"
    top=next(f for f in window.history.snapshot["faces"] if f["planar"] and f["role"] == 2)
    window.viewport.select(Selection(window.viewport.generation,"face",top["index"]))
    assert isinstance(window.panel,SketchEditor)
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


def click_sketch(window, point, modifier=Qt.KeyboardModifier.NoModifier):
    from watcad.cadview import to_world
    screen=window.viewport.qt_position(to_world(window.viewport.sketch_frame,[point])[0])
    QTest.mouseClick(window.viewport,Qt.MouseButton.LeftButton,modifier,pos=QPoint(round(screen[0]),round(screen[1])))
    wait_sketch(window)


def wait_sketch(window):
    deadline=time.monotonic()+12
    while (isinstance(window.panel,SketchEditor) and (window.panel.solving or window.panel.constraint_panel.pending)
           and time.monotonic()<deadline):
        QTest.qWait(20)
    assert not window.panel.solving and not window.panel.constraint_panel.pending, window.statusBar().currentMessage()
    QApplication.processEvents()


def numeric_rectangle(window,origin,width,height):
    click_sketch(window,origin)
    window.panel.numeric()
    overlay=window.panel.input
    overlay.fields["Width (mm)"].setValue(width)
    overlay.fields["Height (mm)"].setValue(height)
    overlay.accept()
    wait_sketch(window)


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
    assert [e["kind"] for e in window.panel.sketch["entities"]] == ["line"]*4+["circle"]+["line"]*2
    window.set_sketch_tool("axis")
    click_sketch(window,[-10,-20]); click_sketch(window,[10,-20])
    assert window.panel.sketch["entities"][-1]["construction"]
    original=deepcopy(window.panel.sketch)
    window.set_sketch_tool("Select")
    start=window.viewport.qt_position(to_world(window.viewport.sketch_frame,[[10,5]])[0])
    end=window.viewport.qt_position(to_world(window.viewport.sketch_frame,[[20,10]])[0])
    for kind,position,button,buttons in ((QEvent.Type.MouseButtonPress,start,Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton),
                                       (QEvent.Type.MouseMove,end,Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton),
                                       (QEvent.Type.MouseButtonRelease,end,Qt.MouseButton.LeftButton,Qt.MouseButton.NoButton)):
        QApplication.sendEvent(window.viewport,QMouseEvent(kind,QPointF(*position),QPointF(*position),button,buttons,Qt.KeyboardModifier.NoModifier))
    wait_sketch(window)
    top_right=sk.materialize(window.panel.sketch)[1]["points"][1]
    assert np.allclose(top_right,[20,10],atol=1e-6)
    window.panel.undo()
    assert window.panel.sketch == original
    if os.environ.get("WATCAD_GUI_ARTIFACTS"):
        path=Path(os.environ["WATCAD_GUI_ARTIFACTS"])
        window.grab().save(str(path/"sketcher.png"))
    window.cancel_command()
    assert not window.history.document.sketches


def test_shaft_and_groove_from_gui(window):
    import math
    window.new_part(); wait_ready(window)
    for kind,x,y,width,height in (("Shaft",0,0,10,5),("Groove",4,4,2,2)):
        window.tree.setCurrentItem(window.items[("plane","ZX")]); window.start_sketch()
        window.set_sketch_tool("rectangle")
        numeric_rectangle(window,[x,y],width,height)
        window.finish_sketch(); wait_ready(window)
        sketch=window.history.document.sketches[-1]
        QTest.mouseClick(next(b for b in open_palette(window) if b.toolTip() == kind), Qt.MouseButton.LeftButton)
        window.tree.setCurrentItem(window.items[("sketch",sketch["id"])])
        window.panel.axis.setCurrentIndex(window.panel.axis.findData("H"))
        window.evaluate_feature(True); wait_ready(window)
        assert window.panel is None, window.statusBar().currentMessage()
    assert window.history.snapshot["metrics"]["volume"] == pytest.approx(232*math.pi,rel=1e-6)
    if os.environ.get("WATCAD_GUI_ARTIFACTS"):
        window.viewport.set_view("iso")
        window.grab().save(str(Path(os.environ["WATCAD_GUI_ARTIFACTS"])/"shaft-groove.png"))


def expand_palette(palette):
    opener = palette.opener
    QTest.mouseClick(opener, Qt.MouseButton.LeftButton, pos=QPoint(4, opener.height() - 4))
    QApplication.processEvents()
    assert palette.isVisible() and QApplication.activePopupWidget() is palette
    assert opener.isChecked()


def open_palette(window):
    palette = window.feature_palette
    expand_palette(palette)
    row = palette.layout()
    assert row.count() == 1 + len(window.feature_actions)
    assert row.itemAt(0).widget() is palette.current_button
    assert palette.current_button.toolTip() == palette.opener.toolTip()
    buttons = [row.itemAt(i).widget() for i in range(1, row.count())]
    assert [b.defaultAction() for b in buttons] == window.feature_actions
    return buttons


def capture_palette(window, name):
    if not (directory := os.environ.get("WATCAD_GUI_ARTIFACTS")):
        return
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    # The popup and tooltip are separate native windows.
    image = window.grab()
    with QPainter(image) as painter:
        for widget in [window.feature_palette] + [
            w for w in QApplication.topLevelWidgets() if w.windowType() == Qt.WindowType.ToolTip
        ]:
            if widget.isVisible():
                painter.drawPixmap(window.mapFromGlobal(widget.mapToGlobal(QPoint())), widget.grab())
    assert image.save(str(path / f"{name}.png"))


def test_feature_flyout_opens_toward_model(window):
    palette = window.feature_palette
    buttons = open_palette(window)
    assert palette.geometry().left() < palette.opener.mapToGlobal(QPoint()).x()
    assert palette.geometry().contains(palette.opener.mapToGlobal(palette.opener.rect().center()))
    assert palette.opener.screen().availableGeometry().contains(palette.geometry())
    row = [palette.current_button, *buttons]
    assert [b.toolTip() for b in row] == ["Pad", "Pad", "Pocket", "Shaft", "Groove"]
    assert row[0].defaultAction() is row[1].defaultAction()
    assert all(b.isVisible() and not b.icon().isNull() and b.iconSize() == QSize(26, 26)
               and b.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly for b in row)
    assert all(a.y() == b.y() and a.geometry().right() < b.x() for a, b in zip(row, row[1:]))
    capture_palette(window, "features")
    pocket = buttons[1]
    pos = pocket.rect().center()
    QTest.mouseMove(palette.windowHandle(), pocket.mapTo(palette, pos))
    QTest.qWait(60)
    QApplication.sendEvent(pocket, QHelpEvent(QEvent.Type.ToolTip, pos, pocket.mapToGlobal(pos)))
    QTest.qWait(50)
    assert QToolTip.isVisible() and QToolTip.text() == "Pocket"
    capture_palette(window, "features-hover")
    assert pocket.underMouse()
    QTest.keyClick(palette, Qt.Key.Key_Escape)
    assert not palette.isVisible() and not palette.opener.isChecked()


def test_palette_dismissal_preserves_selection_and_work_object(window):
    window.body_action.trigger()
    owner = window.active_body_id
    key = ("sketch", window.history.document.sketches[0]["id"])
    window.tree.setCurrentItem(window.items[key])
    QApplication.processEvents()
    palette = window.feature_palette
    for dismiss in ("escape", "outside"):
        open_palette(window)
        if dismiss == "escape":
            QTest.keyClick(palette, Qt.Key.Key_Escape)
        else:
            pos = window.viewport.mapToGlobal(window.viewport.rect().center())
            QTest.mouseClick(window.windowHandle(), Qt.MouseButton.LeftButton, pos=window.mapFromGlobal(pos))
        QApplication.processEvents()
        assert not palette.isVisible() and not palette.opener.isChecked(), dismiss
        assert window.selected_key == key and window.active_body_id == owner, dismiss
        assert window.panel is None
    open_palette(window)
    window._set_busy(True)
    assert not palette.isVisible() and not palette.opener.isEnabled()
    window._set_busy(False)
    assert palette.opener.isEnabled()


def test_palette_starts_each_feature_once_and_remembers_last_pick(window):
    palette = window.feature_palette
    opener = palette.opener
    signals = [QSignalSpy(action.triggered) for action in window.feature_actions]

    def activate(button, index):
        kind = window.feature_actions[index].text()
        counts = [spy.count() for spy in signals]
        counts[index] += 1
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        assert [spy.count() for spy in signals] == counts
        assert not palette.isVisible()
        assert not opener.isChecked() and opener.isEnabled()
        assert all(action.isEnabled() == (i == index) for i, action in enumerate(window.feature_actions))
        assert opener.property("activeTool")
        assert opener.toolTip() == opener.accessibleName() == kind
        assert opener.icon().cacheKey() == window.feature_actions[index].icon().cacheKey()
        assert isinstance(window.panel, FeaturePanel) and window.panel.feature["kind"] == kind
        assert window.panel.sketch.currentData() is None
        QTest.mouseClick(opener, Qt.MouseButton.LeftButton)
        assert window.state == "Idle" and window.panel is None
        assert opener.isEnabled() and not opener.property("activeTool")
        assert opener.toolTip() == kind

    activate(opener, 0)
    for index in (1, 2, 3, 0):
        counts = [spy.count() for spy in signals]
        buttons = open_palette(window)
        assert [spy.count() for spy in signals] == counts and window.panel is None
        activate(buttons[index], index)
        activate(opener, index)
        buttons = open_palette(window)
        assert [b.toolTip() for b in buttons] == ["Pad", "Pocket", "Shaft", "Groove"]
        assert palette.current_button.defaultAction() is buttons[index].defaultAction()
        activate(palette.current_button, index)


def test_last_feature_survives_document_and_workbench_changes(window):
    QTest.mouseClick(open_palette(window)[1], Qt.MouseButton.LeftButton)
    assert window.panel.feature["kind"] == "Pocket"
    capture_palette(window, "active-pocket")
    window.cancel_command()
    window.new_part()
    wait_ready(window)
    window._open_sketch({"plane": "XY"})
    assert window.sketch_tools.palettes["Geometry"].opener.toolTip() == "Line"
    window.cancel_command()
    open_palette(window)
    assert window.feature_palette.current_button.toolTip() == "Pocket"
    capture_palette(window, "features-pocket")
    QTest.keyClick(window.feature_palette, Qt.Key.Key_Escape)
    assert window.feature_palette.opener.toolTip() == "Pocket"
    window.open_sample()
    wait_ready(window)
    window.start_feature("Pad", window.history.document.features[0]["id"])
    assert window.feature_palette.opener.toolTip() == "Pad"
    window.feature_palette.opener.click()
    assert window.state == "Idle" and window.panel is None
    assert window.feature_palette.opener.toolTip() == "Pocket"


def test_escape_cancels_feature_or_active_sketch_tool(window):
    original = window.history.document.clone()
    window.start_feature("Pad", original.features[0]["id"])
    QTest.keyClick(window.viewport if isinstance(window.panel, SketchEditor) else window.panel, Qt.Key.Key_Escape)
    assert window.panel is None and window.history.document == original
    window.tree.setCurrentItem(window.items[("plane", "XY")])
    window.start_sketch()
    window.set_sketch_tool("rectangle")
    click_sketch(window,[0,0])
    QTest.keyClick(window.viewport if isinstance(window.panel, SketchEditor) else window.panel, Qt.Key.Key_Escape)
    assert isinstance(window.panel,SketchEditor) and window.panel.tool == "Select"
    assert not window.panel.pending and window.history.document == original
    window.cancel_command()
    assert window.panel is None


def empty_sketch(window):
    window.new_part(); wait_ready(window)
    window.tree.setCurrentItem(window.items[("plane","XY")]); window.start_sketch()
    return window.panel


def test_canvas_dimensions_no_definition_window_and_atomic_failure(window):
    from PySide6.QtWidgets import QDialog
    editor=empty_sketch(window)
    assert not any(isinstance(widget,QDialog) and widget.isVisible() for widget in QApplication.topLevelWidgets())
    window.set_sketch_tool("rectangle")
    numeric_rectangle(window,[0,0],20,10)
    assert editor.session.result.dof==0
    dimension=next(c for c in editor.sketch["constraints"] if c["kind"] == "length")
    QTest.qWait(50)
    rect=next(rect for rect,identifier in editor.label_hits if identifier==dimension["id"])
    QTest.mouseDClick(window.viewport,Qt.MouseButton.LeftButton,pos=rect.center().toPoint())
    assert editor.input is not None
    assert not editor.input.isWindow()
    next(iter(editor.input.fields.values())).setValue(35)
    editor.input.accept(); wait_sketch(window)
    assert np.linalg.norm(np.subtract(*sk.materialize(editor.sketch)[0]["points"])) == pytest.approx(35)
    original=deepcopy(editor.sketch)
    line=editor.sketch["entities"][0]
    editor.selection[:]=[("p",line["p1"]),("p",line["p2"])]
    window.set_sketch_tool("dimension")
    assert editor.dimensions.preview["reference"]
    editor.numeric()
    assert editor.input is None
    click_sketch(window,[18,-12])
    wait_sketch(window)
    assert editor.sketch["constraints"][-1]["reference"]
    assert editor.tool == "Select"
    editor.undo()
    assert editor.sketch == original
    # A genuinely invalid driving edit must still roll back.
    editor.edit_dimension(dimension["id"])
    next(iter(editor.input.fields.values())).setValue(-1)
    editor.input.accept()
    assert editor.sketch == original
    assert "positive" in window.statusBar().currentMessage().lower()
    editor.undo()
    assert np.linalg.norm(np.subtract(*sk.materialize(editor.sketch)[0]["points"])) == pytest.approx(20)
    editor.redo()
    assert np.linalg.norm(np.subtract(*sk.materialize(editor.sketch)[0]["points"])) == pytest.approx(35)
    if os.environ.get("WATCAD_GUI_ARTIFACTS"):
        editor.escape(); window.grab().save(str(Path(os.environ["WATCAD_GUI_ARTIFACTS"])/"dimensions.png"))


def toggle_relation(window, kind):
    if window.panel.tool != "constraints":
        window.set_sketch_tool("constraints")
    wait_sketch(window)
    panel = window.panel.constraint_panel
    assert panel.checks[kind].isEnabled()
    panel.checks[kind].click()
    wait_sketch(window)
    assert panel.ok.isEnabled()
    QTest.keyClick(window.viewport, Qt.Key.Key_Return)
    assert window.panel.tool == "Select"


def test_mouse_multiselection_parallel_and_tool_first_symmetry(window):
    editor=empty_sketch(window); editor.auto=False
    window.set_sketch_tool("line", repeat=True)
    for a,b in (([-20,10],[-5,10]),([5,20],[20,23])):
        click_sketch(window,a); click_sketch(window,b)
    window.set_sketch_tool("Select")
    click_sketch(window,[-12,10])
    from watcad.cadview import to_world
    p=window.viewport.qt_position(to_world(window.viewport.sketch_frame,[[12,21.4]])[0])
    QTest.mouseClick(window.viewport,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.ShiftModifier,
                     QPoint(round(p[0]),round(p[1])))
    assert len(editor.selection)==2
    toggle_relation(window, "parallel")
    a,b=sk.materialize(editor.sketch)
    assert abs(sk._cross(sk._unit(a),sk._unit(b)))<1e-6
    editor.escape()
    window.set_sketch_tool("point", repeat=True)
    click_sketch(window,[-10,-10]); click_sketch(window,[12,-12])
    window.set_sketch_tool("constraints")
    click_sketch(window,[-10,-10])
    click_sketch(window,[12,-12],Qt.KeyboardModifier.ControlModifier)
    click_sketch(window,[0,8],Qt.KeyboardModifier.MetaModifier)
    assert editor.constraint_panel.refs[-1] == sk.V_AXIS
    toggle_relation(window, "symmetry")
    pts=[sk.position(editor.sketch,("p",e["point"])) for e in editor.sketch["entities"] if e["kind"] == "point"]
    assert np.allclose(pts[0]*[-1,1],pts[1],atol=1e-6)


def test_mouse_circle_trim_open_exit_and_cancel_pending_solve(window):
    editor=empty_sketch(window)
    window.set_sketch_tool("circle")
    click_sketch(window,[0,0]); click_sketch(window,[10,0])
    window.set_sketch_tool("axis")
    click_sketch(window,[-20,0]); click_sketch(window,[20,0])
    window.set_sketch_tool("trim")
    editor.pointer("hover",0,10,False)
    assert editor.preview is not None
    click_sketch(window,[0,10])
    assert editor.sketch["entities"][0]["kind"]=="arc"
    editor.undo(); assert editor.sketch["entities"][0]["kind"]=="circle"
    editor.redo(); assert editor.sketch["entities"][0]["kind"]=="arc"
    window.finish_sketch(); wait_ready(window)
    assert window.panel is None
    sketch=window.history.document.sketches[0]
    window.tree.setCurrentItem(window.items[("sketch",sketch["id"])])
    window.start_feature("Pad"); window.evaluate_feature(True)
    assert "gaps" in window.statusBar().currentMessage()
    window.cancel_command()
    window._open_sketch(None,sketch["id"])
    original=window.history.document.clone()
    candidate=deepcopy(window.panel.sketch)
    sk.add_circle(candidate,[30,0],3)
    window.panel.apply(candidate)
    window.cancel_command(); QTest.qWait(100)
    assert window.panel is None and window.history.document==original


def test_numeric_coordinates_fix_unfix_and_reenter(window):
    editor=empty_sketch(window)
    window.set_sketch_tool("circle")
    QTest.keyClick(window.viewport,Qt.Key.Key_N)
    assert editor.input is not None
    editor.input.fields["X (mm)"].setValue(10)
    editor.input.fields["Y (mm)"].setValue(15)
    editor.input.accept()
    QTest.keyClick(window.viewport,Qt.Key.Key_N)
    editor.input.fields["Diameter (mm)"].setValue(8)
    editor.input.accept(); wait_sketch(window)
    assert editor.session.result.dof==0
    geometry=sk.materialize(editor.sketch)[0]
    assert np.allclose(geometry["center"],[10,15]) and geometry["radius"]==4
    snapshot=deepcopy(editor.sketch)
    window.set_sketch_tool("circle")
    QTest.keyClick(window.viewport,Qt.Key.Key_N)
    assert editor.input is not None
    QTest.keyClick(next(iter(editor.input.fields.values())),Qt.Key.Key_Escape)
    assert editor.input is None and editor.sketch==snapshot
    window.finish_sketch(); wait_ready(window)
    identifier=window.history.document.sketches[0]["id"]
    window._open_sketch(None,identifier)
    assert window.panel.sketch==snapshot
    editor=window.panel; editor.selection[:]=[("c",c["id"]) for c in editor.sketch["constraints"]]
    editor.delete(); wait_sketch(window)
    assert editor.session.result.dof==3
    ref=("e",editor.sketch["entities"][0]["id"])
    editor.selection[:]=[ref]; toggle_relation(window, "fix")
    assert editor.session.result.dof==0
    editor.selection[:]=[ref]; toggle_relation(window, "fix")
    assert editor.session.result.dof==3


def test_arc_mouse_connection_and_keyboard_numeric_validation(window):
    editor=empty_sketch(window)
    window.set_sketch_tool("arc")
    for xy in ([0,0],[10,0],[0,10]):
        click_sketch(window,xy)
    assert editor.sketch["entities"][0]["kind"]=="arc"
    window.set_sketch_tool("line")
    click_sketch(window,[0,10]); click_sketch(window,[10,0])
    assert len(sk.closed_profiles(editor.sketch))==2
    window.set_sketch_tool("rectangle")
    click_sketch(window,[20,20])
    QTest.keyClick(window.viewport,Qt.Key.Key_N)
    width=editor.input.fields["Width (mm)"]
    width.setFocus(); width.selectAll(); QTest.keyClicks(width,"12")
    QTest.keyClick(width,Qt.Key.Key_Tab)
    height=editor.input.fields["Height (mm)"]
    height.selectAll(); QTest.keyClicks(height,"8")
    QTest.keyClick(height,Qt.Key.Key_Return)
    wait_sketch(window)
    rectangle=sk.materialize(editor.sketch)[-4:]
    assert np.linalg.norm(np.subtract(*rectangle[0]["points"]))==pytest.approx(12)
    assert np.linalg.norm(np.subtract(*rectangle[1]["points"]))==pytest.approx(8)
    window.set_sketch_tool("rectangle"); click_sketch(window,[40,40])
    QTest.keyClick(window.viewport,Qt.Key.Key_N)
    editor.input.fields["Width (mm)"].setValue(-5)
    before=deepcopy(editor.sketch); editor.input.accept()
    assert editor.sketch==before and "positive" in window.statusBar().currentMessage()


def cursor(editor, xy):
    return QPoint(*map(round, editor.screen(xy)))


def move_sketch(editor, xy, pressed=False):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    p = QPointF(*editor.screen(xy))
    buttons = Qt.MouseButton.LeftButton if pressed else Qt.MouseButton.NoButton
    QApplication.sendEvent(editor.view, QMouseEvent(QEvent.Type.MouseMove, p, p,
                           Qt.MouseButton.NoButton, buttons, Qt.KeyboardModifier.NoModifier))
    QApplication.processEvents()


def test_live_rectangle_press_drag_click_and_cache(window):
    editor = empty_sketch(window)
    palette = window.sketch_tools.palettes["Geometry"]

    def choose_rectangle():
        expand_palette(palette)
        QTest.mouseClick(palette.buttons["rectangle"], Qt.MouseButton.LeftButton)
        assert palette.opener.property("activeTool") and editor.tool == "rectangle"

    choose_rectangle()
    view = window.viewport
    start, end = [-30, -20], [15, 10]
    before = editor.annotations.grab().toImage()
    cache = editor.annotations.background.cacheKey()
    QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=cursor(editor, start))
    assert editor.pending == [start] and not editor.sketch["entities"]
    anchored = editor.annotations.grab().toImage()
    assert anchored != before
    move_sketch(editor, end, pressed=True)
    assert editor.hover == end and editor.annotations.grab().toImage() != anchored
    assert editor.annotations.background.cacheKey() == cache
    if os.environ.get("WATCAD_GUI_ARTIFACTS"):
        window.grab().save(str(Path(os.environ["WATCAD_GUI_ARTIFACTS"])/"live-rectangle.png"))
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=cursor(editor, end))
    assert editor.provisional or len(editor.sketch["entities"]) == 4
    wait_sketch(window)
    assert editor.tool == "Select" and len(editor.selection) == 4
    assert sk.materialize(editor.sketch)[1]["points"][1] == end
    choose_rectangle()
    click_sketch(window, [30, 10])
    move_sketch(editor, [50, 30])
    assert editor.hover == [50, 30] and editor.pending == [[30, 10]]
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert not editor.pending and editor.tool == "Select" and len(editor.sketch["entities"]) == 4


def test_live_repeat_flyout_and_shift_bypass(window):
    editor = empty_sketch(window)
    palette = window.sketch_tools.palettes["Geometry"]
    expand_palette(palette)
    QTest.mouseClick(palette.buttons["point"], Qt.MouseButton.LeftButton)
    QTest.mouseDClick(palette.buttons["point"], Qt.MouseButton.LeftButton)
    assert editor.tool == "point" and editor.repeat and palette.opener.property("repeat")
    # macOS queues Enter/Leave when the native popup disappears. Deliver
    # those events before simulating the next move over the sketch origin.
    QApplication.processEvents()
    move_sketch(editor, [.4, .3])
    assert editor.pick.kind == "origin" and editor.hover == [0, 0]
    QTest.keyPress(editor.view, Qt.Key.Key_Shift)
    assert not editor.pick.kind and editor.hover == pytest.approx([.4, .3])
    QTest.keyRelease(editor.view, Qt.Key.Key_Shift)
    assert editor.pick.kind == "origin"
    for pos in ([5, 5], [10, 10]):
        click_sketch(window, pos)
        assert editor.repeat and editor.tool == "point"
    QTest.keyClick(editor.view, Qt.Key.Key_Escape)
    assert editor.tool == "Select" and not palette.opener.property("activeTool")
    assert len(editor.sketch["entities"]) == 2


def test_live_fast_profile_clicks_and_exit_during_solve(window):
    editor = empty_sketch(window)
    editor.set_tool("profile")
    for xy in ([-30,-20], [30,-20], [30,20], [-30,20], [-30,-20]):
        for stage in ("press", "release"):
            editor.pointer(stage, *xy, False)
    assert editor.solving and editor.queue
    window.finish_sketch()
    deadline = time.monotonic() + 15
    while window.panel and time.monotonic() < deadline:
        QTest.qWait(20)
    assert window.panel is None, window.statusBar().currentMessage()
    sketch = window.history.document.sketches[0]
    assert len(sketch["entities"]) == 4 and len(sk.closed_profiles(sketch)) == 4
    assert window.selected_key == ("sketch", sketch["id"])
    window.start_feature("Pad")
    window.evaluate_feature(True)
    wait_ready(window)
    assert window.history.snapshot["metrics"]["volume"] == pytest.approx(24000)


def test_live_dimension_placement_selection_and_settings(window):
    editor = empty_sketch(window)
    editor.set_tool("line")
    click_sketch(window, [-20, -5])
    click_sketch(window, [20, 15])
    editor.set_tool("dimension")
    assert editor.dimensions.active and editor.input is None
    # Centering the label on the V axis must not start an angle dimension.
    move_sketch(editor, [0, -23])
    assert editor.dimensions.preview["kind"] == "length"
    assert not editor.sketch["constraints"]
    click_sketch(window, [0, -23])
    c = editor.sketch["constraints"][-1]
    assert c["kind"] == "length" and c["label"] == pytest.approx([0, -23], abs=.2)
    assert editor.tool == "Select" and not editor.dimensions.active
    actions = {a.data(): a for a in window.sketch_tools.settings.actions() if a.isCheckable()}
    actions["show_constraints"].setChecked(False)
    editor.annotations.grab()
    assert editor.label_hits
    actions["show_dimensions"].setChecked(False)
    editor.annotations.grab()
    assert editor.label_hits == []
    actions["show_dimensions"].setChecked(True)
    window.set_sketch_tool("dimension")
    click_sketch(window, [-20, -5])
    click_sketch(window, [20, 15])
    move_sketch(editor, [0, 28])
    assert editor.dimensions.preview["kind"] == "dx"
    move_sketch(editor, [-28, 5])
    assert editor.dimensions.preview["kind"] == "dy"
    move_sketch(editor, [-1, 2])
    assert editor.dimensions.preview["kind"] == "distance"
    QTest.keyClick(editor.view, Qt.Key.Key_Escape)
    assert not editor.dimensions.active and len(editor.sketch["constraints"]) == 1


def test_live_trim_and_camera_alignment(window):
    editor = empty_sketch(window)
    editor.set_tool("circle")
    click_sketch(window, [0, 0])
    click_sketch(window, [25, 0])
    editor.set_tool("axis")
    click_sketch(window, [-40, 0])
    click_sketch(window, [40, 0])
    editor.set_tool("trim")
    view = window.viewport
    view.fit()
    view.zoom(.2)
    view.pan(45, -18)
    QApplication.processEvents()
    editor.update_transform()
    assert view.plane_coordinates(*editor.screen([0,25])) == pytest.approx((0,25))
    move_sketch(editor, [0,25])
    assert editor.preview["kind"] == "arc" and len(editor.cuts) == 2
    if os.environ.get("WATCAD_GUI_ARTIFACTS"):
        window.grab().save(str(Path(os.environ["WATCAD_GUI_ARTIFACTS"])/"live-trim.png"))
    click_sketch(window, [0,25])
    assert editor.tool == "Select" and editor.sketch["entities"][0]["kind"] == "arc"
    assert not editor.cuts and editor.preview is None
    editor.undo()
    assert editor.sketch["entities"][0]["kind"] == "circle"


def test_live_typed_width_respects_preview_quadrant_and_dimension_drag(window):
    editor = empty_sketch(window)
    editor.set_tool("rectangle")
    click_sketch(window, [10, 10])
    move_sketch(editor, [-25, -10])
    QTest.keyClick(editor.view, Qt.Key.Key_4)
    fields = editor.input.fields
    width = fields["Width (mm)"]
    QTest.keyClicks(width, "0")
    QTest.keyClick(width, Qt.Key.Key_Tab)
    height = fields["Height (mm)"]
    assert height.value() == 20
    QTest.keyClick(height, Qt.Key.Key_Return)
    wait_sketch(window)
    assert sk.materialize(editor.sketch)[1]["points"][1] == pytest.approx([-30, -10])
    editor.annotations.grab()
    length = next(c for c in editor.sketch["constraints"] if c.get("value") == 40)
    rect = next(rect for rect, cid in editor.label_hits if cid == length["id"])
    dest = [-30, 36]
    QTest.mousePress(editor.view, Qt.MouseButton.LeftButton, pos=rect.center().toPoint())
    move_sketch(editor, dest, pressed=True)
    QTest.mouseRelease(editor.view, Qt.MouseButton.LeftButton, pos=cursor(editor, dest))
    changed = next(c for c in editor.sketch["constraints"] if c["id"] == length["id"])
    assert changed["label"] == pytest.approx(dest, abs=.2)
    editor.undo()
    assert all("label" not in c for c in editor.sketch["constraints"])
    editor.redo()
    assert changed in editor.sketch["constraints"]


def test_live_profile_escape_keeps_submitted_segments(window):
    editor = empty_sketch(window)
    editor.set_tool("profile")
    for xy in ([0,0], [40,0], [40,20]):
        for stage in ("press", "release"):
            editor.pointer(stage, *xy, False)
    editor.pointer("hover", 0, 20, False)
    editor.escape()
    wait_sketch(window)
    assert editor.tool == "Select" and not editor.pending
    assert len(editor.sketch["entities"]) == 2
    assert len(editor.session.undo_stack) == 2
    editor.undo()
    assert len(editor.sketch["entities"]) == 1


def test_feature_direction_prefix_tree_esc_and_undo(window):
    original = window.history.document.clone()
    pocket = original.features[1]
    window.start_feature("Pocket", pocket["id"])
    panel = window.panel
    panel.more.click()
    panel.normal.click()
    wait_ready(window)
    assert panel.target == "direction" and window.visible_snapshot is window.reference_snapshot
    assert window.reference_snapshot["metrics"]["volume"] == pytest.approx(60000)
    window.tree.setCurrentItem(window.items[("plane", "YZ")])
    assert panel.sketch.currentData() == pocket["sketch_id"] and panel.target == "direction"
    assert "parallel" in window.statusBar().currentMessage()
    window.tree.setCurrentItem(window.items[("plane", "XY")])
    assert panel.reference() == {"kind": "plane", "plane": "XY"}
    assert panel.target == "" and window.visible_snapshot is window.history.snapshot
    panel.set_target("direction")
    panel.preview.click()
    wait_ready(window)
    assert window.preview_active and not panel.target
    panel.set_target("direction")
    assert not window.preview_active
    edge = next(e for e in window.reference_snapshot["edge_refs"] if e and abs(np.diff(e["points"], axis=0)[0, 2]) > 9)
    ref = {"kind": "edge", "faces": edge["faces"]}
    window.choose_reference(ref)
    panel.ok.click()
    wait_ready(window)
    assert window.history.document.features[1]["direction_ref"] == ref
    window.undo()
    assert window.history.document == original
    window.redo()
    window.start_feature("Pocket", pocket["id"])
    wait_ready(window)
    panel = window.panel
    assert panel.reference() == ref and panel.more.isChecked() and panel.ok.isEnabled()
    panel.set_target("direction")
    QTest.keyClick(panel, Qt.Key.Key_Escape)
    assert not panel.target and panel.reference() == ref
    QTest.keyClick(panel, Qt.Key.Key_Escape)
    assert window.panel is None


def test_feature_global_axis_create_and_reopen(window):
    empty_sketch(window)
    window.set_sketch_tool("rectangle")
    numeric_rectangle(window, [5, 5], 10, 5)
    window.finish_sketch()
    wait_ready(window)
    window.start_feature("Shaft")
    panel = window.panel
    assert panel.target == "axis" and not panel.ok.isEnabled()
    panel.angle.setValue(90)
    panel.axis.showPopup()
    QApplication.processEvents()
    action = next(a for a in panel.axis.menu.actions() if a.text() == "X Axis")
    assert action.isEnabled()
    action.trigger()
    panel.axis.menu.hide()
    ref = {"kind": "global", "axis": "X"}
    assert panel.reference() == ref
    panel.ok.click()
    wait_ready(window)
    assert window.panel is None
    feature = window.history.document.features[0]
    assert feature["axis_ref"] == ref
    window.start_feature("Shaft", feature["id"])
    assert window.panel.reference() == ref and window.panel.angle.value() == 90
    window.panel.set_reference(None)
    assert not window.panel.preview.isEnabled()
    window.cancel_command()
    assert feature["axis_ref"] == ref


def test_navigation_preserves_sketch_and_respects_left_button_owner(window):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent

    editor = empty_sketch(window)
    editor.set_tool("rectangle")
    view = window.viewport
    start = QPoint(*map(round, editor.screen([-15, -10])))
    end = QPoint(*map(round, editor.screen([20, 12])))
    left, middle = Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton
    QTest.mousePress(view, left, pos=start)
    QTest.mousePress(view, middle, pos=start)
    QTest.mouseRelease(view, middle, pos=start)
    assert view._left_start is not None and not view.navigating
    QTest.mouseRelease(view, left, pos=start)
    pending = deepcopy(editor.pending)
    assert pending and not editor.sketch["entities"]
    QTest.mousePress(view, middle, pos=end)
    assert view.navigation.mode == "pan" and editor.pick is None
    assert window.statusBar().currentMessage().startswith("Pan")
    pos = QPointF(end + QPoint(23, 16))
    QApplication.sendEvent(view, QMouseEvent(QEvent.Type.MouseMove, pos, pos, Qt.MouseButton.NoButton,
                                             middle, Qt.KeyboardModifier.NoModifier))
    QTest.mouseRelease(view, middle, pos=pos.toPoint())
    assert not view.navigating and editor.pending == pending and not editor.sketch["entities"]
    assert np.allclose(editor.raw, view.plane_coordinates(pos.x(), pos.y()))
    assert view.cursor().shape() == Qt.CursorShape.CrossCursor
    assert "opposite corner" in window.statusBar().currentMessage()
    QTest.mousePress(view, middle, pos=end)
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert not view.navigating and editor.pending == pending
    QTest.mouseRelease(view, middle, pos=end)
    assert view.navigation.isHidden()
    QTest.mouseClick(view, left, pos=end)
    wait_sketch(window)
    assert len(editor.sketch["entities"]) == 4


def test_temporary_hint_restores_current_prompt_and_never_clears_new_error(window):
    bar = window.statusBar()
    original = bar.currentMessage()
    window.hint(window.tree, "Pick a face")
    window.hint(window.viewport, "Pan")
    window.hint(window.tree, None)
    assert bar.currentMessage() == "Pan"
    window.hint(window.viewport, None)
    assert bar.currentMessage() == original
    window.hint(window.tree, "Pick a face")
    bar.showMessage("The feature could not be built.")
    window.hint(window.tree, None)
    assert bar.currentMessage() == "The feature could not be built."


def test_support_pick_keeps_face_mode_and_filters_unrelated_rows(window):
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("edge"))
    window.start_sketch()
    assert window.mode_combo.currentData() == window.viewport.mode == "face"
    item = window.items[("feature", window.history.document.features[0]["id"])]
    window.tree.setCurrentItem(item)
    window._edit_item(item)
    assert window.tree.currentItem() is None and window.panel is None
    assert window.state == "AwaitSupport" and window.selected_key is None
    window.escape()
    assert window.mode_combo.currentData() == window.viewport.mode == "edge"
    window.tree.setCurrentItem(window.items[("plane", "YZ")])
    assert window.viewport.overlays
    window.escape()
    assert not window.viewport.overlays and not window.selected_support


@pytest.mark.parametrize("start,end,area", [
    ([42, 52], [61, 66], 19 * 8),  # Overhangs one side of the 100 x 60 plate.
    ([95, 54], [106, 64], 5 * 6),  # Straddles the corner without touching a hole.
])
def test_pocket_rectangle_across_plate_edge(window, monkeypatch, start, end, area):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent

    view = window.viewport
    initial = window.history.snapshot["metrics"]["volume"]
    view.set_view("top")
    top = QPoint(*map(round, view.qt_position([50, 30, 10])))
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=top)
    window.start_sketch()
    window.set_sketch_tool("rectangle")
    click_sketch(window, start)
    click_sketch(window, end)
    window.finish_sketch()
    wait_ready(window)
    sid = window.history.document.sketches[-1]["id"]
    assert window.selected_key == ("sketch", sid)

    # Hiding a modeless panel can synchronously send events to the viewport.
    hide = FeaturePanel.hide
    results = []

    def hide_with_move(panel):
        pos = QPointF(top)
        none = Qt.MouseButton.NoButton
        move = QMouseEvent(QEvent.Type.MouseMove, pos, pos, none, none, Qt.KeyboardModifier.NoModifier)
        try:
            results.append(window.sketch_display.eventFilter(view, move))
        except AttributeError as exc:
            results.append(str(exc))
        hide(panel)

    monkeypatch.setattr(FeaturePanel, "hide", hide_with_move)
    QTest.mouseClick(open_palette(window)[1], Qt.MouseButton.LeftButton)
    assert window.panel.sketch.currentData() == sid
    window.panel.length.setValue(4)
    window.panel.preview.click()
    wait_ready(window)
    assert window.preview_active, window.statusBar().currentMessage()
    assert window.visible_snapshot["metrics"]["volume"] == pytest.approx(initial - area * 4)
    window.panel.ok.click()
    wait_ready(window)
    assert window.state == "Idle" and window.panel is None
    assert window.history.snapshot["metrics"]["volume"] == pytest.approx(initial - area * 4)
    window.start_feature("Pocket", window.history.document.features[-1]["id"])
    window.panel.first.type.setCurrentText("Through All")
    window.panel.preview.click()
    wait_ready(window)
    assert window.visible_snapshot["metrics"]["volume"] == pytest.approx(initial - area * 10)
    window.panel.cancel.click()
    wait_ready(window)
    assert window.history.snapshot["metrics"]["volume"] == pytest.approx(initial - area * 4)
    assert results == [False, False]
    window.undo()
    assert window.history.snapshot["metrics"]["volume"] == pytest.approx(initial)
    window.redo()
    assert window.history.snapshot["metrics"]["volume"] == pytest.approx(initial - area * 4)
