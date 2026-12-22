"""Actual assembly command workflows in a desktop ViewerWindow."""

import time

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gui_helpers import assert_ok_visible, sample_window
from watcad.assembly import IDENTITY
from watcad.assemblyrefs import make_target
from watcad.productlinks import Reference


def wait_ready(w):
    deadline = time.monotonic() + 30
    while (w.busy or w.history is None) and time.monotonic() < deadline:
        QTest.qWait(20)
    assert w.history and not w.busy, w.statusBar().currentMessage()
    QApplication.processEvents()


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["watcad-test"])


@pytest.fixture
def product(app):
    w = sample_window()
    w.show()
    try:
        wait_ready(w)
        ref = Reference.capture(w.history)
        w.new_product()
        ws = w.active_product
        ws.paste(ref)
        ws.paste(ref)
        wait_ready(w)
        assert not ws.errors, ws.errors
        assert w.assembly.toolbar.isVisible() and w.assembly.update_button.isVisible()
        yield ws
    finally:
        w.assembly.cancel()
        w.close()
        app.processEvents()


def select_plane(ws, node, plane="XY"):
    item = ws.items["plane", (node, (), plane)]
    ws.tree.scrollToItem(item)
    QTest.mouseClick(ws.tree.viewport(), Qt.LeftButton, pos=ws.tree.visualItemRect(item).center())


def test_repeated_part_fix_offset_update_edit_and_cancel(product):
    ws = product
    w, controls = ws.window, ws.window.assembly
    a, b = [n["id"] for n in ws.history.document.nodes]
    ws.tree.select([("node", a)])
    controls.palette.opener.click()
    lock, = ws.history.document.constraints
    assert lock["kind"] == "Fix" and lock["targets"][0]["node"] == a
    controls.toolbar.widgetForAction(controls.actions["Offset"]).click()
    panel = controls.panel
    assert panel.isVisible() and not w.can_switch()
    select_plane(ws, a)
    select_plane(ws, b)
    panel.value.setValue(30)
    assert_ok_visible(panel)
    QTest.keyClick(panel, Qt.Key_Return)
    assert not controls.busy and ws.history.document.pending
    assert ws.history.document.node(b)["pose"] == IDENTITY
    controls.update_button.click()
    wait_ready(w)
    assert not ws.errors and not ws.history.document.pending
    assert abs(ws.history.document.node(b)["pose"][2]) == pytest.approx(30)
    constraint = ws.history.document.constraints[-1]
    w.viewport.fit()
    layer = ws.constraint_layer
    layer.grab()
    center = layer.labels[constraint["id"]].center().toPoint()
    QTest.mouseDClick(w.viewport, Qt.LeftButton, pos=center)
    panel = controls.panel
    assert panel.isVisible() and panel.value.value() == 30
    panel.value.setValue(20)
    QTest.keyClick(panel, Qt.Key_Escape)
    assert not controls.busy and not ws.history.document.pending
    assert ws.history.document.constraints[-1]["value"] == 30


def test_manipulate_occurrence_by_drag_and_numbers(product):
    ws = product
    w, controls = ws.window, ws.window.assembly
    a, b = [n["id"] for n in ws.history.document.nodes]
    ws.tree.select([("node", b)])
    controls.actions["Manipulation"].trigger()
    panel = controls.panel
    panel.mode.setCurrentIndex(panel.mode.findData("x"))
    panel.values[0].setValue(110)
    assert ws.scene_doc.node(b)["pose"][0] == 110
    assert ws.history.document.node(b)["pose"] == IDENTITY
    assert_ok_visible(panel)
    panel.ok.click()
    w.viewport.fit()
    QApplication.processEvents()
    assert ws.history.document.node(b)["pose"][0] == 110
    controls.actions["Manipulation"].trigger()
    panel = controls.panel
    panel.mode.setCurrentIndex(panel.mode.findData("xy"))
    point = QPoint(*map(round, w.viewport.qt_position((155, 26, 10))))
    hit = ws.scene.hit(w.viewport, point.x(), point.y())
    assert hit and hit["node"] == b
    QTest.mousePress(w.viewport, Qt.LeftButton, pos=point)
    QTest.mouseMove(w.viewport, point + QPoint(30, 0))
    QTest.mouseRelease(w.viewport, Qt.LeftButton, pos=point + QPoint(50, 0))
    assert ws.scene_doc.node(a)["pose"] == IDENTITY
    assert ws.scene_doc.node(b)["pose"] != ws.history.document.node(b)["pose"]
    panel.reject()
    assert ws.scene_doc == ws.history.document
    w.undo()
    assert ws.history.document.node(b)["pose"] == IDENTITY


def test_fix_by_solid_click_then_stack_plates_with_hole_alignment(product):
    ws = product
    w, controls = ws.window, ws.window.assembly
    point = QPoint(*map(round, w.viewport.qt_position((44, 23, 10))))
    ws.set_selection([])
    controls.actions["Fix"].trigger()
    assert controls.busy
    QTest.mouseClick(w.viewport, Qt.LeftButton, pos=point)
    lock, = ws.history.document.constraints
    a = lock["targets"][0]["node"]
    b = next(n["id"] for n in ws.history.document.nodes if n["id"] != a)
    snap = ws.parts[a, ()][1]
    upper = make_target(a, [], snap, "edge", 16)
    lower = make_target(b, [], snap, "edge", 12)
    ws.set_selection([upper, lower])
    controls.actions["Coincidence"].trigger()
    panel = controls.panel
    for field in panel.modes:
        assert field.findData("center") >= 0 and field.findData("axis") >= 0
        field.setCurrentIndex(field.findData("axis"))
    assert_ok_visible(panel)
    panel.ok.click()
    controls.actions["Contact"].trigger()
    controls.pick(make_target(a, [], snap, "face", 5))
    controls.pick(make_target(b, [], snap, "face", 4))
    assert not controls.panel.orientation.isEnabled()
    assert not controls.panel.mode.isEnabled()
    assert controls.panel.ok.isEnabled(), (controls.panel.targets, controls.panel.error.text())
    assert_ok_visible(controls.panel)
    controls.panel.ok.click()
    assert ws.history.document.node(b)["pose"] == IDENTITY
    controls.update_button.click()
    wait_ready(w)
    assert not ws.errors and not ws.history.document.pending
    assert ws.history.document.node(a)["pose"] == IDENTITY
    assert ws.history.document.node(b)["pose"][:3] == pytest.approx([0, 0, 10], abs=1.e-6)
    layer = ws.constraint_layer
    layer.grab()
    contact, points, _, _ = layer.records[-1]
    assert contact["kind"] == "Contact" and len(points) == 1
    center = layer.labels[contact["id"]].center()
    ws.tree.select([("constraint", contact["id"])])
    layer.grab()
    assert len(layer.records[-1][1]) == 2
    assert layer.labels[contact["id"]].center() == center
