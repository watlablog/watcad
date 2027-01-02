"""Window recording and CAD locks without a desktop, native encoder or OpenGL."""
import sys
from types import SimpleNamespace

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QDialog, QFileDialog
import pytest

from test_mechanism_workbench import empty_window, window
from watcad.video.model import CameraPose
from watcad.video.encoder import VideoEncoder
from watcad.video.manual import ManualCapture


@pytest.fixture
def panel(window, monkeypatch, tmp_path):
    w = window
    image = QImage(160, 90, QImage.Format_RGB32)
    image.fill(0xff004466)

    class Scene:
        def __init__(self, w, path):
            self.live = True

        def start(self):
            pass

        def seek(self, *args):
            assert self.live

        def frame(self, width, height):
            return image.scaled(width, height)

        def restore(self):
            self.live = False

    scene = SimpleNamespace(VideoScene=Scene, scene_settings=lambda w: dict(mode="product", display={}),
                            manual_frame=lambda *a, **kw: image, camera_pose=lambda w: CameraPose(),
                            can_loop=lambda *args: False, motion_times=lambda *args: None)
    monkeypatch.setitem(sys.modules, "watcad.video.scene", scene)
    monkeypatch.setattr("watcad.video.scene", scene, raising=False)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(tmp_path / "test.mp4"), ""))
    monkeypatch.setattr(VideoEncoder, "start", lambda *args: None)
    monkeypatch.setattr(VideoEncoder, "cancel", lambda self: self.cancelled.emit())
    monkeypatch.setattr(VideoEncoder, "finish", lambda self: self.finished.emit("ok.mp4"))
    w.show()
    w.video.action.trigger()
    p = w.video.panel
    assert p.isVisible() and not p.auto
    yield p
    if w.video.panel:
        if p.running:
            p.stop()
        p.reject()


def test_keys_and_saved_tree_reopen(window, panel):
    w, p = window, panel
    p.tabs.setCurrentIndex(1)
    assert p.keys and p.table.rowCount() == 1, p.message.text()
    p.time.setValue(4)
    p.add.click()
    assert p.table.rowCount() == 2
    p.time.setValue(2)
    p.transition.setCurrentText("Orbit")
    p.angle.setValue(-360)
    p.update_key.click()
    assert p.keys[-1].angle == -360
    p.remove.click()
    assert p.table.rowCount() == 1
    p.name.setText("Saved view")
    p.ok.click()
    assert not w.video.panel, p.message.text()
    path, = w.history.document.camera_paths
    assert path.name == "Saved view"
    row = w.items["camera_path", path.id]
    w.tree.itemDoubleClicked.emit(row, 0)
    q = w.video.panel
    assert q.original == path
    q.ok.click()
    assert len(w.history.document.camera_paths) == 1
    w.undo()
    assert not w.history.document.camera_paths


def test_manual_locks_and_private_windows(window, panel, monkeypatch):
    w, p = window, panel
    p.run()
    assert p.running and not w.can_switch(), p.message.text()
    p.stop()
    assert w.can_switch() and not w.history.document.camera_paths
    p.source.setCurrentIndex(2)
    p.run()
    assert p.running and w.can_switch()
    capture = ManualCapture(w, p, True)
    try:
        protected = QDialog(w)
        protected.show()
        assert capture.surfaces() is None
        protected.close()
        assert capture.surfaces() == []
        picker = QFileDialog(w)
        picker.setOption(QFileDialog.DontUseNativeDialog)
        picker.show()
        assert capture.surfaces() is None
        picker.close()
        with monkeypatch.context() as patch:
            patch.setattr(w, "ai_dock", SimpleNamespace(isVisible=lambda: True))
            assert capture.surfaces() is None
        assert capture.surfaces() == []
        assert not capture.frame([]).isNull()
    finally:
        capture.close()
        p.stop()
    assert not w.history.document.camera_paths


def test_preview_export_and_cancel_are_reversible(window, panel):
    w, p = window, panel
    p.tabs.setCurrentIndex(1)
    p.preview.click()
    assert w.busy and p.running and p.screen.isVisible(), p.message.text()
    assert not w.history.document.camera_paths
    p.stop()
    assert not w.busy and not p.running and p.preview_scene is None and w.can_switch()
    p.run()
    assert w.busy and p.running and len(w.history.document.camera_paths) == 1
    p.reject()
    assert w.can_switch() and not p.running and w.workspace.isEnabled()
    p.run()
    assert len(w.history.document.camera_paths) == 1
    p.job.encoder.failed.emit("Test error")
    assert w.can_switch() and not p.running and p.message.text() == "Test error"
    w.video.action.trigger()
    assert not w.video.panel
