"""Exercise assembly clipboard, history and file links without displaying a window."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QObject
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QWidget

from watcad.fileui import PartFiles
from watcad.measurecache import MeasureCache
from watcad.pasteui import BodyCommands
from watcad.product import ProductHistory
from watcad.productlinks import Catalog, ReadComponents, Reference, history_key, link_key
from watcad.producttree import ProductTree
from watcad.productworkspace import ProductWorkspace
from watcad.samples import ROOT, detach
from watcad.saveexec import execute, inspect_plan
from watcad.saveplan import DocumentGraph, SavePlan


def workspace(history=None, catalog=None):
    ws = ProductWorkspace.__new__(ProductWorkspace)
    QObject.__init__(ws)
    ws.history, ws.catalog = history or ProductHistory(), catalog or Catalog()
    ws.window = Mock(documents={}, active_motion=None)
    ws.window.can_switch.return_value = True
    ws.window.benches.callers = {}
    ws.simulation, ws.key = None, 1
    ws.viewport = Mock(render_style="edges")
    ws.viewport.camera = SimpleNamespace(position=[0, 0, 200], focal_point=[0, 0, 0],
                                         up=[0, 1, 0], parallel_scale=100)
    ws.viewport.rotation_center.tolist.return_value = [0, 0, 0]
    ws.tree = Mock()
    ws.tree.keys.return_value = [("node", "root")]
    ws.error = Mock()

    def refresh():
        ws.resolved = ws.catalog.resolve(ws.history.document, ws.history.session.document_id)
        ws.parts = ws.resolved.parts

    ws.changed = refresh
    refresh()
    return ws


def read(path):
    return ReadComponents([path]).run(MeasureCache())


def assembly(*, unsaved):
    path = ROOT / "basics" / "Assembly.watProduct"
    loaded, failed = read(path)
    assert not failed
    if unsaved:
        history, _, links = detach(path, loaded, failed)
    else:
        history = loaded.pop(str(path)).history
        links = Catalog()
        links.accept(loaded, failed)
    return workspace(history, links)


def test_select_product_root_and_paste_via_the_edit_actions():
    app = QApplication.instance() or QApplication(["watcad-test"])
    owner = QWidget()
    source, parent = assembly(unsaved=False), workspace()
    w = source.window
    w.busy = w.assembly.busy = False
    w.active_simulation = None
    w.documents = {1: source, 2: parent}

    def action(label, callback, shortcut=None):
        item = QAction(label, owner)
        item.triggered.connect(lambda: callback())
        return item

    w._action = action
    w.body_commands = commands = BodyCommands(w, Mock())
    for ws in (source, parent):
        ws.window, ws.scene = w, Mock()
        ws.items, ws.dof, ws.errors, ws.warnings, ws.stale = {}, {}, {}, {}, set()
        ws.tree = ProductTree(owner)
        ws.tree.bind(ws)
        ws.tree.rebuild()
    w.active_product = source
    source.tree.topLevelItem(0).setSelected(True)
    assert commands.copy_action.isEnabled()
    commands.copy_action.trigger()
    source.tree.clearSelection()
    assert not commands.copy_action.isEnabled()
    w.active_product = parent
    parent.tree.topLevelItem(0).setSelected(True)
    assert commands.paste_action.isEnabled()
    refresh = parent.changed
    parent.changed = lambda: (refresh(), parent.tree.rebuild())
    commands.paste_action.trigger()
    row = parent.tree.topLevelItem(0).child(0)
    assert row.text(0) == "Assembly (Assembly.1)"
    assert row.childCount() == 5
    assert not commands.copy_action.isEnabled()
    assert not owner.isVisible()
    owner.deleteLater()
    app.processEvents()


@pytest.mark.parametrize("unsaved", [False, True])
def test_bolted_plate_paste_twice_after_source_closed(unsaved):
    source = assembly(unsaved=unsaved)
    source.catalog.register(Reference.capture(ProductHistory()))  # unrelated cached document
    clip = source.copy_component()
    assert len(clip.links.current) == 2
    parent = workspace()
    parent.paste(clip)
    parent.paste(clip)
    parent.error.assert_not_called()
    assert not parent.resolved.errors and not parent.resolved.stale
    assert len(parent.parts) == 10
    assert len({id(snapshot) for _, snapshot, _ in parent.parts.values()}) == 2
    first, second = parent.history.document.nodes
    assert [first["name"], second["name"]] == ["Assembly.1", "Assembly.2"]
    assert first["kind"] == second["kind"] == "Product"
    assert link_key(first) == link_key(second) == history_key(source.history)
    assert len(source.history.document.constraints) == 9 and not parent.history.document.constraints
    assert parent.history.undo()
    parent.changed()
    assert len(parent.parts) == 5
    assert parent.history.redo()
    parent.changed()
    assert len(parent.parts) == 10
    if unsaved:
        parent.open_node(first["id"])
        reopened, _, links = parent.window.add_document.call_args.args
        assert len(links.resolve(reopened.document, reopened.session.document_id).parts) == 5


def test_paste_open_assembly_uses_current_links_inside_internal_child():
    source, parent = workspace(), workspace()
    clip = source.copy_component()
    source.paste(assembly(unsaved=False).copy_component())
    parent.window.documents = {1: source, 2: parent}
    group = parent.history.document.add_node("Internal")
    parent.tree.keys.return_value = [("node", group["id"])]
    parent.paste(clip)
    parent.error.assert_not_called()
    child, = parent.history.document.children(group["id"])
    assert child["revision"] == source.history.session.model_revision
    assert len(parent.parts) == 5


def test_update_after_saved_subassembly_is_added_to_an_open_unsaved_child():
    child, parent = workspace(), workspace()
    parent.window.documents = {1: child, 2: parent}
    parent.paste(child.copy_component())
    child.paste(assembly(unsaved=False).copy_component())
    parent.catalog.watch(parent.window.documents.values())
    parent.changed()
    assert len(parent.resolved.stale) == 1 and not parent.parts
    updated = parent.catalog.resolve(parent.history.draft(), parent.history.session.document_id, update=True)
    assert not updated.errors and len(updated.parts) == 5


def test_changed_reference_with_a_cycle_is_rejected_even_before_update():
    parent, middle, source = workspace(), workspace(), workspace()
    source.paste(middle.copy_component())
    middle.paste(parent.copy_component())
    source.catalog.watch([middle, parent])
    parent.paste(source.copy_component())
    assert "Circular" in str(parent.error.call_args.args[0])
    assert not parent.history.document.nodes and not parent.catalog.current


def test_self_and_indirect_cycles_or_missing_references_do_not_change_target():
    parent, child = workspace(), workspace()
    before = parent.catalog
    parent.paste(parent.copy_component())
    assert "itself" in str(parent.error.call_args.args[0])
    child.paste(parent.copy_component())
    parent.paste(child.copy_component())
    assert "Circular" in str(parent.error.call_args.args[0])
    incomplete = assembly(unsaved=True)
    incomplete.catalog.current.clear()
    parent.paste(incomplete.copy_component())
    assert "Relink" in str(parent.error.call_args.args[0])
    assert not parent.history.document.nodes and not parent.history.undo_stack
    assert parent.catalog is before and not before.current


def test_same_path_with_a_different_product_id_does_not_redirect_existing_instances(tmp_path):
    first, other, parent = workspace(), workspace(), workspace()
    first.history.session.path = other.history.session.path = tmp_path / "Shared.watProduct"
    parent.paste(first.copy_component())
    previous = parent.history.draft()
    parent.window.documents = {1: other}
    parent.paste(other.copy_component())
    assert "different document ID" in str(parent.error.call_args.args[0])
    assert parent.history.document == previous
    assert history_key(parent.catalog.current[str(first.history.session.path)].history) == history_key(first.history)


def test_closed_unsaved_assembly_first_save_repaste_and_reopen(tmp_path):
    source = assembly(unsaved=True)
    clip = source.copy_component()
    parent = workspace()
    parent.paste(clip)
    parent.window.body_commands.component = clip
    parent.window.documents = {1: parent}
    plan = SavePlan(DocumentGraph.collect([parent], lambda ws: None))
    key = history_key(parent.history)
    plan.save(key, tmp_path / "Parent.watProduct")
    assert len(plan.reasons) == 3
    for child in list(plan.reasons):
        plan.save(child, tmp_path / plan.entries[child].name)
    results = execute(plan, inspect_plan(plan))
    for result in results.values():
        PartFiles._first_save(SimpleNamespace(window=parent.window), result.history)
    assert not source.history.session.path
    assert all(not n["path"] for n in source.history.document.nodes)
    assert history_key(clip.root.history)[1] == str(tmp_path / "Assembly.watProduct")
    another = workspace()
    another.paste(clip)
    assert not another.resolved.errors and len(another.parts) == 5
    assert all(n["path"] for n in clip.root.history.document.nodes)
    loaded, failed = read(tmp_path / "Parent.watProduct")
    assert not failed and len(loaded) == 4
    root = loaded.pop(str(tmp_path / "Parent.watProduct")).history
    catalog = Catalog()
    catalog.accept(loaded, failed)
    restored = catalog.resolve(root.document, root.session.document_id)
    assert not restored.errors and not restored.stale and len(restored.parts) == 5
