"""Exercise script drags through the same simulated Qt events as ShapeSets."""

from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QTreeWidgetItem

from test_shapeset_drag import drag
from watcad.chrome import SpecificationTree, TreeInsertion
from watcad.producttree import ProductTree
from watcad.pyscript.library import ROOT, ScriptLibrary
from watcad.pyscript.tree import refresh_rows
from watcad.sim.tree import SimulationTree


@pytest.fixture(params=("part", "product", "simulation"))
def tree(request):
    app = QApplication.instance() or QApplication(["script-tree"])
    if request.param == "part":
        view = SpecificationTree(None)
        root, owner, anchor = ("part", None), ("body", 3), ("body", 3)
    elif request.param == "product":
        view = ProductTree(None)
        view.ws = SimpleNamespace(window=SimpleNamespace(can_switch=lambda: True))
        root, owner, anchor = ("node", "root"), ("node", "part"), ("node", "part")
    else:
        view = SimulationTree(SimpleNamespace(ws=SimpleNamespace(viewport=None), active=False))
        root, owner, anchor = ("root", None, None), ("results", None, "study"), ("results", "study")
    view.resize(330, 400)
    view.setSelectionMode(view.SelectionMode.ExtendedSelection)
    view.rows = {}
    for key in (root, owner):
        parent = view if key == root else view.rows[root]
        row = view.rows[key] = QTreeWidgetItem(parent, [str(key)])
        row.setData(0, Qt.ItemDataRole.UserRole, key)
    library = ScriptLibrary()
    first = library.add_folder()
    second = library.add_folder()
    inner = library.add_folder(("folder", first))
    a = library.add_script(inner, "A", "")
    b = library.add_script(inner, "B", "")
    c = library.add_script(inner, "C", "")
    moves = []

    def move(keys, parent, before):
        moves.append((keys, parent, before))
        library.move([key[1] for key in keys], parent, before)
        library.validate({ROOT, anchor})

    doc = SimpleNamespace(scripts=library)
    commands = SimpleNamespace(can_edit=lambda: True, move=move, owner=doc,
                               editors=lambda: (), candidates=lambda owner: ())
    refresh_rows(SimpleNamespace(scripts=commands), view, view.rows, doc)
    view.expandAll()
    view.show()
    app.processEvents()
    keys = {key[1]: key for key in view.rows}
    view.root, view.owner, view.anchor = root, owner, anchor
    view.first, view.second, view.inner = keys[first], keys[second], keys[inner]
    view.a, view.b, view.c = keys[a], keys[b], keys[c]
    view.moves = moves
    yield view
    view.close()
    view.deleteLater()
    app.processEvents()


def test_folder_moves_descendants_to_document_anchor_once(tree, monkeypatch):
    drag(tree, monkeypatch, [tree.inner, tree.first], tree.owner)
    assert tree.moves == [([tree.first], tree.anchor, None)]


def test_reorder_scripts_in_tree_order(tree, monkeypatch):
    drag(tree, monkeypatch, [tree.c, tree.b], tree.a, edge="top")
    assert tree.moves == [([tree.b, tree.c], tree.inner[:2], tree.a[1])]


def test_drop_inside_folder_and_out_to_root(tree, monkeypatch):
    drag(tree, monkeypatch, [tree.a], tree.second)
    drag(tree, monkeypatch, [tree.inner], None)
    assert tree.moves == [([tree.a], tree.second[:2], None), ([tree.inner], ROOT, None)]


def test_reject_cycles_cad_mixes_and_loose_scripts(tree, monkeypatch):
    drag(tree, monkeypatch, [tree.first], tree.inner)
    drag(tree, monkeypatch, [tree.inner], tree.a, edge="top")
    drag(tree, monkeypatch, [tree.a], tree.root)
    drag(tree, monkeypatch, [tree.b], tree.second, edge="top")
    drag(tree, monkeypatch, [tree.first, tree.owner], tree.second)
    tree.script_commands.can_edit = lambda: False
    drag(tree, monkeypatch, [tree.a], tree.second)
    assert not tree.moves


def test_cad_gaps_still_end_before_scripts(tree):
    if len(tree.owner) == 2:
        assert tree._gap(tree.rows[tree.owner], True)[0] == TreeInsertion(tree.root)
    else:
        # Face Groups and PartBody belong to the referenced Part.
        item = QTreeWidgetItem(tree.rows[tree.root], ["Face Group"])
        for key in (("body", None, None), ("group", "id", None)):
            item.setData(0, Qt.ItemDataRole.UserRole, key)
            assert not tree._draggable(item)


def test_sort_folders_above_a_sibling_and_nest(tree, monkeypatch):
    drag(tree, monkeypatch, [tree.second], tree.first, edge="top")
    drag(tree, monkeypatch, [tree.second], tree.first)
    assert tree.moves == [([tree.second], ROOT, tree.first[1]), ([tree.second], tree.first[:2], None)]
