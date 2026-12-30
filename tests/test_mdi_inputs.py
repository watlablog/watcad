"""MDI event routing without native windows, OpenGL or browser processes."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QPushButton, QWidget

from watcad.mdi import MdiWorkspace


@pytest.fixture
def area():
    app = QApplication.instance() or QApplication(["mdi-input", "-platform", "offscreen"])
    assert app.platformName() == "offscreen"
    shell = QWidget()
    shell.setAttribute(Qt.WA_DontShowOnScreen)

    class Workspace(MdiWorkspace):
        def eventFilter(self, obj, event):
            if obj is receiver:
                self.seen.append(event.type())
            return super().eventFilter(obj, event)

    receiver = QObject(shell)
    workspace = Workspace(shell, QMenu(shell))
    workspace.seen = []
    workspace.receiver = receiver
    yield workspace
    assert not shell.isVisible()
    shell.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)


def test_workspace_leaves_nonwidget_requests_alone(area):
    # The WebEngine job's parent receives ChildAdded *during* native construction.
    # Use a plain QObject here so a regression cannot crash the pytest process.
    receiver = area.receiver
    editor = QWidget()
    receiver.setParent(editor)
    area.add_document(1, editor, "Report", "")
    area.activate(1)
    area.seen.clear()
    for windowed in (False, True):
        area.set_windowed(windowed)
        child = QObject(receiver)
        receiver.setProperty("request", windowed)
        assert child.parent() is receiver
    assert area.seen == []


def test_inactive_children_switch_before_input_and_respect_lock(area):
    editor = QWidget()
    part = QWidget()
    button = QPushButton(editor)
    area.add_document(1, editor, "Report", "")
    area.add_document(2, part, "Part", "")
    area.activate(2)
    area.set_windowed(True)
    blocked, pressed = [], []
    area.blocked.connect(lambda: blocked.append(area.current))
    button.pressed.connect(lambda: pressed.append(area.current))
    area.set_locked(True)
    QTest.mouseClick(button, Qt.LeftButton)
    assert blocked == [2] and not pressed
    area.set_locked(False)
    QTest.mouseClick(button, Qt.LeftButton)
    assert pressed == [1]

    # A workbench can install a consuming filter after the window is created.
    class Picker(QObject):
        def eventFilter(self, target, event):
            if event.type() == QEvent.MouseButtonPress:
                pressed.append(area.current)
                return True
            return False

    picker = Picker(part)
    area.activate(2)
    part.installEventFilter(picker)
    area.activate(1)
    QTest.mouseClick(part, Qt.LeftButton)
    assert pressed == [1, 2]

    # A preview control can be added after the document loses focus.
    late = QPushButton(editor)
    late.pressed.connect(lambda: pressed.append(area.current))
    late.ensurePolished()
    QApplication.processEvents()
    QTest.mouseClick(late, Qt.LeftButton)
    assert pressed == [1, 2, 1]


def test_tabbed_area_resize_tracks_current_document(area):
    area.add_document(1, QWidget(), "Report", "")
    area.activate(1)
    viewport = area.area.viewport()
    old_size = viewport.size()
    viewport.resize(767, 523)
    QApplication.sendEvent(viewport, QResizeEvent(viewport.size(), old_size))
    assert area.windows[1].geometry() == viewport.rect()
