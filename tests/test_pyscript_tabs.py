"""Real MDI and Python widgets, using the offscreen controller fixture without a CAD renderer."""
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QFileDialog, QLabel, QMessageBox, QToolBar

from watcad import ui
from watcad.sim.workspace import SimulationTab
from test_pyscript_controller import activate, add_part, app, window
from test_pyscript_editor import until


@pytest.fixture
def shared_tools(window):
    w = window
    w.units = QLabel()
    w.model_bridge.task = None
    w.appearance.toolbar = QToolBar()
    w._set_busy = ui.ViewerWindow._set_busy.__get__(w)
    w._set_busy(False)
    return w


def test_blank_workspace_and_shared_menu_routing(shared_tools, monkeypatch):
    w = shared_tools
    assert not w.close_action.isEnabled() and not w.save_action.isEnabled()
    w.script_action.trigger()
    e = w.scripts.active_editor
    assert not e.temp_owner and not w.history and not w.documents
    assert w.benches.current == "Python Script" and not w.view_toolbar.isHidden()
    assert w.view_toolbar.isEnabled() and not w.fit_action.isEnabled()
    assert not w.mode_combo.isEnabled()
    assert not w.standard_palette.opener.isEnabled() and not w.style_palette.opener.isEnabled()
    for action in (*w.measure_actions.values(), w.material_action):
        assert action.isVisible() and not action.isEnabled()
    assert w.save_action.isEnabled() and w.close_action.isEnabled()
    assert not w.sketch_action.isEnabled() and not w.save_as_action.isEnabled()
    assert w.new_action.shortcut().isEmpty() and not w.script_new_action.shortcut().isEmpty()
    monkeypatch.setattr(e, "export_script", Mock())
    w.save_action.trigger()
    e.export_script.assert_called_once()
    e.tabs.setCurrentWidget(e.output_view)
    assert not w.save_action.isEnabled() and not w.script_new_action.isVisible()
    w.save_page()
    e.export_script.assert_called_once()
    e.show_editor()
    w.script_new_action.trigger()
    second = w.scripts.active_editor
    assert second is not e and len(w.workspace.windows) == 2
    assert e._page_title != second._page_title
    w.workspace.set_windowed(True)
    w.workspace.documents[e.page_key].trigger()
    assert w.scripts.active_editor is e
    w.workspace.set_windowed(False)
    w.close_action.trigger()
    assert w.scripts.active_editor is second
    w.workspace.request_close(second.page_key)
    assert not w.scripts.pages and not w.workspace.windows
    assert not w.close_action.isEnabled() and not w.save_action.isEnabled()
    assert w.benches.current == "Part Design" and not w.view_toolbar.isHidden()
    assert not w.view_toolbar.isEnabled()
    assert not w.new_action.shortcut().isEmpty()


def test_fit_all_routes_only_to_visible_output_or_cad(shared_tools):
    w = shared_tools
    part = add_part(w)
    part.viewport = Mock(mode="all")
    button = w.view_toolbar.widgetForAction(w.fit_action)
    assert w.fit_action in w.menus["View"].actions()
    e = w.show_script_editor()
    e.show_output()
    assert not button.isEnabled()
    view = e.output_view
    view.begin(False)
    image = QImage(400, 900, QImage.Format_RGBA8888)
    view.finish("Completed", [image, image], ())
    assert button.isEnabled()
    e.plots.next.click()
    first, second = e.plots.canvases
    first.zoom(1)
    second.zoom(2)
    button.click()
    assert not first.fit and second.fit and not second.fit_width
    assert e.plots.index == 1
    part.viewport.fit.assert_not_called()
    e.show_editor()
    assert not button.isEnabled()
    e.show_output()
    assert button.isEnabled()
    view.begin(True)
    view.finish("Completed", [], ())
    assert not button.isEnabled()
    view.choice.setCurrentIndex(0)
    assert button.isEnabled()
    other = w.show_script_editor()
    other.show_output()
    assert not button.isEnabled()
    w.activate_document(e.page_key)
    assert button.isEnabled()
    activate(w, part)
    w._set_busy(False)
    assert button.isEnabled() and w.standard_palette.opener.isEnabled()
    view.display_saved(None)
    button.click()
    part.viewport.fit.assert_called_once_with()
    w.activate_document(e.page_key)
    assert not button.isEnabled()


def test_part_and_sim_editors_are_independent(window):
    w = window
    part = add_part(w)
    first = w.scripts.new_script()
    first.code.insertPlainText("print(1)")
    activate(w, part)
    tab = part.simulation = SimulationTab(part)
    tab.tree.rebuild()
    tab.active = True
    activate(w, part)
    second = w.scripts.new_script()
    w.manager.update_titles.side_effect = lambda: w.setWindowTitle("WATCAD")
    second.code.insertPlainText("print(2)")
    assert w.windowTitle() == f"WATCAD — {second._page_title}"
    assert second._page_title.endswith(" *")
    assert w.scripts.pending(part.history, tab.doc) == (first, second)
    assert w.scripts.flush(part.history)
    assert first.binding.source == "print(1)" and second.pending
    w.save_action.trigger()
    w.files.save.assert_called_once_with(workspace=part)
    assert second.binding.source == "print(2)" and not first.pending
    assert w.windowTitle() == f"WATCAD — {second._page_title}"
    assert not second._page_title.endswith(" *")
    assert w.scripts.active_editor is second
    second.return_button.click()
    assert w.manager.active_document is tab.doc
    assert w.scripts.open(second.binding.uid) is second


def test_quit_protects_files_in_closed_tabs_and_in_other_temporary_folders(window, monkeypatch):
    first = window.show_script_editor()
    other = window.show_script_editor()
    source = first.folders.temporary / "run.csv"
    source.write_text("100,50")
    window.close_page(first.page_key)
    assert source.exists() and not first.binding
    monkeypatch.setattr(QMessageBox, "exec", lambda box: box.defaultButton().click())
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(other.folders.temporary))
    warning = Mock()
    monkeypatch.setattr(window.scripts, "_warn", warning)
    assert not window.confirm_script_exit()
    assert "outside" in str(warning.call_args.args[0])
    assert source.read_text() == "100,50" and not other.folders.has_outputs()
    assert window.scripts.active_editor is other
    monkeypatch.setattr(QMessageBox, "exec", lambda box: box.button(QMessageBox.Discard).click())
    assert window.confirm_script_exit() and not source.exists()


@pytest.mark.parametrize("answer", ["Apply", "Discard"])
def test_close_modified_script_prompts_and_cancel_leaves_tab_untouched(window, monkeypatch, answer):
    w = window
    part = add_part(w)
    editor = w.scripts.new_script()
    uid = editor.binding.uid
    editor.code.insertPlainText("x = 10")
    replies = iter(("Cancel", answer))
    monkeypatch.setattr(QMessageBox, "exec", lambda box: box.button(
        getattr(QMessageBox.StandardButton, next(replies))).click())
    w.close_action.trigger()
    assert w.scripts.active_editor is editor and editor.pending
    w.close_action.trigger()
    assert not w.scripts.pages and w.manager.active is part
    assert part.history.document.scripts.items[uid].source == ("x = 10" if answer == "Apply" else "")


def test_single_worker_other_editor_and_parent_close(window, monkeypatch):
    w = window
    part = add_part(w)
    e = w.scripts.new_script()
    e.code.insertPlainText("import time\nprint('started')\ntime.sleep(30)")
    monkeypatch.setattr("watcad.pyscript.editor._choice", lambda *a: True)
    e.run()
    try:
        assert w.scripts.running_editor is e
        activate(w, part)
        other = w.scripts.new_script()
        other.code.insertPlainText("print(12)")
        assert other.apply() and not other.run_button.isEnabled()
        other.run()
        assert not other.runner.running and w.scripts.active_editor is other
        until(lambda: "started" in e.output.toPlainText())
        assert not e.indicator.isHidden() and e.main_stop.isEnabled()
        assert e.script_name in e.activity.text()
        # Model the removal after the CAD save/discard prompt.
        part.dispose = Mock()
        w.manager.retain_geometry = Mock()
        w.remove_documents([part.key])
        assert w.scripts.active_editor is e and not e.binding and not e.temp_owner
        assert e.runner.running and other not in w.scripts.editors()
        assert e.code.document().isModified()
        e.main_stop.click()
        until(lambda: not e.runner.running)
        assert e.state == "Cancelled" and e.indicator.isHidden()
    finally:
        e.runner.stop()
        until(lambda: not e.runner.running)


def test_stop_and_close_only_running_tab(window, monkeypatch):
    w = window
    part = add_part(w)
    e = w.scripts.new_script()
    e.code.insertPlainText("import time\ntime.sleep(30)")
    choices = iter((True, False, True))
    monkeypatch.setattr("watcad.pyscript.editor._choice", lambda *a: next(choices))
    e.run()
    try:
        w.close_page(e.page_key)
        assert e.runner.running and e is w.scripts.active_editor
        w.close_page(e.page_key)
        until(lambda: not w.scripts.pages)
        assert w.manager.active is part
    finally:
        if e in w.scripts.editors():
            e.runner.stop()
            until(lambda: not e.runner.running)
