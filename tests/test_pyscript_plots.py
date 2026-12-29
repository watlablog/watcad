"""Agg worker snapshots and a Qt offscreen widget with mocked file dialogs."""

import os
import struct
import subprocess
import sys
import textwrap

import pytest

from watcad.pyscript.figures import open_artifact, read_figures


pytest.importorskip("PySide6")


def _isolated(tmp_path, code):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", MPLBACKEND="Agg",
               MPLCONFIGDIR=str(tmp_path), XDG_CACHE_HOME=str(tmp_path),
               OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="1")
    subprocess.run([sys.executable, "-I", "-c", textwrap.dedent(code)],
                   cwd=tmp_path, env=env, check=True, timeout=45)


def test_capture_open_figures_and_multiple_shows(tmp_path):
    _isolated(tmp_path, """
        import sys
        from pathlib import Path
        from watcad.pyscript.figures import install_capture
        finish = install_capture(Path.cwd())
        assert "matplotlib" not in sys.modules
        import matplotlib.pyplot as plt
        first = plt.figure(figsize=(3, 2), dpi=100, facecolor="red")
        plt.plot([1, 2])
        plt.savefig("direct.png")
        plt.figure(figsize=(2, 1), dpi=200)
        plt.show()
        assert not plt.get_fignums() and first.dpi == 100
        plt.figure(figsize=(1, 1))
        plt.close()
        plt.figure(figsize=(2, 2))
        plt.show(block=False)
        plt.figure(figsize=(3, 1), facecolor="blue")
        finish()
        assert not any(name.startswith("PySide") for name in sys.modules)
    """)
    assert (tmp_path / "direct.png").read_bytes().startswith(b"\x89PNG")
    images = read_figures(tmp_path)
    assert [(img.width(), img.height()) for img in images] == [
        (540, 360), (400, 200), (360, 360), (540, 180)]
    assert images[0].pixelColor(0, 0).name() == "#ff0000"
    assert images[-1].pixelColor(0, 0).name() == "#0000ff"


@pytest.mark.parametrize("data", [
    b"\x00", struct.pack(">II", 1, 1), struct.pack(">II", 0, 100),
    struct.pack(">II", 1, 4097), bytes(8) + b"extra",
    (struct.pack(">II", 1, 1) + bytes(4)) * 11 + bytes(8),
])
def test_reject_broken_or_oversized_plot_stream(tmp_path, data):
    (tmp_path / "plots.rgba").write_bytes(data)
    with pytest.raises(ValueError):
        read_figures(tmp_path)


def test_no_links_and_no_oversized_output(tmp_path):
    assert read_figures(tmp_path) == []
    path = tmp_path / "art"
    path.write_bytes(bytes(8))
    (tmp_path / "plots.rgba").symlink_to(path)
    with pytest.raises(OSError):
        read_figures(tmp_path)
    with pytest.raises(ValueError):
        open_artifact(tmp_path, "../art", 8)
    with pytest.raises(ValueError):
        open_artifact(tmp_path, "art", 4)
    (tmp_path / "other").hardlink_to(path)
    with pytest.raises(ValueError):
        open_artifact(tmp_path, "art", 8)


def test_offscreen_navigation_zoom_pan_previous_and_save(tmp_path):
    _isolated(tmp_path, """
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QImage
        from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
        from watcad.pyscript.plots import PlotViewer

        app = QApplication(["plots", "-platform", "offscreen"])
        assert app.platformName() == "offscreen"
        a = QImage(640, 200, QImage.Format.Format_RGBA8888)
        b = QImage(1200, 900, QImage.Format.Format_RGBA8888)
        a.fill(Qt.GlobalColor.red)
        b.fill(Qt.GlobalColor.blue)
        view = PlotViewer()
        canvas = view.canvas
        canvas.setFixedSize(300, 225)
        view.set_result([a, b])
        assert view.caption.text() == "Figure 1 / 2" and not view.prev.isEnabled()
        view.next.click()
        assert canvas.image == b and canvas.scale == .25
        assert view.prev.isEnabled() and not view.next.isEnabled()
        view.full.click()
        assert canvas.scale == 1.
        point = QPointF(30, 42)
        original = (point - canvas.offset) / canvas.scale
        canvas.wheelEvent(SimpleNamespace(position=lambda: point,
                                        angleDelta=lambda: QPointF(0, 120),
                                        accept=lambda: None))
        assert canvas.scale > 1 and (point - canvas.offset) / canvas.scale == original
        original = QPointF(canvas.offset)
        mouse = SimpleNamespace(position=lambda: point, button=lambda: Qt.LeftButton)
        canvas.mousePressEvent(mouse)
        point = QPointF(50, 42)
        canvas.mouseMoveEvent(mouse)
        canvas.mouseReleaseEvent(mouse)
        assert canvas.offset.x() == original.x() + 20
        view.fit.click()
        assert canvas.scale == .25
        assert canvas.grab().toImage().pixelColor(50, 50).name() == "#0000ff"
        view.set_result([])
        assert canvas.image == b and not view.previous_run.isHidden()
        name = str(Path.cwd() / "new")
        with patch.object(QFileDialog, "getSaveFileName", return_value=(name, "")), \\
                patch.object(QMessageBox, "warning", side_effect=AssertionError):
            view.save.click()
            image = QImage(name + ".png")
            assert image.size() == b.size() and image.pixelColor(0, 0).name() == "#0000ff"
            with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
                view.set_result([a])
                view.save.click()
                assert QImage(name + ".png").size() == b.size()
        assert view.previous_run.isHidden() and canvas.image == a
    """)
