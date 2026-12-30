"""Offscreen widgets. No windows are shown, and all file dialogs are mocks."""
from time import monotonic

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog, QMessageBox

from watcad.reports import asset_manager as ui, images
from watcad.reports.image_dialogs import OptimizeDialog
from watcad.reports.library import Library


def until(test):
    deadline = monotonic() + 5
    while not test():
        QTest.qWait(10)
        assert monotonic() < deadline


@pytest.fixture(scope="module")
def app():
    app = QApplication.instance() or QApplication(["asset-manager-test", "-platform", "offscreen"])
    assert app.platformName() == "offscreen"
    return app


@pytest.fixture
def manager(app, monkeypatch):
    for cls, attr in ((QFileDialog, "getOpenFileName"), (QFileDialog, "getSaveFileName"),
                      (QFileDialog, "getOpenFileNames"), (QFileDialog, "getExistingDirectory"),
                      (QMessageBox, "exec"), (QMessageBox, "question"), (QInputDialog, "getText"),
                      (QInputDialog, "getItem"), (QDialog, "exec")):
        monkeypatch.setattr(cls, attr, lambda *a, **kw: pytest.fail("Unexpected dialog"))
    history = [Library()]
    points = []
    raw = images.png_rgba(3, 2, bytes(24))
    panel = ui.AssetManager(None, lambda: history[-1], lambda lib, label: history.append(lib),
                            points.append, lambda *args: points.append(args),
                            lambda: [("Beam", lambda: raw)], "Tests")
    panel.setAttribute(Qt.WA_DontShowOnScreen)
    try:
        yield panel, history, points
    finally:
        assert not panel.isVisible()
        panel.close()
        panel.deleteLater()
        app.processEvents()


def test_import_insert_preview_unused_and_shared_replace(manager, tmp_path, monkeypatch):
    panel, history, points = manager
    path = tmp_path / "photo.png"
    path.write_bytes(images.png_rgba(40, 20, bytes(3200)))
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a: ([str(path)], ""))
    panel._import()
    uid, = history[-1].assets
    assert panel.selected()[0].key == uid
    until(lambda: not panel.poll.isActive())
    assert "40 × 20" in panel.details.text()
    assert not panel.preview.pixmap().isNull()
    panel.use.click()
    assert points == [uid]
    doc = history[-1].copy()
    folder = doc.add_folder()
    source = f"![part](asset://{uid}){{width=75%}}"
    one = doc.add_document(folder, "First", source + "\n" + source)
    two = doc.add_document(folder, "Second", source)
    history.append(doc)
    panel.refresh()
    assert not panel.delete.isEnabled() and not panel.clean.isEnabled()
    assert panel.usages.count() == 3
    panel.usages.setCurrentRow(1)
    panel._jump()
    assert points[-1] == (one, doc.items[one].usages[1].uid)
    path.write_bytes(images.png_rgba(2, 2, bytes(16)))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args: (args[3][2], True))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    panel.swap.click()
    replacement = panel.selected()[0].key
    assert replacement != uid
    assert history[-1].items[one].source == source + "\n" + source.replace(uid, replacement)
    assert history[-1].items[two].source == source
    assert history[-1].assets[replacement].width == 2 and history[-1].assets[uid].width == 40
    assert history[-2].items[one].source == source + "\n" + source


def test_filter_read_only_copy_and_cleanup(manager, monkeypatch):
    panel, history, _ = manager
    view = panel.model.index(0, 0)
    panel.selection.select(view, QItemSelectionModel.Select)
    assert not panel.rename.isEnabled() and not panel.delete.isEnabled()
    assert panel.duplicate.isEnabled() and not panel.optimize.isEnabled()
    panel.duplicate.click()
    assert len(history[-1].assets) == 1
    assert panel.clean.isEnabled()
    panel.mode.setCurrentIndex(1)
    panel.filter.setCurrentText("Unused")
    assert panel.model.rowCount() == 1
    assert panel.model.data(panel.model.index(0, 2)) == "3 × 2"
    panel.search.setText("abc")
    assert panel.model.rowCount() == 0
    monkeypatch.setattr(panel, "_confirm", lambda *args: False)
    panel.clean.click()
    assert len(history[-1].assets) == 1
    monkeypatch.setattr(panel, "_confirm", lambda *args: True)
    panel.clean.click()
    assert not history[-1].assets


def test_optimization_preview_and_batch(manager, monkeypatch):
    panel, history, _ = manager
    image = images.from_rgba(200, 120, bytes(200 * 120 * 4))
    ids = [history[-1].add_asset("Test", *image) for i in range(2)]
    panel.refresh(ids)
    dialog = OptimizeDialog(panel, history[-1], ids)
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    dialog.mode.setCurrentText("Replace Original")
    dialog.preset.setCurrentText("Custom")
    dialog.width.setValue(100)
    until(dialog.start.isEnabled)
    assert "100 × 60" in dialog.right.text()
    assert "200 × 120" in dialog.left.text()
    monkeypatch.setattr(QMessageBox, "exec", lambda *args: QMessageBox.Apply)
    dialog.start.click()
    until(lambda: dialog.changes is not None)
    assert dialog.result() == QDialog.Accepted and not dialog.isVisible()
    assert all(a.width == 100 for a in dialog.changes.library.assets.values())
    assert all(a.width == 200 for a in history[-1].assets.values())


def test_properties_and_qimage_preserve_pixels(manager, monkeypatch):
    panel, history, _ = manager
    image = QImage(12, 7, QImage.Format_RGBA8888)
    image.fill(Qt.GlobalColor.transparent)
    data = images.from_qimage(image)
    assert image == QImage.fromData(data.data).convertToFormat(QImage.Format_RGBA8888)
    uid = history[-1].add_asset("Image", *data)
    asset = history[-1].assets[uid]
    monkeypatch.setattr(QDialog, "exec", lambda self: QDialog.Accepted)
    attrs = '{width=72% align=center caption="A and B"}'
    assert ui.image_properties(panel, asset, r"\[x\]", attrs) == (r"\[x\]", attrs)
    assert asset.blob.size == len(data.data)


def test_refresh_during_review_does_not_clobber_newer_changes(manager, monkeypatch):
    panel, history, _ = manager
    uid = history[-1].add_asset("First", *images.from_rgba(20, 10, bytes(800)))
    panel.refresh([uid])
    errors = []
    monkeypatch.setattr(QMessageBox, "exec", lambda prompt: errors.append(prompt.text()))

    def nested():
        reviewed = panel.snapshot.copy()
        reviewed.remove_asset(uid)
        changed = history[-1].copy()
        changed.add_asset("Second", *images.from_rgba(1, 2, bytes(8)))
        history.append(changed)
        panel.refresh()
        panel._commit(reviewed, "Delete")

    panel._execute(nested)
    assert "document changed" in errors[0]
    assert len(history[-1].assets) == 2 and uid in history[-1].assets
