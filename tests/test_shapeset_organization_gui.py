"""Mixed construction element gestures and command transactions."""
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QComboBox, QDialog, QInputDialog, QListWidget, QPushButton

from test_geometry_workbench import window
from test_part_tree import actions, choose, click, context
from test_shapeset_drag import drag
from test_shapeset_organization import model
from watcad.document import evaluate


def populate(w):
    doc, first, other, *keys = model()
    w.history.commit(doc, evaluate(doc))
    w._show_document()
    w.tree.rows = w.items
    return ("group", first), ("group", other), *keys


def children(w, key):
    row = w.items[key]
    return [row.child(i).data(0, Qt.ItemDataRole.UserRole) for i in range(row.childCount())]


def test_drag_and_wrap_multiple_elements_without_modeling(window, monkeypatch):
    w = window
    first, child, a, b, c, line = populate(w)
    h = w.history
    snap = h.snapshot
    step_ids = h.document.step_ids()
    count = len(h.undo_stack)
    assert drag(w.tree, monkeypatch, [a], ("body", 0))[1] == (False, None)
    assert drag(w.tree, monkeypatch, [line, a], child, edge="top")[-1][0]
    assert children(w, first) == [a, line, child, b, c]
    assert len(h.undo_stack) == count + 1
    assert drag(w.tree, monkeypatch, [a, line], child)[-1][0]
    assert children(w, first) == [child, b, c]
    assert children(w, child) == [a, line]
    click(w, child)
    click(w, b, Qt.KeyboardModifier.ControlModifier)
    choose(context(w, child), "Group into New ShapeSet")
    wrap = "group", h.active_geometry_group_id
    assert children(w, first) == [wrap, c]
    assert children(w, wrap) == [child, b]
    assert h.document.step_ids() == step_ids
    assert h.snapshot is snap
    choose(context(w, wrap), "Hide")
    choose(context(w, wrap), "Remove ShapeSet")
    assert children(w, first) == [child, b, c]
    assert h.active_geometry_group_id == first[1]
    assert set(w.viewport.geometry_layer.actors) == {c[1]}
    w.undo()
    assert children(w, wrap) == [child, b]
    assert set(w.viewport.geometry_layer.actors) == {c[1]}
    w.redo()
    assert set(w.viewport.geometry_layer.actors) == {c[1]}
    choose(context(w, first), "Show Components")
    assert set(w.viewport.geometry_layer.actors) == {i for _, i in (a, b, c, line)}
    choose(context(w, first), "Hide Components")
    assert not w.viewport.geometry_layer.actors
    assert first[1] not in h.hidden_geometry
    choose(context(w, b), "Show")
    assert set(w.viewport.geometry_layer.actors) == {b[1]}
    assert h.document.step_ids() == step_ids
    assert h.snapshot is snap


def test_sort_and_rename_from_tree(window, monkeypatch):
    w = window
    first, child, a, b, c, line = populate(w)
    click(w, line)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("基準線", True))
    QTest.keyClick(w.tree, Qt.Key.Key_F2)
    assert w.items[line].text(0) == "基準線"
    assert drag(w.tree, monkeypatch, [line], a, edge="top")[-1][0]
    assert children(w, first) == [child, line, a, b, c]
    choose(context(w, first), "Auto Sort")
    assert children(w, first) == [child, a, b, line, c]

    def reorder(panel):
        assert panel.windowTitle() == "Reorder Children"
        down = next(b for b in panel.findChildren(QPushButton) if b.text() == "Move Down")
        down.click()
        return True

    monkeypatch.setattr(QDialog, "exec", reorder)
    choose(context(w, first), "Reorder Children...")
    assert children(w, first) == [a, child, b, line, c]
    w.undo()
    assert children(w, first) == [child, a, b, line, c]
    menu = context(w, first)
    assert "Remove ShapeSet" not in actions(menu)
    menu.close()


def test_parent_preview_and_cancel(window, monkeypatch):
    w = window
    first, child, a, b, c, line = populate(w)
    count = len(w.history.undo_stack)
    accept = False

    def preview(panel):
        assert panel.windowTitle() == "Move to ShapeSet"
        target, mode = panel.findChildren(QComboBox)
        target.setCurrentIndex(target.findData(child[1]))
        mode.setCurrentIndex(1)
        assert panel.findChild(QListWidget).count() == 3
        assert w.viewport.geometry_layer.selected == {i for _, i in (a, b, line)}
        return accept

    monkeypatch.setattr(QDialog, "exec", preview)
    choose(context(w, line), "Move with Parents...")
    assert len(w.history.undo_stack) == count
    assert children(w, child) == []
    accept = True
    choose(context(w, line), "Move with Parents...")
    assert len(w.history.undo_stack) == count + 1
    assert children(w, child) == [a, b, line]
    assert children(w, first) == [child, c]
    w.undo()
    assert children(w, first) == [child, a, b, c, line]
