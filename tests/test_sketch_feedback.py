"""Non-committing Sketcher feedback in a live Qt/VTK window."""

from copy import deepcopy
import os
from pathlib import Path
import time

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad import sketch as sk
from watcad.ui import ViewerWindow


def wait_for(predicate):
    deadline = time.monotonic() + 15
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(15)
    assert predicate()
    QApplication.processEvents()


@pytest.fixture(scope="module")
def window():
    app = QApplication.instance() or QApplication(["watcad-sketch-feedback"])
    win = ViewerWindow()
    win.confirm_discard = lambda: True
    win.show()
    wait_for(lambda: not win.busy and win.history)
    win.new_part()
    wait_for(lambda: not win.busy)
    yield win
    win.close()
    app.processEvents()


@pytest.fixture
def editor(window):
    window._open_sketch({"plane": "XY"})
    yield window.panel
    window.cancel_command()


def capture(editor, name):
    if output := os.environ.get("WATCAD_GUI_ARTIFACTS"):
        path = Path(output)
        path.mkdir(parents=True, exist_ok=True)
        assert editor.window.grab().save(str(path / f"sketch-{name}.png"))


def click(editor, xy, modifier=Qt.KeyboardModifier.NoModifier):
    QTest.mouseClick(editor.view, Qt.MouseButton.LeftButton, modifier, pos=QPoint(*map(round, editor.screen(xy))))
    wait_for(lambda: not editor.solving)


def test_inference_closure_and_pan_resume(editor):
    editor.set_tool("profile")
    editor.pointer("hover", -36, -20, False)
    assert editor.window.selection_label.text() == "X -36.00   Y -20.00"
    click(editor, [-36, -20])
    click(editor, [36, -20])
    click(editor, [36, 20])
    editor.annotations.grab()
    key = editor.annotations.background.cacheKey()
    editor.pointer("hover", -34, 20.2, False)
    assert editor.pick.kind == "horizontal" and "Horizontal" in editor.prompt()
    capture(editor, "inference")
    assert editor.annotations.background.cacheKey() == key
    click(editor, [-36, 20])
    editor.pointer("hover", -36, -20, False)
    assert editor.closing_profile and "close the profile" in editor.prompt()
    capture(editor, "closure")
    before = deepcopy(editor.sketch)
    pending = deepcopy(editor.pending)
    pos = QPoint(*map(round, editor.screen([5, 6])))
    QTest.mousePress(editor.view, Qt.MouseButton.MiddleButton, pos=pos)
    assert editor.view.navigating and not editor.pick and not editor.closing_profile
    target = pos + QPoint(18, 12)
    QTest.mouseMove(editor.view, target)
    QTest.mouseRelease(editor.view, Qt.MouseButton.MiddleButton, pos=target)
    assert not editor.view.navigating and editor.view.cursor().shape() == Qt.CursorShape.CrossCursor
    assert editor.raw == pytest.approx(editor.view.plane_coordinates(target.x(), target.y()))
    assert editor.sketch == before and editor.pending == pending
    click(editor, [-36, -20])
    assert len(sk.closed_profiles(editor.sketch)) == 4


def test_constraint_types_preserve_valid_references(editor):
    editor.set_tool("point", repeat=True)
    click(editor, [-30, 10])
    click(editor, [28, 12])
    editor.set_tool("constraints")
    panel = editor.constraint_panel
    click(editor, [-30, 10])
    first = editor.selection.copy()
    before = deepcopy(editor.sketch)
    editor.pointer("hover", 0, 8, False)
    assert editor.preselection == sk.V_AXIS
    assert editor.view.cursor().shape() == Qt.CursorShape.PointingHandCursor
    click(editor, [0, 8], Qt.KeyboardModifier.ControlModifier)
    click(editor, [8, 0], Qt.KeyboardModifier.MetaModifier)
    assert not panel.checks["symmetry"].isEnabled()
    assert editor.sketch == before
    click(editor, [8, 0], Qt.KeyboardModifier.MetaModifier)
    assert editor.selection == [*first, sk.V_AXIS]
    click(editor, [28, 12], Qt.KeyboardModifier.ControlModifier)
    assert not panel.checks["symmetry"].isEnabled()
    click(editor, [0, 8], Qt.KeyboardModifier.MetaModifier)
    click(editor, [0, 8], Qt.KeyboardModifier.ControlModifier)
    wait_for(lambda: not panel.pending)
    assert panel.checks["symmetry"].isEnabled()
    panel.checks["symmetry"].click()
    wait_for(lambda: not panel.pending)
    panel.ok.click()
    assert editor.sketch["constraints"][-1]["kind"] == "symmetry"


def test_dimension_hover_numeric_and_label_cursor(editor):
    editor.set_tool("line", repeat=True)
    editor.auto = False
    for xy in ([-35, -17], [30, -17], [-26, 19], [36, 19]):
        click(editor, xy)
    before = deepcopy(editor.sketch)
    editor.set_tool("dimension")
    click(editor, [-5, -17])
    dim = editor.dimensions
    assert dim.preview["kind"] == "length" and dim.candidate is None
    editor.pointer("hover", 12, 19, False)
    assert dim.candidate["kind"] == "distance" and dim.candidate["value"] == pytest.approx(36)
    assert len(editor.selection) == 1 and editor.sketch == before
    capture(editor, "dimension")
    editor.pointer("hover", 12, 22, False)
    assert not dim.candidate and dim.preview["value"] == pytest.approx(65)
    editor.pointer("hover", 12, 19, False)
    editor.numeric()
    assert not dim.candidate and editor.input.fields["Value (mm)"].value() == pytest.approx(65)
    editor.escape()
    click(editor, [12, 19])
    assert dim.preview["kind"] == "distance" and not dim.candidate and editor.sketch == before
    click(editor, [49, 5])
    editor.annotations.grab()
    rect, _ = editor.label_hits[-1]
    editor.pointer("hover", *editor.view.plane_coordinates(*rect.center().toTuple()), False)
    assert editor.view.cursor().shape() == Qt.CursorShape.SizeAllCursor
    assert "Double-click" in editor.prompt() and not editor.view.toolTip()
    before = deepcopy(editor.sketch)
    QTest.mouseDClick(editor.view, Qt.MouseButton.LeftButton, pos=rect.center().toPoint())
    assert editor.input and "Enter to apply" in editor.prompt()
    assert editor.selection == [("c", editor.label_hits[-1][1])]
    assert editor.input.x() > rect.center().x()
    capture(editor, "numeric")
    editor.escape()
    assert editor.input is None and editor.sketch == before


def test_trim_entire_element_warning_clears_on_partial_trim(editor):
    editor.set_tool("circle", repeat=True)
    for center in ([-24, 12], [28, 12]):
        click(editor, center)
        click(editor, [center[0], 28])
    editor.set_tool("axis")
    click(editor, [4, 12])
    click(editor, [52, 12])
    before = deepcopy(editor.sketch)
    editor.set_tool("trim")
    assert editor.view.cursor().shape() == Qt.CursorShape.BitmapCursor
    editor.pointer("hover", -24, 28, False)
    assert editor.trim_warning == "Delete entire element" and editor.preview["kind"] == "circle"
    capture(editor, "trim")
    editor.pointer("hover", 28, 28, False)
    assert not editor.trim_warning and editor.preview["kind"] == "arc"
    editor.escape()
    assert editor.sketch == before and editor.view.cursor().shape() == Qt.CursorShape.ArrowCursor


def test_drag_snap_and_failed_target_preserve_geometry(editor):
    editor.set_tool("line")
    click(editor, [-30, 10])
    click(editor, [15, 10])
    editor.set_tool("Select")
    editor.pointer("press", 15, 10, False)
    editor.pointer("move", .2, .2, True)
    assert editor.drag_pick.kind == "origin" and "Origin" in editor.prompt()
    editor.shift_changed(True)
    assert not editor.drag_pick.kind
    editor.escape()
    editor.set_tool("constraints")
    click(editor, [15, 10])
    wait_for(lambda: not editor.constraint_panel.pending)
    editor.constraint_panel.checks["fix"].click()
    wait_for(lambda: not editor.constraint_panel.pending)
    editor.constraint_panel.ok.click()
    assert editor.sketch["constraints"][-1]["kind"] == "fix"
    before = deepcopy(editor.sketch)
    editor.pointer("press", 15, 10, False)
    editor.pointer("move", 6, 5, True)
    wait_for(lambda: bool(editor.hover_error))
    assert editor.view.cursor().shape() == Qt.CursorShape.ForbiddenCursor
    editor.pointer("release", 6, 5, True)
    wait_for(lambda: not editor.solving)
    assert editor.sketch == before and not editor.drag_pick


def test_leave_clears_candidate_and_interrupted_drag_rolls_back(editor):
    editor.set_tool("line", repeat=True)
    for xy in ([-20, -15], [20, -15], [-20, 15], [20, 15]):
        click(editor, xy)
    editor.set_tool("dimension")
    click(editor, [5, -15])
    selected = editor.selection.copy()
    editor.pointer("hover", 0, 15, False)
    assert editor.dimensions.candidate
    QApplication.sendEvent(editor.view, QEvent(QEvent.Type.Leave))
    assert editor.hover_hidden and not editor.preselection and not editor.dimensions.candidate
    assert editor.dimensions.active and editor.selection == selected
    editor.escape()
    before = deepcopy(editor.sketch)
    editor.pointer("press", 20, 15, False)
    editor.pointer("move", 30, 15, True)
    wait_for(lambda: editor.worker.running is None)
    assert editor.annotations.current != before
    QApplication.sendEvent(editor.view, QEvent(QEvent.Type.WindowDeactivate))
    assert editor.drag_ref is None and editor.annotations.current == before and editor.sketch == before
