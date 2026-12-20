"""Exercise the actual workbench actions and native worker with temporary local files."""

import os
from pathlib import Path
import shutil
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QLabel, QMessageBox

from watcad.fileui import _capture_view, _save_path
from watcad.storage import read_part, write_part
from watcad.ui import ViewerWindow


BUTTON = QMessageBox.StandardButton


def ready(w):
    end = time.monotonic() + 60
    while w.busy or w.files.active:
        assert time.monotonic() < end, w.statusBar().currentMessage()
        QTest.qWait(15)
    QApplication.processEvents()


@pytest.fixture
def window(monkeypatch):
    app = QApplication.instance() or QApplication(["watcad-file"])
    monkeypatch.setattr(QMessageBox, "question", lambda *a: BUTTON.Cancel)
    w = ViewerWindow(sample=True)
    w.show()
    ready(w)
    yield w
    if w in app.topLevelWidgets():
        ready(w)
        w.confirm_discard = lambda: True
        w.files.confirm_modified = lambda keys: []
        w.close()
    app.processEvents()


def choose(monkeypatch, path):
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a, **kw: ([str(path)] if path else [], ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(path), ""))


def test_save_as_does_not_redirect_other_directory_entries_to_the_current_path(tmp_path):
    a, b, c = (tmp_path / name for name in ("A.watPart", "B.watPart", "C.watPart"))
    a.touch()
    c.symlink_to(a)
    assert _save_path(c, a) == c
    b.hardlink_to(a)
    assert _save_path(b, a) == b
    assert _save_path(a, a) == a
    assert _save_path(tmp_path / "D.waTPART", a) == tmp_path / "D.watPart"


def save(w, monkeypatch, path):
    choose(monkeypatch, path)
    w.save_as_action.trigger()
    ready(w)
    assert w.history.session.path == path, w.statusBar().currentMessage()
    assert not w.history.dirty and not w.rebuild_warning.error


def test_first_save_reopen_overwrite_and_fork(window, monkeypatch, tmp_path):
    w = window
    for action, key in ((w.open_action, QKeySequence.StandardKey.Open),
                        (w.save_action, QKeySequence.StandardKey.Save),
                        (w.save_as_action, QKeySequence.StandardKey.SaveAs)):
        assert action.isEnabled() and action.shortcut() == QKeySequence(key)
    session = w.history.session
    initial_id = session.document_id
    path = tmp_path / "プレート 01.watPart"
    choose(monkeypatch, path.with_suffix(""))
    w.save_action.trigger()
    assert w.busy and not w.open_action.isEnabled()
    w.escape()
    assert not w.close()
    ready(w)
    assert path.is_file(), w.statusBar().currentMessage()
    assert w.items["part", None].text(0) == path.stem
    assert w.windowTitle().endswith(path.name) and session.document_id == initial_id
    initial_model, first_save = session.model_revision, session.save_revision
    w.start_feature("Pad", w.history.document.features[0]["id"])
    assert not w.save_action.isEnabled() and not w.save_as_action.isEnabled()
    w.panel.length.setValue(13)
    w.evaluate_feature(True)
    ready(w)
    assert w.windowTitle().endswith(" *")
    w.save_action.trigger()
    ready(w)
    assert not w.history.dirty and session.document_id == initial_id
    assert session.model_revision != initial_model and session.save_revision != first_save
    w.undo()
    assert w.history.dirty and session.model_revision == initial_model
    w.redo()
    assert not w.history.dirty and w.windowTitle().endswith(path.name)
    original = path.read_bytes()
    other = tmp_path / "Bracket.watPart"
    save(w, monkeypatch, other)
    assert path.read_bytes() == original and session.document_id != initial_id
    assert session.source["source_document_id"] == initial_id
    assert w.items["part", None].text(0) == "Bracket"
    w.undo()
    assert w.history.document.name == "Bracket"
    w.redo()
    assert not w.history.dirty
    moved = path.rename(tmp_path / "Original.WATPART")
    choose(monkeypatch, moved)
    w.open_action.trigger()
    ready(w)
    assert len(w.documents) == 2
    assert w.history.session.document_id == initial_id
    assert not w.history.undo_stack and not w.history.redo_stack
    assert w.windowTitle().endswith(moved.name) and w.items["part", None].text(0) == path.stem
    assert w.history.document.features[0]["length"] == 13
    w.start_feature("Pad", w.history.document.features[0]["id"])
    w.panel.length.setValue(15)
    w.evaluate_feature(True)
    ready(w)
    w.save_action.trigger()
    ready(w)
    assert read_part(moved)[0]["model"]["features"][0]["length"] == 15
    assert read_part(other)[0]["model"]["features"][0]["length"] == 13


def test_open_restores_appearance_visibility_camera_and_properties(window, tmp_path, monkeypatch):
    w = window
    path = tmp_path / "View.watPart"
    face = next(k for k in w.history.snapshot["topology_keys"]["face"] if k)
    design = w.history.session.model_revision
    w.appearance.apply({"color": "#6677cc", "transparency": 46}, (face,))
    assert w.history.session.model_revision == design
    w.insert_body()
    work = w.active_body_id
    w.sketch_display.toggle(w.history.document.sketches[1]["id"])
    w.toggle_body(work)
    w.part_tree.set_visibility([("plane", "XY"), ("plane", "ZX")], False)
    w.viewport.set_view("front")
    w.viewport.pan(24, -36)
    w.viewport.set_render_style("soft")
    w.viewport.camera.parallel_scale = 72
    before = _capture_view(w)
    save(w, monkeypatch, path)
    assert not w.history.dirty
    w.viewport.set_view("iso")
    w.viewport.set_render_style("edges")
    w.close_action.trigger()
    assert not w.documents
    w.new_part()
    ready(w)
    assert all(actor.visibility for actor in w.viewport.datums.values())
    w.open_action.trigger()
    ready(w)
    assert w.history.session.path == path, w.statusBar().currentMessage()
    after = _capture_view(w)
    # The workspace keeps its current style, even after closing the last document.
    assert before.pop("style") == "soft" and after.pop("style") == "edges"
    for k in ("position", "focal_point", "up", "rotation_center"):
        assert np.allclose(before.pop(k), after.pop(k))
    assert before == after
    assert len(w.sketch_display.actors) == 1
    assert w.history.document.appearance[face]["transparency"] == 46
    assert w.active_body_id == work and work in w.hidden_bodies
    assert w.history.hidden_planes == {"XY", "ZX"}
    assert {p for p, actor in w.viewport.datums.items() if actor.visibility} == {"YZ"}
    assert not w.history.dirty
    w.properties()
    dialog = next(d for d in w.findChildren(QDialog) if d.windowTitle() == "Part Properties")
    labels = {label.text() for label in dialog.findChildren(QLabel)}
    assert {str(path), w.history.session.document_id, w.history.session.save_revision,
            w.history.session.model_revision} <= labels
    dialog.close()
    if folder := os.environ.get("WATCAD_GUI_ARTIFACTS"):
        Path(folder).mkdir(exist_ok=True, parents=True)
        assert w.grab().save(str(Path(folder) / "reopened.png"))


def test_unsaved_prompts_and_conflict_never_lose_work(window, tmp_path, monkeypatch):
    w = window
    original = w.history
    w.insert_body()
    w.close_action.trigger()  # Cancel
    assert w.history is original
    monkeypatch.setattr(QMessageBox, "question", lambda *a: BUTTON.Save)
    choose(monkeypatch, "")
    w.close_action.trigger()  # Save, then cancel the path chooser.
    assert w.history is original and original.dirty and not w.busy
    path = tmp_path / "BeforeClose.watPart"
    choose(monkeypatch, path)
    w.close_action.trigger()
    ready(w)
    assert not w.documents and path.is_file()
    w.open_action.trigger()
    ready(w)
    assert w.history.document.bodies[-1]["name"] == "Body.2"
    current = w.history
    w.insert_body()
    stamp = current.session.stamp
    path.write_bytes(b"modified elsewhere")
    assert not w.close()
    ready(w)
    assert w.isVisible() and w.rebuild_warning.error
    assert path.read_bytes() == b"modified elsewhere" and current.session.stamp == stamp
    assert current.dirty and w.history is current
    monkeypatch.setattr(QMessageBox, "question", lambda *a: BUTTON.Discard)
    broken = tmp_path / "Broken.watPart"
    shutil.copyfile(path, broken)
    choose(monkeypatch, broken)
    w.open_action.trigger()
    ready(w)
    assert w.rebuild_warning.error and current.dirty and w.history is current
    w.close_action.trigger()
    assert not w.documents and path.read_bytes() == b"modified elsewhere"
    w.open_sample()
    ready(w)
    assert len(w.history.document.bodies) == 1 and w.history.session.path is None


def test_replace_choices_and_failed_rebuild_are_transactional(window, tmp_path, monkeypatch):
    w = window
    a, b = (tmp_path / s for s in ("A.watPart", "B.watPart"))
    save(w, monkeypatch, a)
    first = a.read_bytes()
    save(w, monkeypatch, b)
    old_session = w.history.session
    save(w, monkeypatch, b)
    assert old_session.source["source_document_id"] == read_part(a)[1].document_id
    w.insert_body()
    choose(monkeypatch, a)
    monkeypatch.setattr(w.files, "confirm_replace", lambda path: False)
    w.save_as_action.trigger()
    ready(w)
    assert w.history.session.path == b and a.read_bytes() == first and w.history.dirty
    monkeypatch.setattr(w.files, "confirm_replace", lambda path: path == a)
    w.save_as_action.trigger()
    ready(w)
    assert w.history.session.path == a and not w.history.dirty
    assert a.read_bytes() != first
    record, stamp = read_part(b)
    record["validation"]["bodies"][0]["metrics"]["volume"] += 50
    write_part(b, record, stamp)
    before = w.history
    choose(monkeypatch, b)
    w.open_action.trigger()
    ready(w)
    assert w.rebuild_warning.error and "volume" in w.rebuild_warning.message.text()
    assert w.history is before and w.history.session.path == a
    assert w.viewport.snapshot is w.visible_snapshot
    w.undo()
    assert w.history.dirty


def test_draft_must_be_discarded_before_close_can_save(window, monkeypatch, tmp_path):
    w = window
    w.insert_body()
    w._open_sketch({"plane": "XY"})
    assert not w.save_action.isEnabled()
    assert not w.close() and w.panel
    path = tmp_path / "Final.watPart"
    choose(monkeypatch, path)
    answers = iter((BUTTON.Discard, BUTTON.Save))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: next(answers))
    assert not w.close()
    end = time.monotonic() + 20
    while w in QApplication.topLevelWidgets() and w.isVisible():
        assert time.monotonic() < end
        QTest.qWait(20)
    record, _ = read_part(path)
    assert len(record["model"]["sketches"]) == 2 and len(record["model"]["bodies"]) == 2


def test_save_when_closing_from_support_picker(window, monkeypatch, tmp_path):
    w = window
    w.insert_body()
    w.start_sketch()
    assert w.state == "AwaitSupport" and not w.save_action.isEnabled()
    path = tmp_path / "Awaiting.watPart"
    choose(monkeypatch, path)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: BUTTON.Save)
    assert not w.close()
    assert w.files.active
    end = time.monotonic() + 20
    while w in QApplication.topLevelWidgets() and w.isVisible():
        assert time.monotonic() < end
        QTest.qWait(20)
    record, _ = read_part(path)
    assert len(record["model"]["bodies"]) == 2


def test_reopen_four_rounds_in_new_worker_and_continue_modeling(window, monkeypatch, tmp_path):
    original_pid = window.kernel.process.pid
    for step in range(4):
        snapshot = window.history.snapshot
        if step == 2:
            i, = [i for i, e in enumerate(snapshot["boundary_refs"]) if e and e["kind"] == "line"
                  and all(abs(p[0]) < 1e-6 and abs(p[1]-60) < 1e-6 for p in e["points"])]
            key = snapshot["topology_keys"]["edge"][i]
        else:
            axis, offset = [(2, 10), (0, 100), None, (2, 0)][step]
            face, = [f for f in snapshot["faces"] if f["planar"]
                     and abs(f["frame"]["o"][axis] - offset) < 1e-6
                     and abs(f["frame"]["u"][axis]) + abs(f["frame"]["v"][axis]) < 1e-6]
            key = snapshot["topology_keys"]["face"][face["index"]]
        window.part_selection.restore([(key, None)])
        window.start_feature("EdgeFillet")
        window.panel.ok.click()
        ready(window)
        assert window.panel is None
    window.viewport.set_view("iso")
    window.viewport.camera.parallel_scale = 46
    window.viewport.redraw()
    path = tmp_path / "Plate R1.watPart"
    save(window, monkeypatch, path)
    assert window.close()
    QApplication.processEvents()

    w = ViewerWindow()
    w.show()
    try:
        ready(w)
        assert w.kernel.process.pid != original_pid
        w.open_action.trigger()
        ready(w)
        assert w.history.session.path == path, w.rebuild_warning.message.text()
        assert len(w.history.session.operations) == 4 and not w.history.undo_stack
        assert w.history.snapshot["metrics"]["face_count"] == 35
        assert w.history.snapshot["metrics"]["volume"] == pytest.approx(58691.669, abs=.001)
        assert w.rebuild_warning.isVisible() and not w.rebuild_warning.error
        assert "EdgeFillet.4" in w.rebuild_warning.message.text()
        if folder := os.environ.get("WATCAD_GUI_ARTIFACTS"):
            Path(folder).mkdir(exist_ok=True, parents=True)
            shutil.copyfile(path, Path(folder) / path.name)
            assert w.grab().save(str(Path(folder) / "plate-open.png"))
        w.start_feature("Pad", w.history.document.features[0]["id"])
        w.panel.length.setValue(12)
        w.evaluate_feature(True)
        ready(w)
        assert w.history.document.features[0]["length"] == 12 and w.history.dirty
        assert w.history.snapshot["metrics"]["face_count"] == 35
    finally:
        w.confirm_discard = lambda: True
        w.close()
        QApplication.processEvents()
