"""Construction tools through the real Qt workspace and modeling process."""
import math
import sys

import pytest
pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtTest import QTest
from PySide6.QtCore import QPoint, Qt

from gui_helpers import sample_window
from test_file_gui import ready
from test_part_tree import click
from watcad import sketch
from watcad.geometryui import edit_group


@pytest.fixture
def window(monkeypatch):
    app = QApplication.instance() or QApplication(["watcad-geometry"])
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda typ, exc, tb: errors.append(exc))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Cancel)
    w = sample_window()
    w.show()
    ready(w)
    w.new_part()
    ready(w)
    yield w
    ready(w)
    w.close()
    app.processEvents()
    assert not errors, errors


def commit(w):
    assert w.panel.ok.isEnabled(), w.panel.hint()
    w.panel.ok.click()
    ready(w)
    assert w.panel is None, w.statusBar().currentMessage()
    return w.history.document.geometry_features[-1]["id"]


def point(w, x, y, z):
    w.geometry_actions["Point"].trigger()
    for key, value in zip("xyz", (x, y, z)):
        w.panel.fields[key].setValue(value)
    return commit(w)


@pytest.mark.parametrize("preview", [False, True])
def test_point_point_from_solid_corners_never_rebuilds_the_solid(window, monkeypatch, preview):
    w = window
    w.open_sample()
    ready(w)
    v = w.viewport
    v.set_view("top")
    v.fit()
    original = w.history.snapshot
    w.start_geometry("Line")
    panel = w.panel
    assert panel.method.currentData() == "two_points"
    jobs = []
    monkeypatch.setattr(w.kernel, "submit", lambda *a, **kw: jobs.append(a))

    def pick(x, y):
        pos = QPoint(*map(round, v.qt_position([x, y, 10.])))
        QTest.mouseClick(v.interactor, Qt.MouseButton.LeftButton, pos=pos)

    pick(0, 0)
    pick(100, 60)
    assert panel.ok.isEnabled()
    if preview:
        QTest.qWait(300)
        assert w.geometry_command.preview is not None
        assert not w.history.document.geometry_features
        # A new pick replaces the second endpoint. Accept immediately, before
        # the new automatic preview, to check that the old result isn't used.
        pick(100, 0)
    QTest.mouseClick(panel.ok, Qt.MouseButton.LeftButton)
    assert not jobs and not w.busy and w.state == "Idle"
    line = w.history.document.geometry_features[-1]
    assert all(p["kind"] == "point" and "key" in p for p in line["params"]["points"])
    value = w.history.snapshot["geometries"][line["id"]]
    assert value["length"] == pytest.approx(100. if preview else math.hypot(100, 60))
    assert w.history.snapshot["mesh"] is original["mesh"]
    assert line["id"] in v.geometry_layer.actors
    w.undo()
    assert w.history.snapshot is original and not v.geometry_layer.actors
    w.redo()
    assert line["id"] in v.geometry_layer.actors


def test_ok_reuses_pending_or_finished_preview_and_recovers_from_errors(window, monkeypatch):
    from watcad.measurecache import MeasureCache

    w = window
    jobs = []
    evaluate = MeasureCache().evaluate
    monkeypatch.setattr(w.kernel, "extend_geometry", lambda draft, base, callback: jobs.append((draft, callback)))
    w.start_geometry("Point")
    command, panel = w.geometry_command, w.panel
    command.evaluate(automatic=True)
    panel.ok.click()
    assert len(jobs) == 1 and w.busy
    jobs.pop()[1](None, "Invalid point")
    assert not w.busy and panel.error.text() == "Invalid point" and panel.ok.isEnabled()
    panel.fields["x"].setValue(5)
    command.evaluate(automatic=True)
    draft, reply = jobs.pop()
    panel.ok.click()
    assert w.busy and not jobs
    reply(evaluate(draft), None)
    assert not w.busy and w.state == "Idle"
    assert len(w.history.document.geometry_features) == 1
    w.start_geometry("Point")
    w.geometry_command.evaluate(automatic=True)
    draft, reply = jobs.pop()
    result = evaluate(draft)
    reply(result, None)
    w.panel.ok.click()
    assert not jobs and w.history.snapshot is result and w.state == "Idle"


def test_all_three_points_to_pad_then_rebuild(window):
    w = window
    ids = [point(w, x, y, 12.) for x, y in ((0, 0), (20, 0), (0, 20))]
    doc = w.history.document
    assert len(doc.geometry_groups) == 1
    assert not w.viewport.data and set(w.viewport.geometry_layer.actors) == set(ids)
    for i in ids:
        xy = w.viewport.qt_position(w.history.snapshot["geometries"][i]["point"])
        w.preselection.click(*xy, toggle=True)
    assert [p.index for p in w.part_selection.items] == ids
    w.geometry_actions["Plane"].trigger()
    assert w.panel.method.currentData() == "three_points"
    plane = commit(w)
    click(w, ("geometry", plane))
    assert w.selected_support == {"geometry": plane}
    w.start_sketch()
    assert w.state == "Sketcher"
    sketch.add_rectangle(w.panel.sketch, [0, 0], [8, 6])
    w.finish_sketch()
    ready(w)
    w.start_feature("Pad")
    w.evaluate_feature(True)
    ready(w)
    assert w.history.snapshot["metrics"]["volume"] == pytest.approx(480)
    w._edit_item(w.items["geometry", ids[0]])
    w.panel.fields["z"].setValue(15)
    commit(w)
    assert w.history.snapshot["frames"][w.history.document.sketches[0]["id"]]["o"][2] == pytest.approx(15)
    w.undo()
    ready(w)
    assert w.history.snapshot["geometries"][plane]["frame"]["o"][2] == pytest.approx(12)


def test_repeat_and_nested_creation_cancel_atomic(window):
    w = window
    w.start_geometry("Plane")
    p = w.panel
    click(w, ("plane", "XY"))
    assert p.params["plane"] == {"plane":"XY"}
    p.repeat.setChecked(True)
    p.quantity.setValue(3)
    p.fields["offset"].setValue(7.)
    commit(w)
    assert [g["frame"]["o"][2] for g in w.history.snapshot["geometries"].values()] == [7.,14.,21.]
    w.undo()
    ready(w)
    assert not w.history.document.geometry_groups
    for cancel in (True, False):
        w.start_geometry("Plane")
        p = w.panel
        p.method.setCurrentIndex(p.method.findData("three_points"))
        for x, y in ((0,0),(5,0),(0,5)):
            p.create_requested.emit("Point")
            w.panel.fields["x"].setValue(x)
            w.panel.fields["y"].setValue(y)
            w.panel.ok.click()
            ready(w)
            assert w.panel is p
        assert len(p.params["points"]) == 3
        if cancel:
            w.escape()
            assert w.panel is None
            assert not w.history.document.geometry_groups
        else:
            commit(w)
            assert len(w.history.document.geometry_features) == 4
            w.undo()
            assert not w.history.document.geometry_features


def test_open_surface_preview_groups_and_visibility(window):
    w = window
    w.insert_body()
    owner = w.active_body_id
    w.group_action.trigger()
    first = w.history.active_geometry_group_id
    edit_group(w, "new", ("group", first))
    second = w.history.active_geometry_group_id
    assert w.active_body_id == owner and w.items["group", second].parent() == w.items["group", first]
    w.start_geometry("Circle")
    w.panel.pick([20, 20, 0], "Point")
    click(w, ("plane","XY"))
    circle = commit(w)
    click(w, ("geometry",circle))
    w.start_geometry("Extrude")
    w.panel.pick({"global":"Z"}, "Global")
    w.panel.fields["length"].setValue(30)
    w.panel.preview.click()
    ready(w)
    assert len(w.viewport.geometry_layer.actors) == 2
    assert len(w.history.document.geometry_features) == 1
    sheet = commit(w)
    assert w.history.snapshot["geometries"][sheet]["area"] == pytest.approx(600*math.pi)
    assert w.active_body_id == owner
    w.part_tree.set_visibility([("geometry",circle)], False)
    w.part_tree.set_visibility([("group",first)], False)
    assert not w.viewport.geometry_layer.actors
    w.part_tree.set_visibility([("group",first)], True)
    assert set(w.viewport.geometry_layer.actors) == {sheet}
    surface = w.viewport.geometry_layer.actors[sheet][0].prop
    assert surface.color.hex_rgb == "#f5deb3"
    assert surface.opacity == pytest.approx(.65)
    w.appearance.apply({"color": "#4488cc"}, keys=[("geometry", sheet)])
    assert surface.color.hex_rgb == "#4488cc"
    w.appearance.apply(None, keys=[("geometry", sheet)])
    assert surface.color.hex_rgb == "#f5deb3"
    w.appearance.apply({"transparency":45}, keys=[("group",first)])
    assert w.viewport.geometry_layer.actors[sheet][0].prop.opacity == pytest.approx(.55)
    edit_group(w, "move", ("geometry",sheet), first)
    assert w.items["geometry",sheet].parent() == w.items["group",first]
    w.start_sketch()
    assert w.state == "AwaitSupport"
    w.escape()
    w.start_geometry("Point")
    QTest.qWait(200)
    w.escape()
    assert w.state == "Idle"


def test_pick_one_circle_from_multiple_in_a_sketch(window):
    w = window
    click(w, ("plane", "XY"))
    w.start_sketch()
    sketch.add_circle(w.panel.sketch, [0, 0], 2)
    chosen = sketch.add_circle(w.panel.sketch, [18, 3], 4)
    w.finish_sketch()
    ready(w)
    sid = w.history.document.sketches[0]["id"]
    w.part_selection.pick(("sketch", sid), sketch_ref=chosen)
    w.start_geometry("Point")
    assert w.panel.method.currentData() == "center"
    assert w.panel.params["curve"] == {"sketch": sid, "entity": chosen[1]}
    center = commit(w)
    assert w.history.snapshot["geometries"][center]["point"] == pytest.approx([18, 3, 0])
    w.start_geometry("Line")
    w.part_tree.set_visibility([("geometry", center)], False)
    w.escape()
    assert center not in w.viewport.geometry_layer.actors
    from watcad.fileui import _capture_view
    assert _capture_view(w)["hidden_geometry"] == [center]
    assert "hidden" not in w.history.document.geometry(center)


def test_viewport_enter_and_replace_plane_reference(window):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMenu
    from watcad.geometryui import group_menu

    w = window
    w.start_geometry("Plane")
    click(w, ("plane", "XY"))
    w.panel.fields["offset"].setValue(5)
    QTest.keyClick(w.viewport, Qt.Key.Key_Return)
    ready(w)
    assert w.panel is None
    plane = w.history.document.geometry_features[0]["id"]
    menu = QMenu(w)
    group_menu(menu, w, ("geometry", plane))
    next(a for a in menu.actions() if a.text() == "Replace Reference...").trigger()
    assert w.panel.target == "plane"
    click(w, ("plane", "YZ"))
    commit(w)
    assert w.history.snapshot["geometries"][plane]["frame"]["o"] == pytest.approx([5, 0, 0])
    w.undo()
    assert w.history.snapshot["geometries"][plane]["frame"]["o"] == pytest.approx([0, 0, 5])
