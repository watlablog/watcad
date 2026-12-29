"""Assembly controls with real Qt dialogs, ProductHistory and solver, without VTK."""

from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget

from watcad.assembly import IDENTITY, solve_product
from watcad.assemblyrefs import make_target
from watcad.assemblyui import AssemblyControls
from watcad.document import PartDocument
from watcad.product import CONSTRAINTS, ProductDocument, ProductHistory


def target(node, plane=None):
    return make_target(node, [], {}, "plane" if plane else "node", plane)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["watcad-test"])


@pytest.fixture
def controls(app):
    window = QMainWindow()
    window._set_busy = lambda _busy: None
    window._place_panel = lambda _panel: None
    window.busy = False
    view = QWidget(window)
    view.resize(500, 400)
    view.interactor = view
    view.camera = SimpleNamespace(direction=np.array([0., 0., -1.]), up=[0, 1, 0], parallel_scale=200.)
    view.render_window = SimpleNamespace(GetSize=lambda: (500, 400))
    view._disposed = False
    view.qt_position = lambda pt: (250 + pt[0], 200 - pt[1])
    doc = ProductDocument()
    part = PartDocument(), {"bodies": {}}, IDENTITY
    parts = {(doc.add_node("Part")["id"], ()): part for _ in range(3)}
    ws = window.active_product = SimpleNamespace(
        viewport=view, history=ProductHistory(doc), scene_doc=doc, parts=parts,
        errors={}, warnings={}, selection=[], selected_constraint=None, hint=lambda msg: None)

    def commit(draft):
        ws.history.commit(draft)
        ws.preview(None)
        ws.set_selection([])

    ws.preview = lambda draft: setattr(ws, "scene_doc", draft or ws.history.document)
    ws.set_selection = lambda ts: setattr(ws, "selection", ts)
    ws.commit = commit
    ws.update_product = lambda: commit(solve_product(ws.history.document, ws.parts)[0])
    tools = window.assembly = AssemblyControls(window)
    tools.set_active(True)
    yield tools
    tools.cancel()
    window.close()
    window.deleteLater()
    app.processEvents()


def test_fix_first_stage_offset_edit_cancel_and_update(controls):
    ws = controls.ws
    a, b, c = [n["id"] for n in ws.history.document.nodes]
    controls.actions["Fix"].trigger()
    assert controls.busy and not controls.update_button.isEnabled()
    controls.pick(target("root"))
    assert controls.busy and not ws.history.document.constraints
    controls.pick(target(a, "XY"))
    assert not controls.busy
    lock, = ws.history.document.constraints
    assert lock["targets"] == [target(a)] and lock["locks"] == [IDENTITY]
    ws.set_selection([target(a, "XY"), target(b, "XY")])
    controls.start("Offset")
    panel = controls.panel
    panel.value.setValue(12)
    assert panel.ok.isEnabled(), panel.error.text()
    panel.ok.click()
    assert ws.history.document.pending
    assert not ws.history.document.applied
    assert ws.history.document.node(b)["pose"] == IDENTITY
    mate = ws.history.document.constraints[-1]
    controls.edit(mate["id"])
    controls.panel.fields[1].click()
    controls.pick(target(c, "XY"))
    controls.panel.value.setValue(16)
    controls.panel.reject()
    assert ws.history.document.constraints[-1] == mate
    controls.update_button.click()
    assert not ws.history.document.pending
    assert abs(ws.history.document.node(b)["pose"][2]) == pytest.approx(12)
    controls.edit(mate["id"])
    controls.pick(target(c, "XY"))
    controls.panel.ok.click()
    assert ws.history.document.constraints[-1]["targets"][0] == target(c, "XY")
    assert ws.history.document.pending


@pytest.mark.parametrize("kind", [*CONSTRAINTS, "Manipulation"])
def test_click_active_tool_cancels_and_restores_preview(controls, kind):
    ws = controls.ws
    node = ws.history.document.nodes[0]["id"]
    if kind in controls.palette.buttons:
        controls.palette.buttons[kind].click()
        button = controls.palette.opener
    else:
        button = controls.toolbar.widgetForAction(controls.actions[kind])
        button.click()
    assert controls.kind == kind
    assert button.toolTip() == kind and button.isEnabled() and button.property("activeTool")
    assert not any(action.isEnabled() for key, action in controls.actions.items() if key != kind)
    # Qt delivers a normal click first, then the second press and release.
    pos = QPointF(button.rect().center())
    left = Qt.MouseButton.LeftButton
    for event, buttons in ((QEvent.Type.MouseButtonDblClick, left),
                           (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
        QApplication.sendEvent(button, QMouseEvent(event, pos, pos, left, buttons, Qt.KeyboardModifier.NoModifier))
    assert controls.kind == kind
    if kind == "Manipulation":
        controls.pick(target(node))
        controls.panel.values[0].setValue(7)
        assert ws.scene_doc.node(node)["pose"][0] == 7
    elif kind != "Fix":
        controls.pick(target(node, "XY"))
    button.click()
    assert not controls.busy and controls.panel is None
    assert not button.property("activeTool") and controls.update_button.isEnabled()
    assert not ws.selection and not ws.history.document.constraints
    assert ws.scene_doc.node(node)["pose"] == IDENTITY
    assert controls.palette.opener.toolTip() == "Fix"


def test_reselect_constraint_elements_and_reject_contact_on_datums(controls):
    ws = controls.ws
    a, b, c = [n["id"] for n in ws.history.document.nodes]
    controls.start("Contact")
    controls.pick(target(a, "XY"))
    controls.pick(target(a, "YZ"))
    assert "different components" in controls.panel.error.text()
    controls.pick(target(b, "YZ"))
    assert "finite faces" in controls.panel.error.text() and not controls.panel.ok.isEnabled()
    controls.cancel()
    controls.start("Angle")
    controls.pick(target(a, "XY"))
    controls.pick(target(b, "YZ"))
    controls.panel.mode.setCurrentIndex(2)
    assert not controls.panel.value.isEnabled()
    controls.panel.ok.click()
    assert ws.history.document.constraints[-1]["mode"] == "perpendicular"
    ws.set_selection([target(a), target(b)])
    controls.actions["Fix Together"].trigger()
    controls.pick(target(c))
    controls.pick(target(b))
    controls.panel.ok.click()
    lock = ws.history.document.constraints[-1]
    assert lock["targets"] == [target(a), target(c)]
    assert len(lock["locks"]) == 2
    assert controls.palette.opener.toolTip() == "Fix"
    assert controls.palette.current_button.defaultAction() is controls.actions["Fix"]
    ws.set_selection([target(a)])
    controls.edit(lock["id"])
    controls.pick(target(b))
    assert len(controls.panel.targets) == 3
    controls.palette.opener.click()
    assert not controls.busy and ws.selection == [target(a)]
    assert ws.history.document.constraints[-1]["targets"] == [target(a), target(c)]


def test_manipulation_respects_applied_locks_and_cancel(controls):
    ws = controls.ws
    a, b, _ = [n["id"] for n in ws.history.document.nodes]
    ws.set_selection([target(a)])
    controls.start("Fix")
    controls.update_button.click()
    ws.set_selection([target(a)])
    controls.start("Manipulation")
    panel = controls.panel
    panel.values[0].setValue(7)
    assert not panel.ok.isEnabled()
    assert ws.scene_doc.node(a)["pose"] == IDENTITY
    panel.respect.setChecked(False)
    assert panel.ok.isEnabled() and ws.scene_doc.node(a)["pose"][0] == 7
    assert ws.history.document.node(a)["pose"] == IDENTITY
    panel.reject()
    assert ws.scene_doc.node(a)["pose"] == IDENTITY
    controls.start("Manipulation")
    assert controls.drag("press", 10, 20, target(b))
    assert controls.drag("move", 60, 15)
    assert controls.drag("release", 70, 10)
    assert ws.scene_doc.node(b)["pose"][:3] == pytest.approx([60, 10, 0])
    controls.panel.mode.setCurrentIndex(controls.panel.mode.findData("axis"))
    controls.pick(target(a, "XY"))
    controls.panel.values[0].setValue(90)
    controls.panel.ok.click()
    assert ws.history.document.node(b)["pose"][:3] == pytest.approx([-10, 60, 0])
    assert ws.history.undo()
    assert ws.history.document.node(b)["pose"] == IDENTITY


def test_constraint_symbols_follow_camera_and_visibility(controls):
    ws = controls.ws
    a, b, _ = [n["id"] for n in ws.history.document.nodes]
    ws.set_selection([target(a, "YZ"), target(b, "YZ")])
    controls.start("Offset")
    controls.panel.value.setValue(30)
    controls.panel.ok.click()
    controls.update_button.click()
    mate, = ws.history.document.constraints
    ws.selected_constraint = mate["id"]
    controls.draw(ws, ws.scene_doc)
    layer = ws.constraint_layer
    layer.grab()
    point = layer.labels[mate["id"]].center()
    assert controls.symbol_at(ws, point.x(), point.y()) == mate["id"]
    ws.viewport.qt_position = lambda pt: (150 + pt[0], 200 - pt[1])
    layer.grab()
    assert controls.symbol_at(ws, point.x(), point.y()) is None
    assert controls.symbol_at(ws, point.x()-100, point.y()) == mate["id"]
    mate["visible"] = False
    controls.draw(ws, ws.scene_doc)
    assert not layer.records and not layer.labels
