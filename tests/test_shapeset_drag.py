"""Exercise the real tree selection and drag events without an OS drag loop."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QDrag, QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTreeWidgetItem

from watcad import chrome


PART, BODY, EXTRA = ("part", None), ("body", 0), ("body", 8)
FIRST, SECOND, OTHER = ("group", 1), ("group", 2), ("group", 3)
SKETCH = ("sketch", 6)


@pytest.fixture
def tree():
    app = QApplication.instance() or QApplication(["shapeset-tree"])
    view = chrome.SpecificationTree(None)
    view.setSelectionMode(view.SelectionMode.ExtendedSelection)
    view.resize(280, 300)
    view.rows = {}
    for key in (PART, BODY, EXTRA, FIRST, SECOND, OTHER, SKETCH):
        parent = view if key == PART else view.rows[PART]
        row = view.rows[key] = QTreeWidgetItem(parent, [str(key)])
        row.setData(0, Qt.ItemDataRole.UserRole, key)
    view.expandAll()
    view.show()
    app.processEvents()
    view.can_move_sets = lambda keys, dest: True
    view.moves = []
    view.move_sets = lambda keys, dest: view.moves.append((keys, dest))
    yield view
    view.close()
    view.deleteLater()
    app.processEvents()


def location(tree, key):
    rect = tree.visualItemRect(tree.rows[key])
    return QPoint(rect.left() + 20, rect.center().y())


def drag(tree, monkeypatch, keys, target, *, edge=None, foreign=False, block_on_release=False):
    class Source:
        def source(self):
            return None if foreign else tree

    class Enter(Source, QDragEnterEvent):
        pass

    class Move(Source, QDragMoveEvent):
        pass

    class Drop(Source, QDropEvent):
        pass

    events = []
    start = location(tree, keys[0])
    if target is None:
        end = QPoint(85, tree.viewport().height() - 28)
        assert tree.itemAt(end) is None
    else:
        end = location(tree, target)
        rect = tree.visualItemRect(tree.rows[target])
        if edge:
            end.setY(rect.top() + 1 if edge == "top" else rect.bottom() - 1)
    viewport = tree.viewport()
    left = Qt.MouseButton.LeftButton
    ctrl = Qt.KeyboardModifier.ControlModifier
    plain = Qt.KeyboardModifier.NoModifier

    class ControlledDrag(QDrag):
        def exec(self, action):
            def send(event):
                QApplication.sendEvent(viewport, event)
                events.append((event.isAccepted(), tree.drop_target))
                return event.isAccepted()

            args = action, self.mimeData(), left, plain
            if not send(Enter(QPointF(start), *args)):
                return Qt.DropAction.IgnoreAction
            tree.update_mask()
            assert tree.mask().isEmpty()
            if not send(Move(QPointF(end), *args)):
                send(QDragLeaveEvent())
                return Qt.DropAction.IgnoreAction
            if isinstance(tree.drop_target, chrome.TreeInsertion):
                assert tree._drop_line is not None
                tree.viewport().repaint()
            if block_on_release:
                tree.can_move_sets = lambda *args: False
            if send(Drop(QPointF(end), *args)):
                return action
            return Qt.DropAction.IgnoreAction

    monkeypatch.setattr(chrome, "QDrag", ControlledDrag)
    for i, key in enumerate(keys):
        QTest.mouseClick(viewport, left, ctrl if i else plain, location(tree, key))
    QTest.mousePress(viewport, left, plain, start)
    QTest.mouseMove(viewport, end)
    QTest.mouseRelease(viewport, left, plain, end)
    assert not tree.acceptDrops() and not viewport.acceptDrops()
    assert tree.drop_target is None
    assert tree._drop_line is None
    return events


@pytest.mark.parametrize("destination", [PART, BODY, EXTRA, OTHER])
def test_drop_keeps_selection_and_delegates_reparenting(tree, monkeypatch, destination):
    events = drag(tree, monkeypatch, [FIRST, SECOND], destination)
    assert events == [(True, None), (True, destination), (True, None)]
    assert tree.moves == [([FIRST, SECOND], destination)]
    assert tree.rows[FIRST].parent() is tree.rows[PART]
    assert tree.rows[SECOND].parent() is tree.rows[PART]


def test_single_and_multiple_groups_only(tree, monkeypatch):
    assert not drag(tree, monkeypatch, [FIRST, SKETCH], BODY)
    assert not drag(tree, monkeypatch, [BODY], FIRST)
    drag(tree, monkeypatch, [FIRST], BODY)
    assert tree.moves == [([FIRST], BODY)]


def test_revalidate_on_release_and_disallow_foreign_drags(tree, monkeypatch):
    assert drag(tree, monkeypatch, [FIRST], BODY, foreign=True) == [(False, None)]
    assert drag(tree, monkeypatch, [FIRST], SKETCH)[1] == (False, None)
    assert drag(tree, monkeypatch, [FIRST, SECOND], SECOND)[1] == (False, None)
    assert drag(tree, monkeypatch, [FIRST], BODY, block_on_release=True)[-1] == (False, None)
    assert drag(tree, monkeypatch, [FIRST], EXTRA)[1] == (False, None)
    assert not tree.moves


def test_gap_targets_and_partbody_pin(tree, monkeypatch):
    assert drag(tree, monkeypatch, [FIRST], BODY, edge="top")[1] == (False, None)
    assert not drag(tree, monkeypatch, [BODY], OTHER, edge="top")
    gap = chrome.TreeInsertion(PART, EXTRA)
    for target, edge in ((EXTRA, "top"), (BODY, "bottom")):
        assert drag(tree, monkeypatch, [SECOND, FIRST], target, edge=edge)[1] == (True, gap)
        assert tree.moves[-1] == ([FIRST, SECOND], gap)
    assert drag(tree, monkeypatch, [EXTRA], FIRST, edge="top")[1] == (True, chrome.TreeInsertion(PART, FIRST))
    assert drag(tree, monkeypatch, [FIRST], None)[1] == (True, chrome.TreeInsertion(PART))
    assert not tree.mask().contains(QPoint(85, tree.viewport().height() - 28))
