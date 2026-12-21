"""Reusing the measurement selection and results in the actual workbench."""

from copy import deepcopy

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from test_file_gui import ready
from test_measure_gui import settle, window
from test_part_tree import choose, context
from watcad import measureui
from watcad.measurement import solid_target


def _check_plate_thickness(w, expected, *, requests=1):
    w.start_measure("between")
    cmd = w.measure_command
    cmd.choose(solid_target(w.visible_snapshot, "face", 5))
    before = w.kernel.counter
    cmd.choose(solid_target(w.visible_snapshot, "face", 4))
    settle(w)
    assert w.kernel.counter == before + requests  # A cache miss needs a second request.
    assert not cmd.result["approx"]
    assert cmd.result["distance"] == pytest.approx(expected)
    cmd.close()


def test_measurements_follow_each_tab_and_adjacent_history_steps(window):
    w = window
    first = w.active_key
    original = w.history.snapshot["_measure_token"]
    w.open_sample()
    ready(w)
    second = w.active_key
    copied = w.history.snapshot["_measure_token"]
    assert second != first and copied != original
    _check_plate_thickness(w, 10.)

    w.start_feature("Pad", w.history.document.features[0]["id"])
    w.panel.length.setValue(15.)
    w.evaluate_feature(True)
    ready(w)
    edited = w.history.snapshot["_measure_token"]
    assert w.kernel._retained == {original, copied, edited}
    _check_plate_thickness(w, 15.)
    assert w.activate_document(first)
    _check_plate_thickness(w, 10.)
    assert w.activate_document(second)
    _check_plate_thickness(w, 15.)
    w.undo()
    _check_plate_thickness(w, 10.)
    w.redo()
    _check_plate_thickness(w, 15.)

    w.remove_documents([second])
    assert w.active_key == first and w.kernel._retained == {original}
    w.toggle_body(0)
    w.toggle_body(0)
    _check_plate_thickness(w, 10.)


def test_boolean_work_view_keeps_its_own_pre_operation_geometry(window):
    from test_boolean_gui import install, pad
    from watcad.document import PartDocument, rectangle

    w = window
    doc = PartDocument()
    pad(doc, 0, rectangle(0, 0, 40, 30), 10)
    tool = doc.add_body()["id"]
    pad(doc, tool, rectangle(5, 5, 5, 5), 15)
    doc.add_boolean("Remove", tool)
    install(w, doc)
    final = w.history.snapshot["_measure_token"]
    w.define_in_work_object(tool)
    w.toggle_body(0)
    ready(w)
    prefix = w.manager.active.source_snapshot["_measure_token"]
    assert prefix != final and {prefix, final} <= w.kernel._retained
    _check_plate_thickness(w, 10.)
    w.kernel.close()
    _check_plate_thickness(w, 10., requests=2)
    _check_plate_thickness(w, 10.)
    w.toggle_body(0)
    assert prefix not in w.kernel._retained and final in w.kernel._retained

    w.start_measure("between")
    cmd = w.measure_command
    choose(context(w, ("body", 0)), "Show")
    ready(w)
    cmd.choose(solid_target(w.visible_snapshot, "face", 5))
    cmd.choose(solid_target(w.visible_snapshot, "face", 4))
    settle(w)
    assert cmd.result["distance"] == pytest.approx(10.)
    request = w.kernel.counter
    choose(context(w, ("body", 0)), "Hide")
    settle(w)
    assert w.kernel.counter == request
    assert cmd.result["distance"] == pytest.approx(10.) and cmd.record["fixed"]
    cmd.close()
    assert w.manager.active.source_snapshot is w.history.snapshot
    assert {f["body_id"] for f in w.visible_snapshot["faces"]} == {tool}


def test_pinned_face_and_supplement_reuse_the_same_selection(window):
    w = window
    top, bottom, side = [solid_target(w.visible_snapshot, "face", i) for i in (5, 4, 0)]
    w.start_measure("between")
    cmd, panel = w.measure_command, w.panel
    renderer = w.viewport.renderer
    panel.pin_box.setChecked(True)
    cmd.choose(top)
    first, = cmd._highlights[0].actors
    cmd.choose(bottom)
    settle(w)
    second, = cmd._highlights[1].actors
    assert renderer.HasViewProp(first) and renderer.HasViewProp(second)
    original = deepcopy(cmd.result)
    assert original["distance"] == pytest.approx(10.)
    assert original["angle"] == pytest.approx(0.)

    request = w.kernel.counter
    cmd.layer.live["offset"] = [12, -36]
    panel.supplement_box.click()
    assert not cmd.waiting and cmd.result["angle"] == pytest.approx(180.)
    assert cmd.result["second"] == [-v for v in original["second"]]
    assert cmd.result["points"] == original["points"]
    panel.supplement_box.click()
    assert cmd.result == original
    panel.supplement_box.click()
    assert w.kernel.counter == request
    panel.keep_box.setChecked(True)
    panel.apply.click()
    kept, = w.history.document.measures
    assert kept["supplement"] and kept["offset"] == [12, -36]
    assert kept["result"] == cmd.result

    cmd.choose(side)
    settle(w)
    assert renderer.HasViewProp(first) and not renderer.HasViewProp(second)
    assert cmd.result["angle"] == pytest.approx(90.)
    assert cmd.record["offset"] == [0, 0]
    panel.reset.click()
    assert not renderer.HasViewProp(first) and not cmd._highlights
    assert not panel.ok.isEnabled()


def test_hover_replaces_mesh_with_one_render(window, monkeypatch):
    w = window
    w.start_measure("between")
    cmd = w.measure_command
    top, bottom = [solid_target(w.visible_snapshot, "face", i) for i in (5, 4)]
    events = iter([top, top, bottom, None])
    monkeypatch.setattr(cmd, "_pick", lambda x, y: next(events))
    rendered = []
    monkeypatch.setattr(type(w.viewport), "render", lambda view: rendered.append(view))
    request = w.kernel.counter
    for count in (1, 1, 2, 3):
        cmd.hover(0, 0)
        assert len(rendered) == count
    assert not cmd.hover_actors and not cmd.layer.guides
    assert w.kernel.counter == request


def test_sketch_points_follow_camera_without_rebuilding_world_coordinates(window, monkeypatch):
    w, view = window, window.viewport
    view.set_view("top")
    w.part_tree.set_visibility([("sketch", 4)], True)
    w.start_measure("between")
    scans = []
    original = measureui._sketch_points

    def scan(view, sketch, sid):
        scans.append(sid)
        return original(view, sketch, sid)

    monkeypatch.setattr(measureui, "_sketch_points", scan)
    for _ in range(3):
        target = w.measure_command._pick(*view.qt_position([10., 10., 10.]))
        assert target["kind"] == "sketch" and target["ref"][0] == "p"
        view.pan(15, 5)
    assert scans == [4]
