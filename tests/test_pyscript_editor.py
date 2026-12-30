"""Qt widgets without a native window, desktop input, CAD renderer or AI access."""

from dataclasses import replace
from pathlib import Path
import re
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox

from watcad.pyscript import editor as ui
from watcad.pyscript.binding import Binding


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["script-editor-test", "-platform", "offscreen"])


def until(condition, timeout=10):
    end = monotonic() + timeout
    while not condition():
        assert monotonic() < end, "Timed out waiting for script"
        QTest.qWait(10)


@pytest.fixture
def editor(app, monkeypatch):
    parent = QMainWindow()
    parent.setAttribute(Qt.WA_DontShowOnScreen)
    parent.manager = SimpleNamespace(active=None)
    panel = ui.ScriptEditor(parent)
    panel.setAttribute(Qt.WA_DontShowOnScreen)
    for container, attr in [(QFileDialog, "getSaveFileName"), (QFileDialog, "getOpenFileName"),
                            (QFileDialog, "getExistingDirectory"), (QMessageBox, "exec"),
                            (QMessageBox, "question"), (QMessageBox, "warning")]:
        monkeypatch.setattr(container, attr, lambda *a, **kw: pytest.fail("Unexpected dialog"))
    try:
        yield panel
    finally:
        panel.runner.stop()
        until(lambda: not panel.runner.running)
        assert not parent.isVisible() and not panel.isVisible()
        panel.folders.cleanup()
        parent.deleteLater()
        app.processEvents()


def test_external_code_needs_individual_approval_even_after_edit_or_export(editor, monkeypatch, tmp_path):
    consent = Mock(side_effect=[False, True, False, True, False])
    monkeypatch.setattr(ui, "_choice", consent)
    editor.code.insertPlainText("print(7)")
    run = Mock()
    monkeypatch.setattr(editor.runner, "start", run)
    editor.run()
    assert not run.called and not editor.policy.explained
    for _ in range(2):
        editor.run()
        editor._finished("Completed", [], 0)
    assert editor.policy.explained and run.call_count == consent.call_count == 2
    data = QMimeData()
    data.setText("\nprint(8)")
    editor.code.insertFromMimeData(data)
    editor.code.undo()
    editor.code.redo()
    editor.code.selectAll()
    editor.run(selected=True)
    assert consent.call_count == 3 and run.call_count == 2
    assert "selected code" in consent.call_args.args[2]
    editor.run()
    editor._finished("Completed", [], 0)
    assert run.call_count == 3
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(tmp_path / "script"), ""))
    assert editor.export_script() and editor.policy.external
    editor.run()
    assert consent.call_count == 5 and run.call_count == 3
    editor.new_script()
    assert not editor.policy.needs_confirmation
    assert not editor.selection.isEnabled()


def test_import_export_and_buffer_cancel(editor, tmp_path, monkeypatch):
    path = tmp_path / "日本語.py"
    path.write_text("print(42)")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(path), ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(path), ""))
    editor.import_script()
    assert editor.policy.external and editor.code.toPlainText() == "print(42)"
    assert not editor.runner.running and not editor.code.document().isModified()
    editor.code.selectAll()
    revised = "print('結果')"
    editor.code.insertPlainText(revised)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Cancel)
    editor.new_script()
    assert editor.code.toPlainText() == revised
    assert not editor.confirm_exit()
    monkeypatch.setattr(ui, "_choice", lambda *a: False)
    assert not editor.export_script()
    assert path.read_text() == "print(42)" and editor.code.document().isModified()
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Save)
    monkeypatch.setattr(ui, "_choice", lambda *a: True)
    editor.import_script()
    assert path.read_text() == editor.code.toPlainText() == revised
    assert not editor.code.document().isModified()
    assert editor.policy.external and editor.output.toPlainText() == ""


def test_run_selection_highlights_original_line_and_restores_controls(editor):
    editor.policy.explained = True
    editor.code.insertPlainText("print('never')\n\n    raise RuntimeError('bad')")
    editor.run(selected=True)
    assert not editor.runner.running
    editor.code.setTextCursor(editor.code.document().find("    raise RuntimeError('bad')"))
    editor.selection.click()
    assert editor.runner.running and editor.code.isReadOnly() and not editor.new.isEnabled()
    assert not editor.clear.isEnabled()
    assert not editor.indicator.isHidden() and editor.main_stop.isEnabled()
    until(lambda: not editor.runner.running)
    assert editor.state == "Failed" and editor.indicator.isHidden()
    assert "never" not in editor.output.toPlainText()
    assert "RuntimeError: bad" in editor.output.toPlainText()
    assert editor.code.extraSelections()[0].cursor.blockNumber() == 2
    assert editor.new.isEnabled() and not editor.code.isReadOnly()
    assert editor.clear.isEnabled()
    assert editor.code.document().isModified()


def test_real_working_folder_stays_pinned_across_tab_changes(editor, tmp_path, monkeypatch):
    manager = editor.window_owner.manager
    owner = _Document(tmp_path / "active.watSim")
    other = _Document(tmp_path / "other" / "active.watSim")
    editor.window_owner.documents = {1: SimpleNamespace(history=owner), 2: SimpleNamespace(history=other)}
    editor.refresh_documents()
    assert editor.documents.count() == 3 and editor.temp_owner is None
    assert editor.documents.itemText(1) != editor.documents.itemText(2)
    editor.documents.setCurrentIndex(1)
    assert editor.temp_owner is owner and editor.folder == tmp_path
    editor.policy.explained = True
    editor.code.insertPlainText("from pathlib import Path\nPath('v.csv').write_text('new')\nprint(42)")
    editor.run_button.click()
    manager.active = SimpleNamespace(active_info=SimpleNamespace(path=other.path))
    editor.refresh_documents()
    editor.refresh_folder()
    assert editor.folder == tmp_path and not editor.documents.isEnabled()
    editor.hide()
    assert editor.runner.running
    until(lambda: not editor.runner.running)
    assert editor.folder == tmp_path and editor.documents.isEnabled()
    assert (tmp_path / "v.csv").read_text() == "new"
    assert editor.output.toPlainText() == "42\n"
    assert editor.code.toPlainText().endswith("print(42)")
    assert editor.state == "Completed"
    assert editor.transferable() is editor.last_success
    editor.documents.setCurrentIndex(0)
    assert editor.folder == editor.folders.temporary and not editor.policy.explained
    assert editor.transferable() is None and editor.freshness.text() == "Update Required"
    editor.documents.setCurrentIndex(1)
    assert editor.transferable() is editor.last_success
    del editor.window_owner.documents[1]
    editor.refresh_documents()
    editor.refresh_folder()
    assert editor.temp_owner is None and editor.folder == editor.folders.temporary
    assert editor.transferable() is None
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(tmp_path))
    editor.browse.click()
    assert not editor.auto.isChecked() and editor.folder == tmp_path
    editor.auto.click()
    assert editor.folder == editor.folders.temporary


def test_run_approval_does_not_transfer_to_a_different_document(editor, tmp_path, monkeypatch):
    owner = _Document(tmp_path / "Part.watPart")
    editor.window_owner.documents = {1: SimpleNamespace(history=owner)}
    editor.set_temp_owner(owner)
    editor.code.insertPlainText("print('sensitive')")
    start = Mock()
    monkeypatch.setattr(editor.runner, "start", start)

    def close_document_during_prompt(*args):
        editor.window_owner.documents.clear()
        editor.refresh_documents()
        editor.refresh_folder()
        return True

    monkeypatch.setattr(ui, "_choice", close_document_during_prompt)
    editor.run()
    start.assert_not_called()
    assert editor.temp_owner is None and editor.policy.needs_confirmation


def test_stop_hidden_script_and_quit_retry(editor, monkeypatch):
    editor.policy.explained = True
    editor.code.insertPlainText("import time\nwhile True: time.sleep(.05)")
    editor.run()
    until(lambda: editor.state == "Running")
    editor.hide()
    editor.main_stop.click()
    until(lambda: not editor.runner.running)
    assert editor.state == "Cancelled"
    editor.run()
    resume = Mock()
    monkeypatch.setattr(editor.window_owner, "close", resume)
    monkeypatch.setattr(ui, "_choice", Mock(side_effect=[False, True]))
    assert not editor.stop_for_exit() and editor.runner.running
    assert not editor.stop_for_exit()
    until(lambda: resume.called)
    resume.assert_called_once_with()
    assert not editor.runner.running and editor.code.document().isModified()


def test_cancel_then_copy_temporary_outputs_before_exit(editor, tmp_path, monkeypatch):
    temp = editor.folders.temporary
    (temp / "results.csv").write_text("1,2,3")
    monkeypatch.setattr(QMessageBox, "exec", lambda box: box.defaultButton().click())
    monkeypatch.setattr(QMessageBox, "information", Mock())
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", Mock(side_effect=["", str(tmp_path)]))
    assert not editor.confirm_exit()
    assert (temp / "results.csv").read_text() == "1,2,3"
    assert editor.confirm_exit()
    saved, = tmp_path.glob("WATCAD-Output-*/results.csv")
    assert saved.read_text() == "1,2,3" and not temp.exists()


def test_tools_close_all_and_cancel_exit_after_saving_cad(app, tmp_path, monkeypatch):
    pytest.importorskip("pyvistaqt")
    from watcad import ui as cad
    from test_pyscript_controller import add_part, make_window

    # Construct only the real menus and file controller, without any viewport.
    window = make_window(monkeypatch)
    window.files = cad.PartFiles(window)
    window.script_action.trigger()
    panel = window.script_editor
    try:
        assert panel.folder == panel.folders.temporary
        panel.code.insertPlainText("print('keep me')")
        window.script_action.trigger()
        second = window.script_editor
        assert second is not panel and not second.code.toPlainText()
        ws = add_part(window)
        ws.dirty = False
        ws.history.session.path = tmp_path / "part.watPart"
        window.update_title()
        assert panel.folder == panel.folders.temporary
        second.set_temp_owner(ws.history)
        assert second.folder == tmp_path
        window.remove_documents = Mock()
        confirm = Mock(side_effect=[QMessageBox.Cancel, QMessageBox.Discard])
        monkeypatch.setattr(QMessageBox, "question", confirm)
        assert window.files.close_all()
        assert not confirm.called and set(window.scripts.editors()) == {panel, second}
        window.remove_documents.assert_called_once_with([1])
        window.remove_documents.reset_mock()
        ws.dirty = True
        window.confirm_discard = Mock(return_value=QMessageBox.Save)
        window.files.save = Mock()
        assert not window.files.close_all(exiting=True)
        assert not confirm.called
        ws.dirty = False
        window.files.save.call_args.kwargs["after"]()
        assert not window.remove_documents.called and set(window.scripts.editors()) == {panel, second}
        assert panel.code.toPlainText() == "print('keep me')"
        assert window.files.close_all(exiting=True)
        window.remove_documents.assert_called_once_with([1])
        assert not window.scripts.editors()
    finally:
        assert not window.isVisible() and not panel.isVisible()
        panel.folders.cleanup()
        for remaining in window.scripts.editors():
            remaining.folders.cleanup()
        window.files.pool.shutdown(wait=False)
        window.deleteLater()


def test_import_in_a_new_tab_preserves_document_and_previous_code(app, tmp_path, monkeypatch):
    pytest.importorskip("pyvistaqt")
    from test_pyscript_controller import add_part, make_window

    window = make_window(monkeypatch)
    owner = add_part(window).history
    original = window.show_script_editor()
    try:
        original.code.insertPlainText("print('keep me')")
        source = tmp_path / "example.py"
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(source), ""))
        warning = Mock()
        monkeypatch.setattr(QMessageBox, "warning", warning)
        original.import_script()
        warning.assert_called_once()
        assert window.scripts.editors() == (original,)
        source.write_text("print('fresh')")
        original.import_script()
        imported = window.scripts.active_editor
        assert imported is not original and imported.temp_owner is original.temp_owner is owner
        assert original.code.toPlainText() == "print('keep me')" and original.code.document().isModified()
        assert imported.script_name == source.name and imported.code.toPlainText() == source.read_text()
        assert imported.policy.external and not imported.runner.running

        # A different tab's folder is temporary even when its page has gone away.
        unsafe = imported.folders.temporary / "lost.py"
        window.scripts.close_page(imported.page_key)
        assert window.scripts.editors() == (original,)
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(unsafe), ""))
        assert not original.export_script() and not unsafe.exists()
        assert "temporary working folder" in warning.call_args.args[2]
        assert original.code.document().isModified()
    finally:
        for panel in window.scripts.editors():
            panel.dispose()
        for folders in window.scripts.script_directories:
            folders.cleanup()
        window.deleteLater()
        app.processEvents()


def test_only_successful_plots_replace_the_last_set(editor):
    editor.policy.explained = True
    image = QImage(3, 4, QImage.Format_RGBA8888)
    editor.plots.set_result([image])
    for source, state in (("print(42)", "Completed"), ("1 / 0", "Failed")):
        editor.code.setPlainText(source)
        editor.run()
        until(lambda: not editor.runner.running)
        assert editor.state == state and editor.plots.images == [image]
        assert not editor.plots.previous_run.isHidden()
    manual = Path(__file__).parents[1] / "docs" / "manual" / "python-scripts.md"
    snippets = re.findall(r"```python\n(.*?)```", manual.read_text(), flags=re.S)
    editor.code.setPlainText("\n".join(snippets[:2]))
    editor.run()
    until(lambda: not editor.runner.running, timeout=45)
    assert editor.state == "Completed", editor.output.toPlainText()
    assert "3.559 Hz" in editor.output.toPlainText()
    assert editor.tabs.currentWidget() is editor.editor_page
    editor.show_output()
    assert editor.in_output and editor.tabs.currentWidget() is editor.output_view
    assert len(editor.plots.images) == 1 and editor.plots.images[0].width() > 500
    assert editor.plots.previous_run.isHidden()


def test_editor_console_collapses_and_errors_reopen_it(editor, monkeypatch):
    assert not editor.isWindow()
    assert [editor.tabs.tabText(i) for i in range(editor.tabs.count())] == ["Editor", "Output"]
    assert editor.environment.isHidden()
    editor.env_button.click()
    assert not editor.environment.isHidden() and "Python" in editor.environment.toPlainText()
    editor.console_toggle.click()
    assert editor.output.isHidden()
    editor.policy.explained = True
    editor.code.insertPlainText("print(3)\nraise ValueError('bad')")
    editor.run()
    until(lambda: not editor.runner.running)
    assert editor.state == "Failed" and not editor.in_output
    assert not editor.output.isHidden() and editor.console_toggle.isChecked()
    assert "ValueError: bad" in editor.output.toPlainText()
    assert editor.output_view.console.toPlainText() == editor.output.toPlainText()
    editor.tabs.setCurrentWidget(editor.output_view)
    export = Mock()
    monkeypatch.setattr(editor, "export_script", export)
    assert editor.save() is False
    export.assert_not_called()
    editor.show_editor()
    editor.save()
    export.assert_called_once()


def test_temp_result_does_not_replace_whole_script(editor):
    editor.policy.explained = True
    editor.code.insertPlainText("print('first')\nprint('second')")
    editor.run()
    until(lambda: not editor.runner.running)
    full = editor.last_success
    editor.code.setTextCursor(editor.code.document().find("print('first')"))
    editor.run(selected=True)
    until(lambda: not editor.runner.running)
    assert not editor.in_output and editor.output_view.choice.currentIndex() == 1
    assert editor.output_view.console.toPlainText() == "first\n"
    assert editor.last_success is full
    editor.show_output()
    assert editor.output_view.choice.currentIndex() == 0
    assert editor.output_view.console.toPlainText() == "first\nsecond\n"
    editor.output_view.choice.setCurrentIndex(1)
    assert editor.output_view.console.toPlainText() == "first\n"


def test_output_keeps_bounded_unicode_tail_and_literal_text(editor):
    output = editor.output
    output.write("a" * 4096 + "\n")
    assert output.toPlainText() == "a" * 4096 + "\n"
    for _ in range(5):
        editor._write("😀日本\n" * 2000, True)
    editor._write("<h1>printed, not markup</h1>", False)
    assert not editor.truncated.isHidden()
    assert output.blockCount() <= output.max_lines
    assert output.toPlainText().endswith("<h1>printed, not markup</h1>")
    editor._clear_output()
    for _ in range(150):
        output.write("z" * 8192)
    assert len(output.toPlainText().encode()) <= output.limit and output.truncated
    assert max(map(len, output.toPlainText().splitlines())) <= 4096


class _Document:
    def __init__(self, path):
        self.path = path


@pytest.fixture
def destination(editor, tmp_path):
    draft = Binding(_Document(tmp_path / "Beam.watSim"), None, ("root", None), "Theory",
                    folder_name="Calculations", location="Calculations")

    def commit(panel):
        b = panel.binding
        panel.binding = replace(b, uid=b.uid or "first", source=panel.code.toPlainText(), revision=b.revision + 1)
        return True

    controller = editor.window_owner.scripts = Mock()
    controller.apply.side_effect = commit
    controller.destination.return_value = draft
    controller.can_add.return_value = True
    return draft


def test_insert_draft_noop_apply_export_and_save_owner(editor, destination, monkeypatch, tmp_path):
    controller = editor.window_owner.scripts
    assert editor.open_binding(destination)
    assert not editor.runner.running and not editor.pending
    assert editor.apply() and not controller.apply.called
    assert editor.revision.text() == "Draft" and not editor.add_button.isEnabled()
    signals = []
    editor.pendingChanged.connect(lambda: signals.append(editor.pending))
    editor.code.insertPlainText("x = 42")
    assert editor.pending and editor.apply_button.isEnabled() and editor.windowTitle().endswith("*")
    editor.apply_button.click()
    assert not editor.pending and not editor.code.document().isModified()
    assert editor.revision.text() == "Revision 1" and signals == [True, False]
    assert not editor.runner.running and editor.apply() and controller.apply.call_count == 1
    editor.code.insertPlainText("\nprint(x)")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(tmp_path / "code"), ""))
    assert editor.export_script() and editor.pending and editor.windowTitle().endswith("*")
    assert (tmp_path / "code.py").read_text() == "x = 42\nprint(x)"
    editor.window_owner.manager.active = SimpleNamespace(active_info=SimpleNamespace(path=tmp_path / "other/P.watPart"))
    editor.refresh_folder()
    assert editor.folder == tmp_path and editor.owner_name.text() == "Beam.watSim"
    editor.save()
    controller.save.assert_called_once_with(editor)
    assert editor.binding.source == "x = 42\nprint(x)" and editor.binding.revision == 2
    assert not editor.pending and not editor.runner.running and editor.confirm_exit()


def test_register_trust_exact_script_owner_and_copy(editor, destination, monkeypatch, tmp_path):
    editor.policy.explained = True
    editor.code.insertPlainText("print(1)")
    assert editor.add_button.isEnabled()
    editor.add_button.click()
    original = editor.binding
    assert original.uid == "first" and not editor.policy.needs_confirmation
    elsewhere = replace(original, owner=_Document(tmp_path / "Beam.watSim"))
    assert editor.open_binding(elsewhere) and editor.policy.needs_confirmation
    assert editor.open_binding(original) and not editor.policy.needs_confirmation
    assert editor.open_binding(replace(original, uid="copy")) and editor.policy.needs_confirmation
    assert editor.open_binding(original) and not editor.policy.needs_confirmation
    editor.sync_binding(replace(original, source="print(2)", revision=2))
    assert editor.policy.needs_confirmation and editor.code.toPlainText() == "print(2)"
    editor.sync_binding(original)
    assert not editor.policy.needs_confirmation and not editor.pending
    mime = QMimeData()
    mime.setText("\nprint(3)")
    editor.code.selectAll()
    editor.code.insertFromMimeData(mime)
    editor.apply()
    pasted = editor.binding
    assert pasted.source == "\nprint(3)" and editor.policy.needs_confirmation
    editor.new_script()
    assert editor.open_binding(pasted) and editor.policy.needs_confirmation


def test_registered_run_selection_cancel_failure_and_retry(editor, destination, monkeypatch):
    controller = editor.window_owner.scripts
    assert editor.open_binding(replace(destination, uid="existing", revision=1, source="print(1)"))
    editor.code.selectAll()
    editor.code.insertPlainText("print(42)\n1 / 0")
    consent = Mock(side_effect=[True, False, True, True])
    monkeypatch.setattr(ui, "_choice", consent)
    editor.code.setTextCursor(editor.code.document().find("print(42)"))
    editor.run(selected=True)
    until(lambda: not editor.runner.running)
    assert editor.output.toPlainText() == "42\n" and editor.pending and not controller.apply.called
    editor.run()
    assert not editor.runner.running and not controller.apply.called and editor.pending
    editor.run()
    assert editor.runner.running and controller.apply.call_count == 1
    assert not editor.pending and editor.binding.revision == 2
    until(lambda: not editor.runner.running)
    assert editor.state == "Failed" and editor.binding.source == "print(42)\n1 / 0"
    editor.run()
    until(lambda: not editor.runner.running)
    assert controller.apply.call_count == 1 and consent.call_count == 4


def test_cad_save_applies_whole_draft_while_selection_runs(editor, destination):
    editor.policy.explained = True
    assert editor.open_binding(destination)
    editor.code.insertPlainText("print(42)\nraise RuntimeError")
    editor.code.setTextCursor(editor.code.document().find("print(42)"))
    editor.run(selected=True)
    assert editor.runner.running and editor.pending and not editor.apply_button.isEnabled()
    assert editor.apply() and not editor.pending
    assert editor.binding.source == "print(42)\nraise RuntimeError"
    until(lambda: not editor.runner.running)
    assert editor.state == "Completed" and editor.output.toPlainText() == "42\n"


def test_switch_protects_edits_and_respects_per_script_folders(editor, destination, tmp_path, monkeypatch):
    controller = editor.window_owner.scripts
    first = replace(destination, uid="a", source="print(1)", revision=1)
    second = replace(first, uid="b", source="print(2)")
    editor.code.insertPlainText("print(0)")
    monkeypatch.setattr(QMessageBox, "exec", lambda box: box.button(QMessageBox.Cancel).click())
    assert not editor.open_binding(first) and editor.code.toPlainText() == "print(0)"
    monkeypatch.setattr(QMessageBox, "exec", lambda box: box.defaultButton().click())
    assert editor.open_binding(first) and controller.apply.call_count == 1
    manual = tmp_path / "custom"
    manual.mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(manual))
    editor.choose_folder()
    editor.code.selectAll()
    editor.code.insertPlainText("print(3)")
    editor.sync_binding(replace(first, name="Renamed", location="Root"))
    assert editor.pending and editor.code.toPlainText() == "print(3)" and editor.location.text() == "Root"
    assert "Renamed" in editor.windowTitle()
    editor.plots.set_result([QImage(10, 10, QImage.Format_RGBA8888)])
    assert editor.open_binding(second) and controller.apply.call_count == 2
    assert editor.folder == tmp_path and editor.auto.isChecked()
    assert not editor.plots.images and editor.plots.canvas.image.isNull()
    editor.code.insertPlainText("keep")
    monkeypatch.setattr(QMessageBox, "exec", lambda box: box.button(QMessageBox.Cancel).click())
    assert not editor.open_binding(first) and editor.pending
    monkeypatch.setattr(QMessageBox, "exec", lambda box: box.button(QMessageBox.Discard).click())
    assert editor.open_binding(first) and controller.apply.call_count == 2
    assert editor.folder == manual and not editor.auto.isChecked()


def test_running_detach_preserves_script_and_output(editor, destination, monkeypatch, tmp_path):
    editor.policy.explained = True
    assert editor.open_binding(destination)
    editor.code.insertPlainText("print('started')\nimport time\ntime.sleep(0.2)\nprint('end')")
    editor.run()
    assert editor.runner.running and not editor.pending
    monkeypatch.setattr(QMessageBox, "warning", Mock())
    assert not editor.open_binding(replace(destination, name="New"))
    assert editor.binding.name == destination.name
    editor.detach()
    assert not editor.binding and editor.folder == tmp_path and editor.code.document().isModified()
    until(lambda: not editor.runner.running)
    assert editor.state == "Completed" and editor.folder == editor.folders.temporary
    assert editor.output.toPlainText() == "started\nend\n"
    assert editor.window_owner.scripts.apply.call_count == 1


def test_readonly_and_conflicting_edits_do_not_write_back(editor, destination, monkeypatch):
    original = replace(destination, uid="script", revision=1, source="data = 1")
    assert editor.open_binding(replace(original, editable=False))
    assert editor.code.isReadOnly() and not editor.run_button.isEnabled()
    editor.save()
    editor.run()
    assert not editor.runner.running and not editor.window_owner.scripts.save.called
    editor.sync_binding(original)
    assert not editor.code.isReadOnly()
    editor.code.selectAll()
    editor.code.insertPlainText("data = 2")
    editor.sync_binding(replace(original, source="data = 3"))
    assert not editor.binding and editor.code.toPlainText() == "data = 2"
    assert editor.code.document().isModified() and not editor.window_owner.scripts.apply.called
