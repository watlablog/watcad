"""Real Qt commands and worker on a hidden Product tab, no native viewer or OpenGL."""
from math import pi
import sys
from time import monotonic
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QTableWidget, QWidget

from watcad.assemblyrefs import resolve_target
from watcad.measurecache import MeasureCache
from watcad.productlinks import ReadComponents
from watcad.samples import PRODUCTS, detach
from watcad.sim.mechanism import workbench as motion
from watcad.ui import ViewerWindow
from watcad.viewdata import Selection


def noop(*args, **kwargs):
    pass


class View(QWidget):
    navigation_changed = Signal(bool)
    navigation_mode_changed = Signal(str)
    standard_view_changed = Signal(str)
    render_style_changed = Signal(str)
    context_clicked = Signal(float, float)
    mode = "all"
    standard_view = "iso"
    sketch_editor = sim_scene = None
    render_style = "edges"
    generation = 1

    def __init__(self, parent):
        super().__init__(parent)
        self.interactor = self
        self.hidden_planes = set()
        self.camera = SimpleNamespace(position=(0., 0., 200.), focal_point=(0., 0., 0.),
                                      up=(0., 1., 0.), parallel_scale=100.)
        self.rotation_center = np.zeros(3)
        self.region_bounds = self.data = None
        self.hidden_lines = SimpleNamespace(paused=False, clear=noop)
        self.renderer = SimpleNamespace(ComputeVisiblePropBounds=lambda: (0,)*6)
        self.render_window = SimpleNamespace(GetNumberOfLayers=lambda: 1, SetNumberOfLayers=noop)

    cancel_navigation = set_point_markers = set_view = set_render_style = dispose = select_many = redraw = fit = noop


def finish(tab):
    until = monotonic() + 5
    while tab.queue and monotonic() < until:
        QTest.qWait(5)
    assert tab.queue is None and not tab.w.busy


@pytest.fixture
def empty_window(monkeypatch):
    app = QApplication.instance() or QApplication(["motion-test", "-platform", "offscreen"])
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda _, value, tb: errors.append(value))
    monkeypatch.setattr("watcad.workspace.CADViewport", View)
    monkeypatch.setattr("watcad.productworkspace.GeometryLayer", lambda v: SimpleNamespace(highlight=noop, pick=noop))
    monkeypatch.setattr("watcad.productscene.ProductScene.render", noop)
    monkeypatch.setattr("watcad.ui.ModelingProcess", lambda: SimpleNamespace(poll=noop, close=noop, retain_measures=noop))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Cancel)
    w = ViewerWindow()
    w.timer.stop()
    try:
        yield w
    finally:
        if w.active_motion and w.active_motion.queue:
            w.escape()
            finish(w.active_motion)
        monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Discard)
        w.confirm_discard = lambda: True
        w.close()
        w.deleteLater()
        app.processEvents()
        if errors:
            raise errors[0]


@pytest.fixture
def window(empty_window):
    path = PRODUCTS[0].path
    root, _, catalog = detach(path, *ReadComponents([path]).run(MeasureCache()))
    empty_window.add_document(root, catalog=catalog)
    return empty_window


def hub_selection(ws, rotor):
    for index, ((node, _), _) in enumerate(ws.scene.lookup["face"]):
        if node != rotor.node:
            continue
        pick = Selection(ws.viewport.generation, "face", index)
        try:
            primitive = resolve_target(ws.scene.target(pick), ws.parts)
        except ValueError:
            continue
        if primitive["kind"] == "cylinder" and primitive["radius"] == pytest.approx(13.5):
            return pick
    pytest.fail("Cooling Fan Unit has no selectable 27 mm hub")


def test_fan(window, monkeypatch):
    w = window
    ws = w.active_product
    doc = ws.history.document
    before = doc.clone()
    w.benches.actions["Simulation"].trigger()
    tab = w.active_motion
    assert tab and tab.ws is ws and ws.display_tree is tab.tree
    assert w.assembly.ws is None
    assert w.benches.current == "Simulation"
    buttons = w.benches.motion.actions
    assert buttons["case"] in w.benches.insert.actions()[0].menu().actions()
    assert not buttons["compute"].isEnabled()
    rotor = next(o for o in tab.source.occurrences.values() if o.name.startswith("Impeller"))
    hit = hub_selection(ws, rotor)
    peaks, diagnostics = [], []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: diagnostics.append(box.text()))

    def accept(dlg):
        if isinstance(dlg, motion.KinematicsDialog):
            dlg.clear.click()
            for i in range(dlg.parts.count()):
                item = dlg.parts.item(i)
                if item.text().startswith("Impeller"):
                    item.setCheckState(Qt.CheckState.Checked)
        elif isinstance(dlg, motion.DriveDialog):
            dlg.values["rz"].setText("120")
        elif isinstance(dlg, motion.SettingsDialog):
            dlg.fields["end_s"].setText("0.5")
            dlg.fields["output_step_s"].setText("0.01")
            dlg.fields["max_step_s"].setText("0.005")
        elif isinstance(dlg, motion.SummaryDialog):
            peaks.append(float(dlg.findChild(QTableWidget).item(0, 4).text()))
        dlg.accept()
        assert dlg.result(), dlg.error.text()
        return dlg.result()

    monkeypatch.setattr(QDialog, "exec", accept)
    buttons["case"].trigger()
    session = tab.session
    uid = session.active_id
    assert len(session.active.model.bodies) == 2
    ws.viewport.pick = lambda *a: hit
    ws.click(2, 3)
    assert tab.picked.instance_id == rotor.instance_id
    assert not w.delete_action.isEnabled()
    w.delete_selected()
    assert session.active_id == uid
    buttons["joint"].trigger()
    joint, = session.active.model.joints.values()
    assert session.bindings(session.active.model)
    buttons["diagnose"].trigger()
    assert "Remaining DOF   1" in diagnostics.pop()
    buttons["drive"].trigger()
    buttons["settings"].trigger()
    buttons["diagnose"].trigger()
    assert "Ready" in diagnostics.pop()
    buttons["compute"].trigger()
    assert not w.can_switch()
    assert w.fit_action.isEnabled()
    assert not w.files.close_document(w.active_key)
    finish(tab)
    result = session.active.last_result
    assert len(result.time) == 51
    assert result.joint(joint).angle[-1] == pytest.approx(2*pi)
    assert tab.tree.key() == ("results", uid, uid)
    buttons["results"].trigger()
    assert peaks == pytest.approx([4*pi], rel=1e-5)
    buttons["compute"].trigger()
    w.escape()
    finish(tab)
    assert session.active.last_result is result
    tab.tree.setCurrentItem(tab.tree.rows["case", uid, uid])
    tab.command("duplicate")
    assert len(session.studies) == 2
    w.undo()
    assert len(session.studies) == 1
    w.redo()
    assert len(session.studies) == 2
    copy_id = next(key for key in session.studies if key != uid)
    assert session.active_id == copy_id
    monkeypatch.setattr(motion, "_shared_choice", lambda *_: "fork")
    buttons["marker"].trigger()
    assert len(session.models) == 2
    assert session.active.model is not session.studies[uid].model
    assert session.studies[uid].last_result is result
    w.undo()
    assert len(session.models) == 1
    assert session.active.model is session.studies[uid].model
    # An unsuccessful run leaves the last successful summary readable.
    drive_id, = session.studies[uid].drives
    tab.tree.setCurrentItem(tab.tree.rows["drive", drive_id, uid])
    w.delete_selected()
    buttons["compute"].trigger()
    finish(tab)
    assert session.status(uid) == "Error" and session.active.last_result is result
    assert buttons["results"].isEnabled()
    w.undo()
    assert session.status(uid) == "Up to date"
    w.benches.actions["Assembly Design"].trigger()
    assert w.assembly.ws is ws
    assert not w.active_motion and ws.display_tree is ws.tree
    assert not w.files.close_document(w.active_key)
    w.benches.actions["Simulation"].trigger()
    assert w.active_motion is tab and len(session.studies) == 2
    assert w.active_key == ws.key
    w.new_product()
    w.benches.actions["Simulation"].trigger()
    assert not w.active_motion and w.benches.current == "Assembly Design"
    assert w.rebuild_warning.error
    assert w.activate_document(ws.key)
    assert w.active_motion is tab and session.studies[uid].last_result is result
    assert before == doc and not ws.history.undo_stack


def _wait_files(w):
    until = monotonic() + 15
    while w.files.active and monotonic() < until:
        w.files.poll()
        QTest.qWait(5)
    assert not w.files.active, w.statusBar().currentMessage()


def test_sample_save_open_playback_and_relink(window, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog

    w = window
    w.kernel.read_components = lambda paths, known, done: done(
        ReadComponents(paths, known).run(MeasureCache()), None)
    w.benches.actions["Simulation"].trigger()
    tab = w.active_motion
    rotor = next(o for o in tab.source.occurrences.values() if o.name.startswith("Impeller"))
    model = tab.source.model(instance_ids=[rotor.instance_id])
    spin = model.revolute("Spin", model.ground, rotor.name)
    uid = tab.session.add_study(model).id
    with tab.session.edit_study(uid) as draft:
        draft.drive(spin, rz=60)
        draft.time(end_s=.25, output_step_s=.05)
    tab.session.solve(uid)
    tab.refresh(("results", uid, uid))
    assert tab.ws.dirty and tab.ws.active_info.dirty
    folder = tmp_path / "Cooling"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(folder), ""))
    w.files.save()
    _wait_files(w)
    path = folder / "Cooling.watSim"
    product = folder / "Cooling.watProduct"
    assert tab.doc.path == path, w.statusBar().currentMessage()
    assert not tab.ws.dirty and tab.session.status(uid) == "Up to date"
    assert w.files.close_document(w.active_key)
    w.files.open_paths([path])
    _wait_files(w)
    assert w.active_motion and w.active_motion.session.status(uid) == "Up to date"
    assert w.active_motion.ws.history.session.path == product
    tab = w.active_motion
    w.benches.motion.actions["playback"].trigger()
    assert tab.playback.active
    tab.playback.slider.setValue(3)
    assert tab.playback.index == 3
    w.benches.motion.actions["playback"].trigger()
    assert not tab.playback.active
    row = tab.tree.rows["results", uid, uid]
    tab.tree.setCurrentItem(row)
    tab.tree.itemDoubleClicked.emit(row, 0)
    assert tab.playback.active
    w.escape()
    assert not tab.playback.active and not tab.ws.dirty
    w.benches.actions["Assembly Design"].trigger()
    assert not w.active_motion
    w.files.open_paths([path])
    _wait_files(w)
    assert w.active_motion is tab and len(w.documents) == 1
    assert w.files.close_document(w.active_key)
    moved = product.rename(folder / "Moved.watProduct")
    w.files.open_paths([path])
    _wait_files(w)
    tab = w.active_motion
    assert tab.missing and tab.can("results") and not tab.can("compute") and not tab.can("playback")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **kw: (str(moved), ""))
    w.benches.motion.actions["product_link"].trigger()
    _wait_files(w)
    assert len(w.documents) == 1
    assert not w.active_motion.missing and w.active_motion.session.status(uid) == "Up to date"
    assert w.active_motion.doc.dirty
    w.files.save()
    _wait_files(w)
    from watcad.sim.pair import open_sim
    assert open_sim(path)[1] == moved and not w.active_motion.doc.dirty
