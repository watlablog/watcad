"""File commands and editor lifetime without constructing any GUI widgets."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QObject

from watcad.document import History, PartDocument, evaluate, sample_document
from watcad.fileui import BUTTON, PartFiles
from watcad.partfile import load_history, save_candidate
from watcad.product import ProductHistory
from watcad.productlinks import Catalog, history_key
from watcad.pyscript.binding import Binding
from watcad.pyscript.tabs import ScriptTabs
from watcad.pyscript.controller import ScriptController
from watcad.saveplan import DocumentGraph, SavePlan
from watcad.session import mark_saved
from watcad.sim import files as sim_files
from watcad.sim.document import SimulationDocument
from watcad.sim.pair import open_sim
from watcad.workspace import DocumentManager, DocumentWorkspace

from test_bodyfile import VIEW


@pytest.fixture
def workspace(tmp_path):
    w = Mock(panel=None, state="Idle", active_key=1, active_product=None, active_simulation=None)
    w.body_commands.component = None
    w.manager = DocumentManager(w)
    w.documents = w.manager.documents
    w.files = PartFiles(w)
    # Keep orchestration deterministic. The actual inspect and write still run.
    w.files._run = lambda callback, fn, *args: callback(fn(*args))
    ws = DocumentWorkspace.__new__(DocumentWorkspace)
    QObject.__init__(ws)
    w.documents[1] = w.manager.active = ws
    model = sample_document()
    ws.key, ws.window, ws.history = 1, w, History(model, evaluate(model))
    ws.tree, ws.items = Mock(), {("part", None): Mock()}
    path = tmp_path / "Plate.watPart"
    mark_saved(ws.history, path, *save_candidate(ws.history, path, VIEW, None))
    ws.simulation = SimpleNamespace(doc=SimulationDocument(ws.history), name="Study.watSim",
                                    active=False, missing=False, tree=Mock(), dispose=Mock())
    w.history = ws.history
    editor = w.script_editor = Mock(pending=True, binding=Binding(ws.history, None, ("body", 0), "Plot"))
    controller = w.scripts = ScriptController.__new__(ScriptController)
    ScriptTabs.__init__(controller, w)
    controller.flushing = controller.applying = False
    controller.pages[-1] = editor
    controller._label = controller._refresh_owner = Mock()
    editor.runner.running = False

    def apply():
        assert controller.flushing
        owner = editor.binding.owner
        lib = getattr(owner, "document", owner).scripts.copy()
        folder = lib.add_folder(editor.binding.parent)
        lib.add_script(folder, editor.binding.name, "raise RuntimeError()")
        editor.pending = False
        return owner.commit_scripts(lib)

    editor.apply.side_effect = apply
    try:
        yield ws
    finally:
        w.files.pool.shutdown(wait=False)


def plan(ws):
    return SavePlan(DocumentGraph.collect([ws], lambda _: VIEW))


def test_titles_and_save_auto_follow_the_draft_owner(workspace, tmp_path):
    ws, w = workspace, workspace.window
    assert not ws.history.dirty and ws.dirty and ws.active_info.label.endswith("*")
    ws.simulation.active = True
    assert not ws.active_info.dirty
    w.manager.update_titles()
    assert w.workspace.set_title.call_args.kwargs["related_dirty"]
    p = plan(ws)
    part = history_key(ws.history)
    sim, = p.graph.parents[part]
    p.save(sim, tmp_path / "Study.watSim")
    assert p.action(part) == "Save auto" and p.entries[part].state == "Modified"
    w.files._execute(p)
    w.script_editor.apply.assert_called_once()
    assert not ws.dirty
    assert load_history(ws.history.session.path)[0].document.scripts
    assert not open_sim(ws.simulation.doc.path)[0].scripts


def test_individual_save_excludes_unselected_draft_then_save_all_includes_it(workspace, tmp_path):
    ws, w = workspace, workspace.window
    sim = ws.simulation.doc
    w.script_editor.binding = Binding(sim, None, ("root", None), "Analysis")
    assert ws.dirty and not ws.active_info.dirty
    p = plan(ws)
    p.save(history_key(ws.history))
    w.files._execute(p)
    assert not w.script_editor.apply.called and not ws.history.document.scripts and ws.dirty
    p = plan(ws)
    p.all_modified()
    key, = p.order()
    assert p.entries[key].source is sim
    p.save(key, tmp_path / "Study.watSim")
    w.files._execute(p)
    assert open_sim(sim.path)[0].scripts == sim.scripts and sim.scripts
    assert not ws.dirty


def test_multiple_buffers_in_one_paired_tab_save_by_owner(workspace, tmp_path):
    ws, w = workspace, workspace.window
    sim = ws.simulation.doc
    second = Mock(pending=True, binding=Binding(sim, None, ("root", None), "Check"))
    w.scripts.pages[-2] = second

    def apply():
        assert w.scripts.flushing
        lib = sim.scripts.copy()
        folder = lib.add_folder(second.binding.parent)
        lib.add_script(folder, second.binding.name, "print(2)")
        second.pending = False
        return sim.commit_scripts(lib)

    second.apply.side_effect = apply
    assert ws.pending_scripts == (ws.history, sim)
    p = plan(ws)
    part = history_key(ws.history)
    analysis, = p.graph.parents[part]
    assert p.entries[part].pending_script and p.entries[analysis].pending_script
    p.save(part)
    w.files._execute(p)
    assert load_history(ws.history.session.path)[0].document.scripts
    assert ws.pending_scripts == (sim,) and not sim.scripts
    p = plan(ws)
    # An unsaved simulation gets a new provisional key in each save plan.
    analysis, = p.graph.parents[history_key(ws.history)]
    p.save(analysis, tmp_path / "Paired.watSim")
    w.files._execute(p)
    assert not ws.pending_scripts
    assert open_sim(sim.path)[0].scripts == sim.scripts and sim.scripts
    assert second.apply.call_count == w.script_editor.apply.call_count == 1


def test_product_draft_marks_open_product_only(workspace):
    ws, w = workspace, workspace.window
    ws.history, ws.simulation, ws.catalog = ProductHistory(), None, Catalog()
    w.script_editor.binding = Binding(ws.history, None, ("root", None), "Product")
    assert ws.dirty and ws.active_info.dirty and not ws.history.dirty
    assert plan(ws).entries[history_key(ws.history)].dirty
    w.script_editor.pending = False
    assert not ws.dirty and not ws.active_info.dirty


def test_replace_cancel_and_failed_apply_are_non_destructive(workspace, tmp_path):
    ws, w = workspace, workspace.window
    saved = ws.history.session.path
    target = tmp_path / "Other.watPart"
    target.write_bytes(saved.read_bytes())
    p = plan(ws)
    p.save(history_key(ws.history), target)
    w.files.confirm_replace = Mock(return_value=False)
    w.files._execute(p)
    assert not w.script_editor.apply.called
    w.files.confirm_replace.return_value = True
    w.script_editor.apply.side_effect = None
    w.script_editor.apply.return_value = False
    w.files._execute(p)
    assert w.script_editor.apply.called and ws.dirty
    assert target.read_bytes() == saved.read_bytes() and ws.history.session.path == saved


def test_close_rechecks_edits_after_deferred_save_and_allows_explicit_discard(workspace):
    ws, w = workspace, workspace.window
    w.script_editor.code.toPlainText.return_value = "first"
    w.files.save = Mock()
    w.confirm_discard.return_value = BUTTON.Save
    assert not w.files._close([ws.key], exiting=True)
    w.script_editor.code.toPlainText.return_value = "new edit"
    w.files.save.call_args.kwargs["after"]()
    assert not w.remove_documents.called and not w.confirm_script_exit.called
    w.confirm_discard.return_value = BUTTON.Discard
    assert w.files._close([ws.key], exiting=True)
    w.confirm_script_exit.assert_called_once_with(discard_bound=True)
    w.remove_documents.assert_called_once_with([ws.key])
    assert not w.script_editor.apply.called


def test_switch_analysis_confirms_draft_then_detaches_only_old_script(workspace, tmp_path, monkeypatch):
    ws, w = workspace, workspace.window
    old = ws.simulation
    w.script_editor.binding = Binding(old.doc, None, ("root", None), "Trial")
    w.script_editor.runner.running = True
    replacement = SimulationDocument(ws.history)
    monkeypatch.setattr(sim_files, "_load", lambda _: ((replacement, ws.history.session.path), None))
    monkeypatch.setattr(sim_files, "SimulationTab", lambda tab, doc, missing: Mock(doc=doc, missing=missing))
    confirm = Mock(side_effect=[BUTTON.Cancel, BUTTON.Discard])
    monkeypatch.setattr(sim_files.QMessageBox, "question", confirm)
    errors = []
    for i in range(2):
        sim_files.open_analysis(w.files, tmp_path / "Next.watSim", Mock(), errors)
        if i == 0:
            assert ws.simulation is old and not old.dispose.called and not w.script_editor.detach.called
    assert not errors and ws.simulation.doc is replacement
    assert old.dispose.called and confirm.call_count == 2
    w.script_editor.detach.assert_called_once()


def test_relink_existing_part_keeps_editor_identity(workspace, tmp_path, monkeypatch):
    target, w = workspace, workspace.window
    tab = target.simulation
    target.simulation = None
    tab.w, tab.doc.path = w, tmp_path / "Missing.watSim"
    blank = PartDocument()
    tab.ws = w.documents[2] = SimpleNamespace(key=2, history=History(blank, evaluate(blank)), simulation=tab)
    w.script_editor.binding = Binding(tab.doc, None, ("root", None), "Calculation")
    monkeypatch.setattr(sim_files.QFileDialog, "getOpenFileName",
                        lambda *a: (str(target.history.session.path), ""))
    monkeypatch.setattr(sim_files, "SimulationTab", lambda ws, doc: Mock(doc=doc))

    def remove(keys):
        for key in keys:
            del w.documents[key]
        assert w.scripts.workspace(tab.doc) is target

    w.remove_documents.side_effect = remove
    sim_files.relink(tab)
    assert target.simulation.doc is tab.doc and target.pending_scripts == (tab.doc,)
    assert not w.script_editor.detach.called
