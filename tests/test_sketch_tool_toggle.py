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
from PySide6.QtWidgets import QApplication, QToolBar

from watcad import sketch as sk
from watcad.dimensions import DimensionController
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
    ed.draw = lambda: tools.sync(ed)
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
        assert editor.repeat == (activate is double_click and tool != "constraints")
        if tool == "dimension":
            editor.dimensions.preview = {"kind": "length"}
        button.click()
        assert editor.tool == "Select" and not editor.repeat
        assert not editor.dimensions.active and not button.property("activeTool")
    if tool == "constraints":
        assert editor.constraint_panel.close_preview.call_count == 2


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
