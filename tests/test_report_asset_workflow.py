"""Owner-scoped report tabs, isolated from the real viewport, dialogs and clipboard."""
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

from test_pyscript_controller import add_part, make_window
from watcad.reports import images
from watcad.reports.asset_manager import AssetManager


@pytest.fixture(scope="module")
def app():
    app = QApplication.instance() or QApplication(["asset-workflow-test", "-platform", "offscreen"])
    assert app.platformName() == "offscreen"
    return app


@pytest.fixture
def window(app, monkeypatch):
    w = make_window(monkeypatch)
    monkeypatch.setattr(AssetManager, "show", lambda self: None)
    monkeypatch.setattr(AssetManager, "raise_", lambda self: None)
    for cls, attr in ((QFileDialog, "getOpenFileName"), (QFileDialog, "getSaveFileName"),
                      (QFileDialog, "getOpenFileNames"), (QFileDialog, "getExistingDirectory"),
                      (QMessageBox, "question"), (QInputDialog, "getText"), (QInputDialog, "getItem")):
        monkeypatch.setattr(cls, attr, lambda *a, **kw: pytest.fail("Unexpected dialog"))
    yield w
    assert not w.isVisible()
    for key, manager in list(w.reports.dialogs.items()):
        assert not manager.isVisible()
        w.reports._close_manager(key)
    for page in w.reports.pages.values():
        assert not page.isVisible()
        page.timer.stop()
    w.deleteLater()
    app.processEvents()


def test_scratch_batch_import_then_add_to_tree(window, tmp_path, monkeypatch):
    controller = window.reports
    page = controller.new_temporary()
    assert not page.uid and not page.owner
    first = tmp_path / "A[1].png"
    second = tmp_path / "B.png"
    first.write_bytes(images.png_rgba(19, 7, bytes(19 * 7 * 4)))
    second.write_bytes(b"not a png")
    warnings = []
    monkeypatch.setattr(page, "warning", warnings.append)
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(p)) for p in (first, second)])
    page.code.insertFromMimeData(data)
    assert len(warnings) == 1 and not page.assets and not page.code.toPlainText()
    second.write_bytes(first.read_bytes())
    page.code.insertFromMimeData(data)
    assert len(page.assets) == 2 and len(page.draft().usages) == 2
    assert all(a.source == "File" for a in page.assets.values())
    assert page.code.toPlainText().startswith(r"![A\[1\].png]")
    page.code.undo()
    assert not page.code.toPlainText()
    page.code.redo()
    assert len(page.draft().usages) == 2
    controller.assets(page)
    dlg = controller.dialogs[id(page)]
    assert len(dlg.snapshot.assets) == 2
    ws = add_part(window)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: (a[3][0], True))
    assert controller.apply(page)
    assert id(page) not in controller.dialogs
    assert page.owner is ws.history and not page.pending
    lib = ws.history.document.reports
    assert len(lib.assets) == 2 and len(lib.items[page.uid].usages) == 2


def test_clipboard_precedence_and_temporary_manager_ownership(window):
    ws = add_part(window)
    controller = window.reports
    page = controller.new_temporary()
    assert page.owner is ws.history
    data = QMimeData()
    image = QImage(10, 12, QImage.Format_RGBA8888)
    image.fill(0)
    data.setImageData(image)
    data.setText("unrelated clipboard text")
    page.code.insertFromMimeData(data)
    assert "unrelated" not in page.code.toPlainText()
    uid, = page.assets
    assert page.assets[uid].source == "Clipboard"
    controller.assets(page)
    dlg = controller.dialogs[id(page)]
    changed = dlg.snapshot.copy()
    added = changed.add_asset("Extra", *images.from_rgba(1, 1, bytes(4)))
    dlg._commit(changed, "Import image")
    assert set(page.assets) == {uid, added} and not ws.history.document.reports
    assert len(dlg.snapshot.items[page.original.uid].usages) == 1
    del window.documents[ws.key]
    controller.sync()
    assert id(page) not in controller.dialogs
    assert not page.owner and set(page.assets) == {uid, added}


def test_pending_drafts_are_confirmed_and_undoable(window, monkeypatch):
    ws = add_part(window)
    owner, controller = ws.history, window.reports
    page = controller.new_document()
    uid = page.uid
    page.insert_images([("A", images.from_rgba(6, 8, bytes(192)))])
    controller.assets(page)
    manager = controller.dialogs[id(owner)]
    assert not owner.document.reports.assets
    result = manager.snapshot.copy()
    result.add_asset("Extra", *images.from_rgba(2, 1, bytes(8)))
    monkeypatch.setattr(QMessageBox, "exec", lambda *a: QMessageBox.Cancel)
    manager._commit(result, "Import image")
    assert page.pending and not owner.document.reports.assets
    monkeypatch.setattr(QMessageBox, "exec", lambda *a: QMessageBox.Apply)
    manager._commit(result, "Import image")
    assert not page.pending and len(owner.document.reports.assets) == 2
    assert len(owner.document.reports.items[uid].usages) == 1
    owner.undo()
    controller.sync()
    assert not page.code.toPlainText() and not owner.document.reports.assets
    owner.redo()
    controller.sync()
    assert len(page.draft().usages) == 1 and len(owner.document.reports.assets) == 2
    del window.documents[ws.key]
    controller.sync()
    assert not controller.dialogs and not controller.pages


def test_jump_and_replace_skip_examples_and_use_utf16_offsets(window, monkeypatch, tmp_path):
    ws = add_part(window)
    controller = window.reports
    page = controller.new_document()
    page.insert_images([("Photo", images.from_rgba(8, 6, bytes(192)))])
    old, = page.assets
    photo = f"![Photo](asset://{old})"
    source = f"例 💡 `{photo}`\n\n{photo}\n\n{photo}"
    page.code.setPlainText(source)
    assert controller.apply(page)
    controller.assets(page)
    dlg = controller.dialogs[id(ws.history)]
    dlg.refresh([old])
    assert dlg.usages.count() == 2
    dlg.usages.setCurrentRow(1)
    dlg._jump()
    cur = page.code.textCursor()
    assert cur.selectedText() == "asset://" + old
    assert cur.selectionStart() == len(source[:source.rindex("asset://")].encode("utf-16-le")) // 2
    path = tmp_path / "new.png"
    path.write_bytes(images.png_rgba(6, 8, bytes(192)))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args: (args[3][2], True))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    dlg._replace()
    new = dlg.selected()[0].key
    assert old != new
    expected = source[:source.rindex("asset://")] + "asset://" + new + ")"
    assert page.code.toPlainText() == expected
    assert ws.history.document.reports.items[page.uid].source == expected


def test_scratch_manager_cannot_modify_owner_assets(window):
    ws = add_part(window)
    controller = window.reports
    report = controller.new_document()
    report.insert_images([("Original", images.from_rgba(8, 6, bytes(192)))])
    original, = report.assets
    assert controller.apply(report)
    controller.assets(report)
    shared = controller.dialogs[id(ws.history)]
    shared.refresh([original])
    controller.remove(report)
    scratch = controller.new_temporary()
    shared._insert()
    assert controller.active_editor is scratch
    copied, = scratch.assets
    assert copied != original
    controller.assets(scratch)
    private = controller.dialogs[id(scratch)]
    assert list(private.snapshot.assets) == [copied]
    changed = private.snapshot.copy()
    changed.replace_asset(copied, *images.from_rgba(1, 1, bytes(4)))
    private._commit(changed, "Replace")
    assert controller.apply(scratch)
    assert ws.history.document.reports.assets[copied].width == 1
    assert ws.history.document.reports.assets[original].width == 8


@pytest.mark.parametrize("registered", [True, False])
def test_text_undo_restores_an_image_after_explicit_cleanup(window, monkeypatch, registered):
    controller = window.reports
    owner = add_part(window).history
    page = controller.new_document() if registered else controller.new_temporary()
    page.insert_images([("Keep", images.from_rgba(3, 3, bytes(36)))])
    uid, = page.assets
    if registered:
        assert controller.apply(page)
    page.code.selectAll()
    page.code.insertPlainText("Gone")
    controller.assets(page)
    dlg = controller.dialogs[id(owner if registered else page)]
    monkeypatch.setattr(dlg, "_confirm", lambda *a: True)
    monkeypatch.setattr(QMessageBox, "exec", lambda *a: QMessageBox.Apply)
    assert dlg.clean.isEnabled()
    dlg._delete(all_unused=True)
    assert not dlg.library().assets
    page.code.undo()
    assert uid in page.code.toPlainText()
    assert uid in page.library().assets
    assert not owner.document.reports.assets


def test_detach_and_reattach_preserves_originals_and_requires_rebind(window, monkeypatch):
    from watcad.reports.library import unique_id

    ws = add_part(window)
    controller = window.reports
    page = controller.new_document()
    old = page.uid
    page.insert_images([("Original", images.from_rgba(8, 6, bytes(192)))])
    key, = page.assets
    page.code.insertPlainText("\n\n")
    page.insert_reference(unique_id(), ".values", alias="beam")
    assert controller.apply(page)
    stored = page.original
    controller.assets(page)
    controller.detach(page)
    assert not page.uid and not page.owner and not page.bindings[0].target
    assert not controller.dialogs[id(ws.history)].page
    controller.assets(page)
    private = controller.dialogs[id(page)]
    edited = private.snapshot.copy()
    edited.replace_asset(key, *images.from_rgba(1, 1, bytes(4)))
    private._commit(edited, "Replace")
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: (a[3][0], True))
    assert controller.apply(page)
    new = page.original
    lib = ws.history.document.reports
    assert old != new.uid and stored == lib.items[old]
    assert new.usages[0].uid != stored.usages[0].uid
    assert new.usages[0].asset != key and key not in new.source
    assert lib.assets[key].width == 8 and lib.assets[new.usages[0].asset].width == 1
    assert new.bindings[0].alias == "beam" and not new.bindings[0].target
    page.bind("beam", "script", unique_id())
    assert controller.apply(page)
    assert page.original.bindings[0].target and lib.items[old] == stored
