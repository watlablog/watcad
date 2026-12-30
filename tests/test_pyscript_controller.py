"""Real menus, trees, editor and document histories. No renderer, desktop or native dialogs."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QMessageBox, QMenu

from watcad import ui
from watcad.chrome import SpecificationTree
from watcad.parttree import PartTree
from watcad.product import ProductHistory
from watcad.producttree import ProductTree
from watcad.pyscript.editor import ScriptEditor
from watcad.pyscript.library import ROOT
from watcad.pyscript.tree import MetadataDialog, places
from watcad.sim.workspace import SimulationTab
from watcad.workspace import DocumentManager, WorkspaceSettings
from watcad.workbenches import Workbenches

from test_sim_document import _history


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["script-controller-test", "-platform", "offscreen"])


class Workspace(SimpleNamespace):
    @property
    def active_document(self):
        return self.simulation.doc if self.simulation and self.simulation.active else self.history


def activate(w, ws):
    w.manager.active = ws
    w.benches.set_active()
    w.body_commands.refresh()
    w.update_title()


def add_part(w):
    history = _history()
    ws = Workspace(window=w, key=len(w.documents) + 1, history=history, tree=SpecificationTree(w),
                   viewport=w, active_info=SimpleNamespace(path=None), simulation=None, display_hidden=set(),
                   items={}, layout_tree=Mock(), part_selection=Mock(), selected_key=None,
                   sketch_display=Mock(visible={}), measure_layer=Mock())
    w.documents[ws.key] = ws
    w.manager.active = ws
    ws.part_tree = PartTree(w)
    ws.part_tree.sync_selection = Mock()
    ws.part_tree.rebuild()
    activate(w, ws)
    return ws


def add_product(w):
    history = ProductHistory()
    draft = history.draft()
    node = draft.add_node("Internal", name="Module")
    history.commit(draft)
    ws = Workspace(window=w, key=len(w.documents) + 1, history=history, tree=ProductTree(w),
                   viewport=w, active_info=SimpleNamespace(path=None), simulation=None, items={},
                   resolved=SimpleNamespace(labels={(node["id"], ()): node}, sources={}),
                   stale={}, errors={}, warnings={}, set_selection=Mock())
    w.documents[ws.key] = ws
    ws.tree.bind(ws)
    ws.tree.rebuild()
    activate(w, ws)
    return ws


@pytest.fixture
def window(app, monkeypatch):
    w = ui.ViewerWindow.__new__(ui.ViewerWindow)
    QMainWindow.__init__(w)
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.menuBar().setNativeMenuBar(False)
    w.settings = WorkspaceSettings()
    w.manager = DocumentManager(w)
    w.manager.update_titles = Mock()
    w.documents = w.manager.documents
    w.model_bridge, w.files = Mock(), Mock(active=False)
    w.state, w.busy, w._syncing = "Idle", False, False
    w.panel = w.geometry_command = w.measure_command = w.material_dialog = None
    w.script_editor = None
    w.work_object = QLabel()
    w._make_chrome()
    w.appearance = Mock()
    w.benches = Workbenches(w, w.menus)
    w._set_busy = Mock(side_effect=lambda _: w.body_commands.refresh())
    monkeypatch.setattr(ScriptEditor, "present", ScriptEditor.refresh_folder)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **kw: pytest.fail(str(a)))
    monkeypatch.setattr(QMessageBox, "exec", lambda *a: pytest.fail("Unexpected prompt"))
    monkeypatch.setattr(MetadataDialog, "exec", lambda dialog: 1)
    yield w
    assert not w.isVisible()
    if w.script_editor:
        assert not w.script_editor.isVisible()
        w.script_editor.folders.cleanup()
    w.deleteLater()
    app.processEvents()


def test_insert_draft_apply_edit_move_delete_undo(window, monkeypatch):
    w = window
    folders, script = w.scripts.actions
    assert not script.isEnabled()
    ws = add_part(w)
    ws.tree.setCurrentItem(ws.items["body", 0])
    script.trigger()
    editor = w.script_editor
    assert editor.binding.parent == ("body", 0)
    assert not editor.pending and not ws.history.document.scripts
    editor.code.insertPlainText("x = 43")
    assert w.scripts.pending_owner() is ws.history
    assert editor.apply()
    uid = editor.binding.uid
    fid = editor.binding.parent[1]
    assert ws.items["script", uid].parent().parent() is ws.items["body", 0]
    assert not editor.pending
    ws.part_tree.rebuild()
    assert ws.items["script", uid].text(0) == editor.binding.name
    ws.tree.setCurrentItem(ws.items["folder", fid])
    folders.trigger()
    inner = w.scripts.keys()[0]
    assert inner[0] == "folder"
    assert w.scripts.move([("script", uid)], inner)
    assert editor.binding.parent == inner
    editor.code.setPlainText("x = 123")
    assert editor.apply() and editor.binding.revision == 2
    w.undo()
    assert editor.code.toPlainText() == "x = 43" and editor.binding.revision == 1
    w.redo()
    assert editor.code.toPlainText() == "x = 123"
    ws.tree.setCurrentItem(ws.items["folder", fid])
    monkeypatch.setattr(QMessageBox, "exec", lambda box: next(
        button for button in box.buttons() if button.text() == "Delete").click())
    w.delete_selected()
    assert not ws.history.document.scripts
    assert editor.binding is None and editor.code.toPlainText() == "x = 123"
    w.undo()
    assert ws.items["script", uid].parent() is ws.items[inner]


def test_add_to_tree_during_insert_keeps_the_registered_script_on_run(window, monkeypatch):
    ws = add_part(window)
    window.show_script_editor()
    editor = window.script_editor
    editor.code.insertPlainText("print(1)")
    folder, script = window.scripts.actions
    folder.trigger()
    parent, = window.scripts.keys()
    dialogs = []

    def name_script(dialog):
        dialogs.append(dialog.windowTitle())
        dialog.name.setText("Check")
        return 1

    def register(box):
        assert box.defaultButton().text().startswith("Add to Tree")
        box.defaultButton().click()

    monkeypatch.setattr(MetadataDialog, "exec", name_script)
    monkeypatch.setattr(QMessageBox, "exec", register)
    script.trigger()
    assert dialogs == ["Python Script"]
    uid = editor.binding.uid
    assert uid and editor.binding.parent == parent
    assert editor.code.toPlainText() == "print(1)" and not editor.pending
    editor.code.selectAll()
    editor.code.insertPlainText("print(2)")
    start = Mock()
    monkeypatch.setattr(editor.runner, "start", start)
    monkeypatch.setattr("watcad.pyscript.editor._choice", lambda *args: True)
    editor.run_button.click()
    inputs = editor._snapshot
    assert inputs.records["part"]["name"] == ws.history.document.name
    editor._finished("Completed", [], 0)
    start.assert_called_once_with("print(2)", editor.folder, inputs)
    entry, = ws.history.document.scripts.children(parent)
    assert (entry.uid, entry.name, entry.source, entry.revision) == (uid, "Check", "print(2)", 2)
    assert editor.binding.uid == uid


def test_cross_document_copy_paste_tree_open_and_script_owner(window, monkeypatch):
    w = window
    part = add_part(w)
    w.show_script_editor()
    e = w.script_editor
    e.code.insertPlainText("print(42)")
    assert e.add_to_tree()
    original = e.binding.uid
    w.body_commands.copy()
    product = add_product(w)
    assert w.menus["Insert"].actions()[-2:] == w.scripts.actions
    node = product.history.document.nodes[0]["id"]
    product.tree.setCurrentItem(product.items["node", node])
    w.body_commands.refresh()
    assert w.body_commands.paste_action.isEnabled()
    w.body_commands.paste()
    copy = w.scripts.keys()[0]
    assert copy[0] == "script" and copy[1] != original
    assert product.items[copy].parent().parent() is product.items["node", node]
    product.tree._edit(product.items[copy], 0)
    assert e.binding.owner is product.history
    assert e.policy.external and e.code.toPlainText() == "print(42)"
    e.code.insertPlainText("#")
    activate(w, part)
    assert w.scripts.flush(part.history) and e.pending
    w.busy = True
    assert w.scripts.flush(product.history) and not e.pending
    w.busy = False
    assert product.history.document.scripts.items[copy[1]].source == "#print(42)"
    assert part.history.document.scripts.items[original].source == "print(42)"
    w.activate_document = lambda k: activate(w, w.documents[k])
    e.save()
    w.files.save.assert_called_once()
    assert w.manager.active is product
    activate(w, part)
    del w.documents[product.key]
    w.scripts.sync()
    assert e.binding is None and e.policy.external


def test_simulation_results_and_relink(window):
    w = window
    part = add_part(w)
    tab = part.simulation = SimulationTab(part)
    case = tab.doc.add_case()
    anchor = ("results", case["id"])
    tab.tree.rebuild()
    assert set(dict(places(tab.tree.rows))) == {
        ROOT, anchor, ("case", case["id"]), ("spec", case["mesh_id"])}
    tab.tree.setCurrentItem(tab.tree.rows["results", None, case["id"]])
    tab.active = True
    activate(w, part)
    w.scripts.actions[-1].trigger()
    e = w.script_editor
    assert e.binding.owner is tab.doc and e.binding.parent == anchor
    e.code.insertPlainText("x = 2")
    assert w.scripts.flush(tab.doc)
    uid = e.binding.uid
    tab.tree.rebuild()
    row = tab.tree.rows["script", uid, None]
    assert row.parent().parent().text(0) == "Results"
    menu = QMenu()
    assert w.scripts.menu(menu, [("script", uid, None)])
    assert "Open" in [a.text() for a in menu.actions()]
    tab.missing = True
    w.update_title()
    assert e.code.isReadOnly() and not w.scripts.can_add()
    tab.missing = False
    w.update_title()
    assert not e.code.isReadOnly()
    tab.active = False
    activate(w, part)
    assert w.menus["Insert"].actions()[-2:] == w.scripts.actions
    assert not part.history.document.scripts and e.binding.owner is tab.doc


def test_draft_save_then_properties_and_cancelled_switch(window, monkeypatch):
    w = window
    part = add_part(w)
    w.scripts.new_script()
    editor = w.script_editor
    editor.code.insertPlainText("print('hello')")
    w.busy = True
    assert w.scripts.flush(part.history)
    w.busy = False
    uid = editor.binding.uid
    part.tree.setCurrentItem(part.items["script", uid])
    def edit(dialog):
        dialog.name.setText("Check")
        dialog.description.setPlainText("Design notes")
        return 1
    monkeypatch.setattr(MetadataDialog, "exec", edit)
    w.properties()
    assert editor.binding.name == "Check" and editor.binding.description == "Design notes"
    assert editor.binding.revision == 1
    editor.code.insertPlainText("!")
    monkeypatch.setattr(QMessageBox, "exec", lambda box: box.button(QMessageBox.Cancel).click())
    w.scripts.new_script()
    assert editor.pending and editor.binding.uid == uid


def test_simulation_empty_solid_does_not_block_saving_draft(window):
    w = window
    part = add_part(w)
    tab = part.simulation = SimulationTab(part)
    tab.tree.rebuild()
    tab.active = True
    activate(w, part)
    w.scripts.new_script()
    e = w.script_editor
    e.code.insertPlainText("print(2)")
    tab.doc.part = None
    tab.doc.empty_body = True
    tab.tree.rebuild()
    w.update_title()
    assert w.scripts.flush(tab.doc) and not e.pending
    assert tab.doc.scripts.items[e.binding.uid].source == "print(2)"
    assert w.scripts.history_step(False) and not tab.doc.scripts


def test_visibility_persists_on_inactive_tab(window):
    from watcad.sketchdisplay import SketchDisplay

    part = add_part(window)
    display = SketchDisplay.__new__(SketchDisplay)
    display.window, display._states, display._history = window, {}, None
    display.sync_visibility()
    part.sketch_display = display
    display.visible[part.history.document.sketches[0]["id"]] = True
    previous = dict(display.visible)
    window.scripts.new_script()
    editor = window.script_editor
    add_part(window)
    for i in range(2):
        editor.code.insertPlainText(str(i))
        assert editor.apply()
    activate(window, part)
    display.sync_visibility()
    assert display.visible == previous


def test_reopened_tree_code_is_inert_and_requires_run_once(window, tmp_path, monkeypatch):
    from watcad.partfile import load_history, save_candidate
    from test_bodyfile import VIEW

    ws = add_part(window)
    window.scripts.new_script()
    editor = window.script_editor
    start = Mock()
    monkeypatch.setattr(editor.runner, "start", start)
    editor.code.insertPlainText("print(123)")
    assert window.scripts.flush(ws.history)
    uid = editor.binding.uid
    assert not editor.policy.external
    path = tmp_path / "Program.watPart"
    save_candidate(ws.history, path, VIEW, None)
    ws.history, _ = load_history(path)
    ws.part_tree.rebuild()
    window.scripts.sync()
    assert editor.binding is None
    monkeypatch.setattr(QMessageBox, "exec", lambda box: box.button(QMessageBox.Discard).click())
    window._edit_item(ws.items["script", uid])
    assert editor.binding.owner is ws.history and editor.folder == tmp_path
    assert editor.code.toPlainText() == "print(123)" and editor.policy.external
    confirm = Mock(return_value=False)
    monkeypatch.setattr("watcad.pyscript.editor._choice", confirm)
    editor.run()
    editor.run()
    assert confirm.call_count == 2 and all(c.args[-1] == "Run Once" for c in confirm.call_args_list)
    start.assert_not_called()


def test_resolving_pending_changes_on_undo_keeps_the_new_step(window, monkeypatch):
    add_part(window)
    window.scripts.new_script()
    editor = window.script_editor
    editor.code.insertPlainText("x = 1")
    assert editor.apply()
    editor.code.insertPlainText("0")
    monkeypatch.setattr(QMessageBox, "exec", lambda box: box.button(QMessageBox.Apply).click())
    window.undo()
    assert not editor.pending and editor.binding.source == "x = 10"
    window.undo()
    assert editor.code.toPlainText() == "x = 1"
