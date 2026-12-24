"""Measurements through the real workbench, including the isolated modeling process."""

import math
import sys
import time

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gui_helpers import sample_window
from test_file_gui import ready
from test_part_tree import actions, capture, choose, click, context
from watcad.measurement import solid_target


@pytest.fixture
def window(monkeypatch):
    app = QApplication.instance() or QApplication(["watcad-measure"])
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda typ, exc, tb: errors.append(exc))
    w = sample_window()
    w.show()
    ready(w)
    yield w
    if w.measure_command:
        w.measure_command.close()
    w.close()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    assert not errors, errors


def settle(w):
    deadline = time.monotonic()+35
    while w.measure_command and w.measure_command.waiting:
        assert time.monotonic() < deadline
        QTest.qWait(20)
    QTest.qWait(50)


def visibility(w, key, action):
    command = w.measure_command
    menu = context(w, key)
    assert action in actions(menu)
    assert not {"Edit", "Delete", "Define In Work Object"} & actions(menu).keys()
    choose(menu, action)
    assert command is w.measure_command and w.panel is command.panel and w.state == "Measuring"


def test_tree_visibility_keeps_between_slots_and_distance(window):
    w = window
    w.viewport.set_view("top")
    w.start_measure("between")
    cmd = w.measure_command
    first = solid_target(w.visible_snapshot, "edge", 16)
    second = solid_target(w.visible_snapshot, "edge", 17)
    cmd.choose(first)
    # Right-click must not fill the second measurement slot with a datum.
    for action, shown in (("Hide", False), ("Show", True)):
        visibility(w, ("plane", "XY"), action)
        assert bool(w.viewport.datums["XY"].visibility) == shown
        assert cmd.targets == [first, None] and cmd.active == 1
    cmd.choose(second)
    for action, shown in (("Hide", False), ("Show", True)):
        visibility(w, ("body", 0), action)
        settle(w)
        assert (w.viewport.data is not None) == shown
        assert cmd.targets == [first, second]
        assert ("Hidden" in w.panel.fields[0].text()) != shown
        assert cmd.result["distance"] == pytest.approx(40.) and w.panel.ok.isEnabled()
    cmd.arm(1)
    w.viewport.select_at(*w.viewport.qt_position([93., 10., 10.]))
    settle(w)
    assert cmd.targets[0] == first and cmd.targets[1]["kind"] == "edge"
    assert cmd.result["distance"] == pytest.approx(80.)

    # Hold the exact distance reply until the display generation changes.
    w.timer.stop()
    try:
        cmd.arm(1)
        cmd.choose(solid_target(w.visible_snapshot, "face", 5))
        assert cmd.waiting
        request = w.kernel.counter
        visibility(w, ("body", 0), "Hide")
        assert cmd.waiting and w.kernel.counter == request
    finally:
        w.timer.start()
    settle(w)
    assert cmd.result["distance"] == pytest.approx(3.)
    w.panel.cancel.click()
    assert not w.history.dirty and not w.history.undo_stack


def test_tree_visibility_sketch_and_kept_measure_during_item(window):
    w = window
    w.viewport.set_view("top")
    sketch = ("sketch", w.history.document.sketches[1]["id"])
    w.items[sketch].parent().setExpanded(True)
    w.start_measure("item")
    cmd = w.measure_command
    visibility(w, sketch, "Show")
    assert sketch[1] in w.sketch_display.actors
    w.viewport.select_at(*w.viewport.qt_position([13., 10., 10.]))
    assert cmd.targets[0]["kind"] == "sketch"
    assert cmd.layer.guides
    visibility(w, sketch, "Hide")
    assert sketch[1] not in w.sketch_display.actors and not cmd.layer.guides
    assert cmd.targets[0]["kind"] == "sketch" and cmd.result["radius"] == pytest.approx(3.)
    w.panel.keep_box.setChecked(True)
    w.panel.apply.click()
    mid = w.history.document.measures[0]["id"]
    w.viewport.select_at(*w.viewport.qt_position([13., 10., 10.]))
    assert cmd.targets[0]["kind"] == "edge"
    for action, shown in (("Hide", False), ("Show", True)):
        visibility(w, ("measure", mid), action)
        settle(w)
        assert (mid in w.viewport.measure_layer.labels) == shown
        assert cmd.targets[0]["kind"] == "edge" and cmd.result["radius"] == pytest.approx(3.)


def add_second_body(w):
    from watcad.document import evaluate, rectangle
    doc = w.history.draft()
    owner = doc.add_body()["id"]
    sketch = doc.add_sketch({"plane": "XY"}, [rectangle(-30., 10., 10., 10.)], body_id=owner)
    doc.add_feature("Pad", sketch["id"])
    w.history.commit(doc, evaluate(doc))
    w._show_document()
    return owner


def test_inertia_updates_only_shown_without_retargeting(window):
    w = window
    owner = add_second_body(w)
    w.start_measure("inertia")
    cmd = w.measure_command
    w.panel.shown_box.setChecked(True)
    w.panel.density_box.setValue(1750)
    for action, bodies in (("Hide", [0]), ("Show", [0, owner])):
        visibility(w, ("body", owner), action)
        assert cmd.targets == [{"kind": "part"}]
        assert cmd.result["bodies"] == bodies and w.panel.density == 1750
    w.panel.cancel.click()

    # Hiding the first body renumbers every displayed face of the second.
    index = next(i for i, f in enumerate(w.visible_snapshot["faces"]) if f["body_id"] == owner)
    w.part_selection.pick(("face", index))
    original = w.part_selection.capture()
    w.start_measure("item")
    visibility(w, ("body", 0), "Hide")
    w.panel.cancel.click()
    assert w.part_selection.capture() == original
    assert w.visible_snapshot["faces"][w.viewport.selection.index]["body_id"] == owner


def test_saved_measure_can_be_shown_and_hidden_during_model_edit(window):
    w = window
    w.start_measure("item")
    w.measure_command.choose(solid_target(w.visible_snapshot, "edge", 16))
    w.panel.keep_box.setChecked(True)
    w.panel.ok.click()
    mid = w.history.document.measures[0]["id"]
    group = ("measures", None)
    w._edit_item(w.items["feature", w.history.document.features[0]["id"]])
    w.panel.length.setValue(14)
    choose(context(w, group), "Show")
    settle(w)
    assert mid in w.viewport.measure_layer.labels
    choose(context(w, group), "Hide")
    assert mid not in w.viewport.measure_layer.labels
    w.evaluate_feature(True)
    ready(w)
    assert w.state == "Idle" and w.history.document.measure(mid)["hidden"]
    assert w.history.document.features[0]["length"] == 14


def test_preselection_change_mode_keep_drag_hide_edit_delete(window):
    w = window
    w.part_selection.pick(("edge", 16))
    w.part_selection.pick(("edge", 17), toggle=True)
    w.measure_actions["between"].trigger()
    panel, cmd = w.panel, w.measure_command
    assert not w.can_switch() and panel.ok.isEnabled()
    assert cmd.result["distance"] == pytest.approx(40.)
    assert "Arc center" in panel.fields[0].text()
    for box in panel.mode_boxes:
        box.setCurrentIndex(box.findData("edge"))
    assert cmd.result["distance"] == pytest.approx(34.)
    panel.keep_box.setChecked(True)
    capture(w, "measure-between", panel)
    panel.apply.click()
    panel.ok.click()
    assert w.can_switch() and len(w.history.document.measures) == 1
    assert len(w.part_selection.items) == 2
    item, = w.history.document.measures
    key = "measure", item["id"]
    assert key in w.items and "34 mm" in w.items[key].text(0)
    layer = w.viewport.measure_layer
    settle(w)
    box = layer.labels[item["id"]]
    p = box.center().toPoint()
    QTest.mousePress(w.viewport.interactor, Qt.MouseButton.LeftButton, pos=p)
    QTest.mouseMove(w.viewport.interactor, p+QPoint(22, -30))
    QTest.mouseRelease(w.viewport.interactor, Qt.MouseButton.LeftButton, pos=p+QPoint(22, -30))
    assert w.history.document.measures[0]["offset"] == [22, -30]
    click(w, key)
    QTest.keyClick(w.tree, Qt.Key.Key_Space)
    assert w.history.document.measures[0]["hidden"]
    w.part_tree.set_visibility([("measures", None)], True)
    assert not w.history.document.measures[0]["hidden"]
    w._edit_item(w.items[key])
    for box in w.panel.mode_boxes:
        box.setCurrentIndex(box.findData("any"))
    w.panel.ok.click()
    assert w.history.document.measures[0]["result"]["distance"] == pytest.approx(40.)
    click(w, key)
    w.delete_selected()
    assert not w.history.document.measures
    w.undo()
    assert len(w.history.document.measures) == 1
    w.redo()
    assert not w.history.document.measures


def test_mouse_and_worker_and_cancel(window):
    w = window
    w.viewport.set_view("top")
    w.start_measure("between")
    panel, cmd = w.panel, w.measure_command
    p = QPoint(*map(round, w.viewport.qt_position([13., 10., 10.])))
    cmd.hover(p.x(), p.y())
    w.viewport.select_at(p.x(), p.y())
    assert cmd.targets[0]["kind"] == "edge"
    cmd.choose(solid_target(w.visible_snapshot, "face", 5))
    settle(w)
    assert cmd.result["distance"] == pytest.approx(3.)
    assert not cmd.result["approx"]
    box = panel.mode_boxes[1]
    box.setCurrentIndex(box.findData("infinite"))
    assert cmd.result["distance"] == pytest.approx(0., abs=1e-6)
    panel.pin_box.setChecked(True)
    click(w, ("plane", "XY"))
    assert cmd.result["distance"] == pytest.approx(10.)
    cmd.choose(solid_target(w.visible_snapshot, "face", 4))
    w.escape()
    assert w.state == "Idle" and not w.history.dirty
    assert w.viewport.mode == "all"
    assert not w.history.document.measures


def test_point_only_at_fillet_tangent_joins(window):
    w, view = window, window.viewport
    view.set_view("iso")
    w.start_feature("EdgeFillet")
    view.select_at(*view.qt_position([100, 60, 5]))
    w.panel.radius.setValue(4.)
    assert w.panel.ok.isEnabled(), w.panel.error.text()
    w.panel.ok.click()
    ready(w)
    assert w.state == "Idle", w.statusBar().currentMessage()
    view.set_view("top")
    joins = ([96, 60, 10], [100, 56, 10])
    view.set_rotation_center(*view.qt_position([88, 49, 10]))
    view.camera.parallel_scale = 17
    view.redraw()
    for point in joins:
        assert view.pick(*view.qt_position(point), "all").kind == "point"

    w.mode_combo.setCurrentIndex(w.mode_combo.findData("point"))
    view.select_at(*view.qt_position(joins[0]))
    assert view.selection.kind == "point"
    capture(w, "point-joins")
    w.part_selection.pick(None)
    w.mode_combo.setCurrentIndex(w.mode_combo.findData("all"))
    w.measure_actions["between"].trigger()
    for box in w.panel.mode_boxes:
        box.setCurrentIndex(box.findData("point"))
    for point in joins:
        view.select_at(*view.qt_position(point))
    settle(w)
    result = w.measure_command.result
    assert result and not result["approx"]
    assert result["distance"] == pytest.approx(math.dist(*joins))
    for measured, expected in zip(result["points"], joins, strict=True):
        assert measured == pytest.approx(expected)
    w.panel.ok.click()

    w.measure_actions["item"].trigger()
    box, = w.panel.mode_boxes
    box.setCurrentIndex(box.findData("point"))
    for point in joins:
        view.select_at(*view.qt_position(point))
        assert w.measure_command.result["point"] == pytest.approx(point)


@pytest.mark.parametrize("rotated", [False, True])
def test_point_only_at_both_ends_of_a_cylinder(window, rotated):
    from watcad.document import PartDocument, circle

    w = window
    doc = PartDocument()
    a = 2**-.5
    support = ({"isolated": {"o": [20, 20, 0], "u": [a, a, 0], "v": [-a, a, 0]}}
               if rotated else {"plane": "XY"})
    sketch = doc.add_sketch(support, [circle(0, 0, 20) if rotated else circle(20, 20, 20)])
    doc.add_feature("Pad", sketch["id"], length=15.)
    w._reset(doc)
    ready(w)
    view = w.viewport
    w.measure_actions["between"].trigger()
    for box in w.panel.mode_boxes:
        box.setCurrentIndex(box.findData("point"))
    for x in (20, 30):
        view.set_view("top")
        view.select_at(*view.qt_position([x, 20, 15]))
        view.set_view("bottom")
        view.select_at(*view.qt_position([x, 20, 0]))
        settle(w)
        result = w.measure_command.result
        assert result and not result["approx"]
        assert result["distance"] == pytest.approx(15.)
        assert result["points"][0] == pytest.approx([x, 20, 15])
        assert result["points"][1] == pytest.approx([x, 20, 0])
    w.panel.ok.click()

    w.measure_actions["item"].trigger()
    box, = w.panel.mode_boxes
    box.setCurrentIndex(box.findData("point"))
    positions = [(20, 20), (30, 20), (20, 30), (10, 20), (20, 10)]
    if rotated:
        positions.append((20 + 10*a, 20 + 10*a))
    for orientation, z in (("top", 15), ("bottom", 0)):
        view.set_view(orientation)
        for x, y in positions:
            view.select_at(*view.qt_position([x, y, z]))
            assert w.measure_command.result["point"] == pytest.approx([x, y, z])


def test_item_and_trial_density(window, monkeypatch):
    w = window
    w.start_measure("item")
    assert QTest.qWaitForWindowExposed(w.panel)
    w.measure_command.choose(solid_target(w.visible_snapshot, "face", 6))
    assert w.measure_command.result["radius"] == pytest.approx(3.)
    w.panel.ok.click()
    settle(w)
    assert not w.history.dirty
    w.start_measure("inertia")
    panel, cmd = w.panel, w.measure_command
    assert QTest.qWaitForWindowExposed(panel)
    assert panel.density == 1000
    panel.results.expandAll()
    settle(w)
    assert panel.results.horizontalScrollBar().maximum() == 0
    mass = cmd.result["mass"]
    assert mass == pytest.approx(.058869026645)
    panel.density_box.setValue(2000)
    assert cmd.result["mass"] == pytest.approx(2*mass)
    panel.keep_box.setChecked(True)
    monkeypatch.setattr(cmd, "_confirm_density", lambda result: False)
    panel.ok.click()
    assert w.measure_command and not w.history.dirty
    monkeypatch.setattr(cmd, "_confirm_density", lambda result: True)
    panel.ok.click()
    settle(w)
    assert w.history.document.measures[0]["result"]["mass"] == pytest.approx(mass)
    w.start_measure("inertia")
    assert w.panel.density == 1000
    click(w, ("body", 0))
    assert w.measure_command.targets == [dict(kind="body", id=0)]
    w.panel.cancel.click()


def test_material_density_trial_reset_keep_and_edit(window, monkeypatch):
    from watcad.materials import preset
    from watcad.materialui import apply_material

    w = window
    w.start_measure("inertia")
    assert "provisional" in w.panel.message.text()
    w.panel.cancel.click()
    apply_material(w, preset("SS400"))
    w.start_measure("inertia")
    panel, cmd = w.panel, w.measure_command
    assert panel.density == 7850 and "SS400" in panel.message.text()
    panel.density_box.setValue(2700.)
    assert cmd.result["mass"] == pytest.approx(.158946372)
    assert "Trial" in panel.message.text()
    panel.reset.click()
    assert panel.density == 7850 and cmd.result["mass"] == pytest.approx(.462121859)
    panel.density_box.setValue(2700.)
    panel.keep_box.setChecked(True)
    confirmations = []
    monkeypatch.setattr(cmd, "_confirm_density", lambda result: confirmations.append(result) or True)
    panel.ok.click()
    assert confirmations[0]["density"] == 7850
    saved, = w.history.document.measures
    assert saved["result"]["mass"] == pytest.approx(.462121859)
    apply_material(w, preset("A5052"))
    assert "0.157769 kg" in w.items["measure", saved["id"]].text(0)
    w.start_measure("inertia", saved["id"])
    assert w.panel.density == 2680
    assert w.measure_command.result["mass"] == pytest.approx(.157768991)
    w.panel.cancel.click()


def test_sketch_curves_centers_and_point_filter(window):
    w = window
    w.viewport.set_view("top")
    w.part_tree.set_visibility([("sketch", 4)], True)
    w.start_measure("item")
    for xyz, kind in (([13, 10, 10], "circle"), ([10, 10, 10], "point")):
        x, y = w.viewport.qt_position(xyz)
        w.viewport.select_at(x, y)
        assert w.measure_command.targets[0]["kind"] == "sketch"
        assert w.measure_command.result["kind"] == kind
    box = w.panel.mode_boxes[0]
    box.setCurrentIndex(box.findData("point"))
    w.panel.keep_box.setChecked(True)
    w.panel.apply.click()
    assert w.viewport._point_filter
    w.panel.ok.click()
    assert not w.viewport._point_filter
    assert w.history.document.measures[0]["targets"][0]["ref"][0] == "p"


def test_preselected_sketch_and_multiple_stored_labels(window):
    w = window
    w.viewport.set_view("top")
    w.part_tree.set_visibility([("sketch", 4)], True)
    w.viewport.select_at(*w.viewport.qt_position([13., 10., 10.]))
    w.start_feature("Pad")
    w.cancel_command()
    w.start_measure("item")
    cmd = w.measure_command
    assert cmd.targets[0]["kind"] == "sketch"
    assert cmd.result["radius"] == pytest.approx(3.)
    w.panel.keep_box.setChecked(True)
    w.panel.apply.click()
    first = w.history.document.measures[0]
    cmd.choose(solid_target(w.visible_snapshot, "face", 5))
    settle(w)
    assert set(w.viewport.measure_layer.labels) == {first["id"], -1}
    w.panel.ok.click()
    settle(w)
    assert len(w.history.document.measures) == len(w.viewport.measure_layer.labels) == 2
    assert w.part_selection.items[0].kind == "sketch"
    w.part_tree.set_visibility([("measures", None)], False)
    assert all(m["hidden"] for m in w.history.document.measures)
    assert not w.viewport.measure_layer.isVisible()
    w.undo()
    assert all(not m["hidden"] for m in w.history.document.measures)


def test_fixed_point_and_error_repair(window):
    w = window
    w.viewport.set_view("top")
    w.start_measure("between")
    panel = w.panel
    box = panel.mode_boxes[0]
    box.setCurrentIndex(box.findData("pick"))
    w.viewport.select_at(*w.viewport.qt_position([30, 25, 10]))
    click(w, ("plane", "XY"))
    settle(w)
    assert w.measure_command.result["distance"] == pytest.approx(10.)
    panel.keep_box.setChecked(True)
    panel.ok.click()
    m = w.history.document.measures[0]
    assert m["fixed"]
    w._edit_item(w.items["measure", m["id"]])
    assert w.measure_command.result == m["result"]
    w.panel.reset.click()
    for box in w.panel.mode_boxes:
        box.setCurrentIndex(box.findData("any"))
    w.measure_command.choose(solid_target(w.visible_snapshot, "edge", 16))
    w.measure_command.choose(solid_target(w.visible_snapshot, "edge", 17))
    w.panel.ok.click()
    updated = w.history.document.measures[0]
    assert not updated["fixed"] and updated["result"]["distance"] == pytest.approx(40.)
    doc = w.history.draft()
    doc.features.pop()
    from watcad.document import evaluate
    w.history.commit(doc, evaluate(doc))
    w._show_document()
    assert w.history.document.measure(m["id"])["error"]
    w._edit_item(w.items["measure", m["id"]])
    assert not w.panel.ok.isEnabled()
    click(w, ("plane", "YZ"))
    click(w, ("plane", "XY"))
    w.panel.ok.click()
    repaired = w.history.document.measures[0]
    assert not repaired["error"] and repaired["result"]["angle"] == pytest.approx(90.)


def test_only_shown_body_list_and_combined_inertia(window):
    w = window
    owner = add_second_body(w)
    w.start_measure("inertia")
    cmd = w.measure_command
    click(w, ("body", 0))
    click(w, ("body", owner), Qt.KeyboardModifier.ControlModifier)
    assert cmd.result["bodies"] == [0, owner]
    assert cmd.result["volume"] == pytest.approx(59869.026645)
    w.panel.shown_box.setChecked(True)
    visibility(w, ("body", owner), "Hide")
    assert w.hidden_bodies == {0, owner} and not w.panel.ok.isEnabled()
    assert set(w.part_tree.keys()) == {("body", 0), ("body", owner)}
    visibility(w, ("body", 0), "Show")
    assert not w.hidden_bodies and cmd.result["bodies"] == [0, owner]
    assert w.panel.ok.isEnabled()
    w.panel.cancel.click()
    w.part_tree.set_visibility([("body", owner)], False)
    w.part_selection.pick(None)
    w.start_measure("inertia")
    w.panel.shown_box.setChecked(True)
    assert w.measure_command.result["bodies"] == [0]
    w.panel.keep_box.setChecked(True)
    w.panel.ok.click()
    assert w.history.document.measures[0]["targets"] == [{"kind": "body", "id": 0}]
