"""Sketch command dispatch with hidden Qt buttons, no viewport or solver process."""

from collections import deque
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEvent, QObject, QPointF, Qt
from PySide6.QtGui import QAction, QMouseEvent
from PySide6.QtWidgets import QApplication, QPushButton, QToolBar

from watcad import sketch as sk
from watcad.constraintchoices import choices
from watcad.constraintpanel import ConstraintPanel
from watcad.dimensions import DimensionController
from watcad.sketchrefs import SketchReferences
from watcad.sketchtools import GEOMETRY, SketchTools
from watcad.sketchui import SketchEditor


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["sketch-tool-toggle"])


@pytest.fixture
def editor(app, monkeypatch):
    bar = QToolBar()
    bar.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    # Use the real editor's tool, transient state and local history. Replace
    # only the window, overlays and external processes.
    ed = SketchEditor.__new__(SketchEditor)
    QObject.__init__(ed)
    ed.window = SimpleNamespace(panel=ed, viewport=Mock(), sketch_toolbar=bar, busy=False,
                                _action=lambda title, *a, **kw: QAction(title, bar),
                                set_sketch_tool=ed.set_tool, finish_sketch=Mock(), cancel_command=Mock())
    ed.view = ed.window.viewport
    ed.session = sk.SketchSession({"entities": []})
    saved = deepcopy(ed.sketch)
    sk.add_line(saved, [1, 2], [5, 6], auto=False)
    ed.session.commit(saved)
    ed.tool, ed.repeat, ed.input = "Select", False, None
    ed.construction = ed.closed = ed.solving = False
    ed.queue = deque()
    ed.picker = Mock()
    ed.dimensions = DimensionController(ed)
    ed.clear_guides()
    tools = ed.window.sketch_tools = SketchTools(ed.window)
    tools.radius_action = QAction(bar)
    ed.draw = lambda sketch=None: tools.sync(ed)
    ed.constraint_panel = Mock()
    ed.constraint_panel.refresh.side_effect = ed.draw
    ed.annotations = ed.feedback = Mock()
    monkeypatch.setattr("watcad.sketchui.NumericInput", Mock())
    ed.draw()
    yield ed
    assert not bar.isVisible()
    assert ed.sketch == saved and len(ed.session.undo_stack) == 1
    ed.window.cancel_command.assert_not_called()
    bar.deleteLater()


def double_click(button):
    button.click()
    center = QPointF(button.rect().center())
    left = Qt.MouseButton.LeftButton
    for kind, down in ((QEvent.Type.MouseButtonDblClick, left),
                       (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
        event = QMouseEvent(kind, center, center, left, down, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(button, event)


@pytest.mark.parametrize("tool", GEOMETRY)
def test_geometry_icon_and_fixed_entry_stop_active_tool(editor, tool):
    palette = editor.window.sketch_tools.palettes["Geometry"]
    palette.buttons[tool].click()
    assert editor.tool == tool and not editor.repeat
    editor.pending = [[8, 10]]
    palette.opener.click()
    assert editor.tool == "Select" and not editor.pending
    assert not palette.opener.property("activeTool")
    assert palette.current_button.defaultAction().data() == tool
    double_click(palette.opener)
    assert editor.tool == tool and editor.repeat and palette.opener.property("repeat")
    palette.buttons[tool].click()
    assert editor.tool == "Select" and not editor.repeat
    assert not palette.opener.property("repeat")
    palette.opener.click()
    palette.current_button.click()
    assert editor.tool == "Select"


@pytest.mark.parametrize("tool", ["dimension", "constraints", "trim"])
def test_direct_tool_stops_after_single_or_double_click(editor, tool):
    button = getattr(editor.window.sketch_tools, tool)
    for activate in (lambda b: b.click(), double_click):
        activate(button)
        assert editor.tool == tool and button.property("activeTool")
        assert editor.repeat == (activate is double_click)
        assert button.property("repeat") == editor.repeat
        if tool == "dimension":
            editor.dimensions.preview = {"kind": "length"}
        button.click()
        assert editor.tool == "Select" and not editor.repeat
        assert not button.property("repeat")
        assert not editor.dimensions.active and not button.property("activeTool")
    if tool == "constraints":
        assert editor.constraint_panel.close_preview.call_count == 2


@pytest.fixture
def constraints(editor):
    # Keep the real constraint panel under a hidden parent. Evaluate the
    # small sketch synchronously in place of starting a solver process.
    editor.view = editor.window.sketch_toolbar
    editor.projection = SimpleNamespace(edge_on=False)
    editor.relations = SketchReferences(editor)
    editor.worker = Mock()
    editor.worker.check_relations.side_effect = (
        lambda sketch, refs, wanted, done: done(choices(sketch, refs, wanted), None))
    editor.constraint_panel = ConstraintPanel(editor)
    return editor.constraint_panel


@pytest.mark.parametrize("repeat", [False, True])
def test_constraint_commit_resets_targets_and_preview(editor, constraints, repeat):
    button = editor.window.sketch_tools.constraints
    refs = [sk.ORIGIN, ("p", editor.sketch["entities"][0]["p1"])]
    editor.selection.extend(refs)
    if repeat:
        double_click(button)
    else:
        button.click()
    assert constraints.refs == refs
    assert ("Repeat" in editor.prompt()) == repeat
    constraints.checks["coincident"].click()
    assert constraints.ok.isEnabled()
    constraints.ok.click()
    assert not editor.selection and constraints.preview is None
    assert editor.sketch["constraints"][0]["kind"] == "coincident"
    assert editor.repeat == repeat and button.property("repeat") == repeat
    if repeat:
        assert editor.tool == "constraints" and not constraints.isHidden()
        assert not constraints.refs and not constraints.ok.isEnabled()
        assert not any(check.isChecked() or check.isEnabled() for check in constraints.checks.values())
        # Re-select the points and remove the relation in a separate transaction.
        editor.selection.extend(refs)
        constraints.refresh()
        assert constraints.checks["coincident"].isChecked()
        constraints.checks["coincident"].click()
        constraints.accept()
        assert not editor.sketch["constraints"] and editor.repeat
        editor.undo()
        assert editor.sketch["constraints"][0]["kind"] == "coincident"
    assert editor.tool == "Select" and constraints.isHidden() and not editor.repeat
    editor.undo()


@pytest.mark.parametrize("stop", ["icon", "escape", "cancel", "switch"])
def test_exit_repeated_constraints_discards_only_pending_changes(editor, constraints, stop):
    tools = editor.window.sketch_tools
    double_click(tools.constraints)
    line = ("e", editor.sketch["entities"][0]["id"])
    editor.selection.append(line)
    constraints.refresh()
    constraints.checks["horizontal"].click()
    constraints.accept()
    editor.selection.append(line)
    constraints.refresh()
    constraints.checks["horizontal"].click()
    assert constraints.ok.isEnabled() and not constraints.preview.sketch["constraints"]
    if stop == "icon":
        tools.constraints.click()
    elif stop == "escape":
        editor.escape()
    elif stop == "cancel":
        next(b for b in constraints.findChildren(QPushButton) if b.text() == "Cancel").click()
    else:
        tools.trim.click()
    assert editor.tool == ("trim" if stop == "switch" else "Select")
    assert not editor.selection and not editor.repeat and not tools.constraints.property("repeat")
    assert constraints.isHidden() and constraints.preview is None
    assert editor.sketch["constraints"][0]["kind"] == "horizontal"
    editor.undo()


def test_numeric_icon_only_closes_input_and_drawing_icon_stops_both(editor):
    tools = editor.window.sketch_tools
    palette = tools.palettes["Geometry"]
    palette.buttons["rectangle"].click()
    editor.pending = [[2, 3]]
    double_click(tools.numeric)
    assert editor.input is not None and tools.numeric.property("activeTool")
    tools.numeric.click()
    assert editor.input is None and not tools.numeric.property("activeTool")
    assert editor.tool == "rectangle" and editor.pending == [[2, 3]]
    tools.numeric.click()
    palette.opener.click()
    assert editor.input is None and editor.tool == "Select" and not editor.pending


def test_stop_during_solve_waits_for_pending_segment(editor):
    palette = editor.window.sketch_tools.palettes["Geometry"]
    double_click(palette.buttons["profile"])
    editor.solving = True
    palette.opener.click()
    assert editor.tool == "profile" and editor.queue
    editor.solving = False
    editor.drain()
    assert editor.tool == "Select" and not editor.repeat


def test_double_click_on_active_popup_does_not_reach_canvas(editor, monkeypatch):
    palette = editor.window.sketch_tools.palettes["Geometry"]
    button = palette.buttons["rectangle"]
    button.click()
    monkeypatch.setattr(palette, "isVisible", lambda: True)
    left = Qt.MouseButton.LeftButton
    pos = QPointF(20, 20)
    release = QMouseEvent(QEvent.Type.MouseButtonRelease, pos, pos, left, Qt.MouseButton.NoButton,
                          Qt.KeyboardModifier.NoModifier)
    press = QMouseEvent(QEvent.Type.MouseButtonPress, pos, pos, left, left, Qt.KeyboardModifier.NoModifier)
    button.setDown(True)
    assert not palette.eventFilter(button, release)
    button.click()
    assert editor.tool == "Select"
    assert palette.eventFilter(editor.view, press)
    assert palette.eventFilter(editor.view, release)
    assert editor.tool == "rectangle" and editor.repeat
