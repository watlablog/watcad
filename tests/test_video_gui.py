"""Native video smoke. Requires the operator's permission and isolated sample tabs."""
from pathlib import Path
import os
from time import monotonic

import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog

from test_documents_gui import window
from test_file_gui import ready
from test_samples_gui import open_sample
from watcad import samples
from watcad.video.encoder import _verify_mp4


def _until(predicate, panel):
    deadline = monotonic()+40
    while not predicate():
        QTest.qWait(25)
        assert monotonic() < deadline, panel.message.text()


def _illustration(widget, title):
    if folder := os.getenv("WATCAD_VIDEO_ARTIFACTS"):
        # Only the example widget, never the desktop.
        path = Path(folder)/f"{title}.png"
        assert widget.grab().save(str(path))


def _export(panel, target, monkeypatch):
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    panel.size_box.setCurrentIndex(3)
    panel.width_box.setValue(640)
    panel.height_box.setValue(360)
    panel.codec.setCurrentText("MPEG-4")
    panel.run()
    assert panel.running, panel.message.text()


@pytest.mark.parametrize("sample", samples.UTILITIES, ids=lambda item: item.title)
def test_gallery_reveals_and_previews_each_saved_path(window, sample):
    w = window
    original = sample.path.read_bytes()
    open_sample(w, sample)
    doc = w.video.doc
    assert doc.camera_paths and not w.video.panel
    tree, rows = w.scripts.widgets(w.video.owner)
    first = tree.currentItem()
    assert first.text(0) == doc.camera_paths[0].name
    assert first.parent().text(0) == "Camera Paths" and first.parent().isExpanded()
    assert tree.viewport().rect().intersects(tree.visualItemRect(first))
    if sample == samples.BEAM_CAMERA:
        assert w.active_simulation.scene.mode == "setup"
    if w.active_motion:
        assert not w.active_motion.playback.active
    for path in doc.camera_paths:
        row = next(row for key, row in rows.items() if key[:2] == ("camera_path", path.id))
        tree.setCurrentItem(row)
        tree.itemDoubleClicked.emit(row, 0)
        p = w.video.panel
        assert p.path() == path and not p.running
        p.preview.click()
        assert p.running and p.screen and p.screen.isVisible(), p.message.text()
        p.stop()
        p.reject()
    assert not w.manager.active.dirty and sample.path.read_bytes() == original


def test_real_sample_automatic_preview_and_export(window, tmp_path, monkeypatch):
    w = window
    for title, sample in (("panel", samples.PRODUCTS[0]), ("fan", samples.INCLINED_FAN),
                          ("crank", samples.SLIDER_CRANK), ("beam", samples.BEAM_SIMULATION)):
        open_sample(w, sample)
        if w.active_simulation:
            c = w.active_simulation.scene.controls
            c.field.setCurrentText("Uz [mm]")
            c.reference.setChecked(True)
            c.scale.setValue(20)
        w.video.action.trigger()
        p = w.video.panel
        p.tabs.setCurrentIndex(1)
        assert len(p.keys) == 1, p.message.text()
        p.name.setText(dict(panel="Fan overview", fan="Fan spin", crank="Piston travel",
                            beam="Beam deflection")[title])
        if title == "panel":
            w.viewport.camera.parallel_scale *= .9
            w.viewport.redraw()
            QTest.qWait(60)
            p.time.setValue(2)
            p.transition.setCurrentText("Hold")
            p.add.click()
            p.time.setValue(3)
            p.transition.setCurrentText("Orbit")
            p.angle.setValue(60)
            p.add.click()
            assert len(p.keys) == 3, p.message.text()
        if title == "beam":
            p.scale.setValue(0)
            p.time_only.setChecked(True)
            p.update_key.click()
            p.time.setValue(4)
            p.scale.setValue(20)
            p.transition.setCurrentText("Hold")
            p.add.click()
            assert [k.scale for k in p.keys] == [0.,20.]
        if title in ("fan","crank"):
            assert p.loop.isChecked() and p.speed.value() == .6, p.message.text()
        QTest.qWait(200)
        if title == "panel":
            _illustration(p, title)
        p.slider.setValue(81)
        QTest.qWait(200)
        assert p.screen is not None, p.message.text()
        if title != "panel":
            _illustration(p.screen, title)
        p.clear_preview()
        p.preview.click()
        assert p.running, p.message.text()
        p.stop()
        assert w.can_switch()
        p.fps.setCurrentText("24 fps" if title in ("panel","beam") else "30 fps")
        if title in ("fan","crank"):
            p.duration.setValue(.5)
        dest = tmp_path/f"{title}.mp4"
        _export(p, dest, monkeypatch)
        _until(lambda: not p.running, p)
        assert p.message.text().startswith("Saved"), p.message.text()
        _verify_mp4(dest, "MPEG-4", p.path().frames)
        p.accept()
        assert len(w.video.doc.camera_paths) == 1
        w.undo()
        assert not w.video.doc.camera_paths
        w.redo()
        assert len(w.video.doc.camera_paths) == 1


def test_real_manual_navigation_window_and_tab_switch(window, tmp_path, monkeypatch):
    w = window
    open_sample(w, samples.PARTS[4])
    other = w.active_key
    open_sample(w, samples.PARTS[2])
    key = w.active_key
    w.video.action.trigger()
    p = w.video.panel
    for i in (0, 1, 2):
        p.source.setCurrentIndex(i)
        p.duration.setValue(2. if i == 2 else 1.)
        if i == 1:
            def drag():
                region = p.region
                start = QPoint(region.width() // 4, region.height() // 4)
                end = start * 3
                QTest.mousePress(region, Qt.LeftButton, pos=start)
                QTest.mouseMove(region, end)
                QTest.mouseRelease(region, Qt.LeftButton, pos=end)

            QTimer.singleShot(50, drag)
            p.select.click()
            assert w.can_switch() and p.crop
            assert all(abs(x-y) < .01 for x, y in zip(p.crop, (.25, .25, .75, .75)))
            QTimer.singleShot(50, w.escape)
            p.select.click()
            assert w.can_switch() and p.crop and p.isVisible()
        dest = tmp_path/f"manual{i}.mp4"
        _export(p, dest, monkeypatch)
        _until(lambda: not p.running or p.bar.value() >= 1, p)
        assert p.running, p.message.text()
        if i == 2:
            w.activate_document(other)
            assert w.active_key == other
            w.menus["View"].popup(w.mapToGlobal(w.rect().center()))
            QTest.qWait(80)
            w.menus["View"].close()
            w.activate_document(key)
            w.material_action.trigger()
            QTest.qWait(80)
            assert w.material_dialog in p.job.capture.surfaces()
            w.escape()
            assert w.material_dialog is None and p.running
        else:
            assert not w.can_switch()
            w.viewport.rotate(4, 8)
            w.viewport.redraw()
        _until(lambda: not p.running, p)
        assert p.message.text().startswith("Saved"), p.message.text()
        _verify_mp4(dest, "MPEG-4", 60 if i == 2 else 30)
        assert not w.video.doc.camera_paths
    p.reject()


def test_motion_while_recording_and_after_saving_camera(window, tmp_path, monkeypatch):
    w = window
    open_sample(w, samples.SLIDER_CRANK)
    w.video.action.trigger()
    p = w.video.panel
    p.duration.setValue(2)
    _export(p, tmp_path / "playback.mp4", monkeypatch)
    _until(lambda: not p.running or p.bar.value() >= 1, p)
    assert p.running and not w.can_switch()
    actions = w.benches.motion.actions
    assert actions["playback"].isEnabled() and not actions["compute"].isEnabled()
    actions["playback"].trigger()
    playback = w.active_motion.playback
    assert playback.active
    playback.repeat.setChecked(True)
    playback.play.click()
    _until(lambda: playback.index > 0, p)
    p.stop()
    _until(lambda: not p.running, p)
    assert p.message.text().startswith("Saved")
    p.tabs.setCurrentIndex(1)
    p.ok.click()
    assert w.video.panel is None and w.video.doc.camera_paths
    playback.seek(5)
    assert playback.active and playback.index == 5
    playback.close()

    path, = w.video.doc.camera_paths
    folder = tmp_path / "CrankCam"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(folder), ""))
    w.files.save()
    ready(w)
    target = folder / "CrankCam.watSim"
    assert w.active_motion.doc.path == target
    assert w.files.close_document(w.active_key)
    w.files.open_paths([target])
    ready(w)
    tab = w.active_motion
    assert tab.doc.camera_paths == (path,)
    row = tab.tree.rows["camera_path", path.id, None]
    tab.tree.itemDoubleClicked.emit(row, 0)
    p = w.video.panel
    assert p.path() == path
    p.preview.click()
    assert p.running, p.message.text()
    p.stop()
    p.reject()


def test_beam_setup_and_mesh_preview_and_export(window, tmp_path, monkeypatch):
    w = window
    open_sample(w, samples.BEAM_SIMULATION)
    scene = w.active_simulation.scene
    for mode in ("setup", "mesh"):
        scene.controls.modes[mode].click()
        assert scene.mode == mode
        w.video.new_path()
        p = w.video.panel
        assert p.path().mode == mode
        p.duration.setValue(.2)
        p.slider.setValue(1)
        QTest.qWait(150)
        assert p.screen and p.screen.isVisible(), p.message.text()
        target = tmp_path / f"{mode}.mp4"
        _export(p, target, monkeypatch)
        _until(lambda: not p.running, p)
        assert p.message.text().startswith("Saved"), p.message.text()
        _verify_mp4(target, "MPEG-4", 6)
        assert scene.mode == mode
        p.reject()
