"""Agg worker snapshots and a Qt offscreen widget with mocked file dialogs."""

import os
import struct
import subprocess
import sys
import textwrap

import numpy as np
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
        view.set_result([a, b])
        assert view.caption.text() == "Figure 1 / 2" and not view.prev.isEnabled()
        view.next.click()
        canvas = view.canvas
        assert canvas is view.canvases[1] and view.canvases[0].image == a
        canvas.setFixedSize(300, 225)
        canvas.reset()
        assert canvas.image == b and canvas.scale == .25
        assert view.prev.isEnabled() and not view.next.isEnabled()
        view.full.click()
        assert canvas.scale == 1.
        point = QPointF(30, 42)
        original = (point - canvas.offset) / canvas.scale
        canvas.wheelEvent(SimpleNamespace(position=lambda: point,
                                        modifiers=lambda: Qt.ControlModifier,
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
        view.scroll.viewport().resize(312, 300)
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
        assert view.previous_run.isHidden() and view.canvas.image == a
    """)


def test_worker_images_follow_publish_and_show_order_and_round_trip(tmp_path):
    from contextlib import closing
    import sqlite3

    from watcad.pyscript import library
    from watcad.pyscript.snapshot import Snapshot, plot_bytes, read_report
    from test_pyscript_worker import _invoke

    source = """
import numpy as np
import sys
array = np.array([[[1, 2, 3], [4, 5, 6]]], np.uint8)
wcad.publish_image(array[:, ::-1])
array[:] = 255
assert "matplotlib.pyplot" not in sys.modules
import matplotlib.pyplot as plt
plt.figure(figsize=(1, 1), facecolor="red")
plt.show()
plt.figure(figsize=(1, 1), facecolor="blue")
wcad.publish_image(np.array([[[1, 0.5, 0.0, 0.25]]], np.float32))
wcad.publish_image(np.array([[[0, 0, 254, 64]]], np.uint8))
wcad.publish_image(np.full((70, 1, 3), 0.5, dtype=np.float64))
assert "PySide6" not in sys.modules
"""
    run, line = _invoke(tmp_path, source)
    assert run.returncode == 0 and not line, run.stderr
    out = tmp_path / "ipc"
    images = read_figures(out)
    assert len(images) == 6
    assert [im.pixelColor(0, 0).getRgb() for im in images] == [
        (4, 5, 6, 255), (255, 0, 0, 255), (255, 128, 0, 64), (0, 0, 254, 64),
        (128, 128, 128, 255), (0, 0, 255, 255)]
    assert images[0].pixelColor(1, 0).getRgb() == (1, 2, 3, 255)
    assert images[4].pixelColor(0, 69).getRgb() == (128, 128, 128, 255)
    saved = Snapshot().saved(source, read_report(out), run.stdout, plot_bytes(images), .5)
    scripts = library.ScriptLibrary()
    uid = scripts.add_script(scripts.add_folder(), "Mixed", source, keep_results=True, result=saved)
    with closing(sqlite3.connect(":memory:")) as db:
        for sql in library.SCHEMA:
            db.execute(sql)
        library.write(db, scripts)
        assert library.read(db).items[uid].result == saved


@pytest.mark.parametrize(("data", "reason"), [
    (None, "shape"), (np.zeros((2, 3)), "shape"),
    (np.zeros((1, 2, 2)), "shape"), (np.zeros((0, 1, 4)), "4096"),
    (np.broadcast_to(1., (4097, 1, 3)), "4096"),
    (np.zeros((1, 1, 3), dtype=bool), "uint8"),
    (np.zeros((1, 1, 3), dtype=np.int32), "uint8"),
    (np.full((1, 1, 3), np.nan), "finite"), (np.full((1, 1, 3), np.inf), "finite"),
    (np.full((1, 1, 3), -0.001), "between"), (np.full((1, 1, 4), 1.001), "between"),
])
def test_publish_image_rejects_invalid_input_before_writing(tmp_path, data, reason):
    from watcad.pyscript.api import ScriptAPI

    with pytest.raises(ValueError, match=reason):
        ScriptAPI(tmp_path).publish_image(data)
    assert not (tmp_path / "plots.rgba").exists()


def test_agg_and_image_budget_is_shared(tmp_path):
    _isolated(tmp_path, """
        import numpy as np
        from pathlib import Path
        from watcad.pyscript.api import ScriptAPI
        api = ScriptAPI(Path.cwd(), capture_plots=True)
        import matplotlib.pyplot as plt
        for _ in range(9):
            api.publish_image(np.zeros((1, 2, 3), np.uint8))
        plt.figure(figsize=(1, 1))
        plt.show()
        try:
            api.publish_image(np.zeros((1, 2, 3), np.uint8))
        except ValueError as error:
            assert "10 figures" in str(error)
        else:
            raise AssertionError("eleventh figure accepted")
        api._finish()
    """)
    assert len(read_figures(tmp_path)) == 10


def test_image_bytes_checked_before_conversion(tmp_path, monkeypatch):
    from watcad.pyscript.api import ScriptAPI

    api = ScriptAPI(tmp_path)
    monkeypatch.setattr("watcad.pyscript.figures._MAX_BYTES", 16)
    api.publish_image(np.ones((2, 2, 3), np.float32))
    with pytest.raises(ValueError, match="64 MiB"):
        api.publish_image(np.ones((1, 1, 3), np.uint8))
    api._finish()
    assert len(read_figures(tmp_path)) == 1
