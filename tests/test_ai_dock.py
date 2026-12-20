"""The chat surface can change windows without reconnecting or losing input."""

import sys
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QMainWindow, QPlainTextEdit, QWidget

from watcad.ai.dock import AIChatDock


class StubPanel(QPlainTextEdit):
    hide_requested = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.starts = self.stops = 0

    def start(self):
        self.starts += 1

    def shutdown(self):
        self.stops += 1


@pytest.fixture
def dock(monkeypatch):
    app = QApplication.instance() or QApplication(["watcad-dock"])
    monkeypatch.setitem(sys.modules, "watcad.ai.panel", SimpleNamespace(ChatPanel=StubPanel))
    window = QMainWindow()
    window.setAttribute(Qt.WA_DeleteOnClose)
    window.resize(1024, 650)
    window.setCentralWidget(QWidget())
    dock = AIChatDock(window)
    window.menuBar().addMenu("View").addAction(dock.toggleViewAction())
    window.show()
    app.processEvents()
    yield dock
    window.close()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def test_lazy_dock_detach_reattach_and_shutdown(dock):
    window = dock.parentWidget()
    action = dock.toggleViewAction()
    assert action.text() == "WATCAD AI" and not action.isChecked()
    assert dock.isHidden() and dock.panel is None
    action.trigger()
    QApplication.processEvents()
    editor = dock.panel
    assert editor.isVisible() and editor.starts == 1 and action.isChecked()
    assert window.dockWidgetArea(dock) == Qt.RightDockWidgetArea
    assert dock.width() == pytest.approx(360, abs=2)
    assert dock.pop.toolTip() == "Pop Out"
    editor.setPlainText("未送信")
    width = window.centralWidget().width()
    dock.pop.click()
    QApplication.processEvents()
    assert dock.isFloating() and dock.windowModality() == Qt.NonModal
    assert dock.pop.toolTip() == "Dock" and action.isChecked()
    assert window.centralWidget().width() > width
    dock.move(-20000, -20000)
    dock._screen_removed(None)
    QApplication.processEvents()
    assert dock.screen().availableGeometry().intersects(dock.frameGeometry())
    dock.pop.click()
    QApplication.processEvents()
    assert not dock.isFloating() and dock.widget() is editor
    assert editor.isVisible() and editor.toPlainText() == "未送信"
    assert editor.starts == 1 and editor.stops == 0
    dock.shutdown()
    assert editor.stops == 1 and not dock.isVisible()


@pytest.mark.parametrize("source", ["x", "menu", "end", "shortcut"])
def test_close_floating_and_reopen_at_right(dock, source):
    action = dock.toggleViewAction()
    action.trigger()
    dock.pop.click()
    editor = dock.panel
    editor.setPlainText("draft")
    editor.setFocus()
    QApplication.processEvents()
    if source == "x":
        dock.dismiss.click()
    elif source == "menu":
        action.trigger()
    elif source == "end":
        editor.hide_requested.emit()
    else:
        QTest.keySequence(editor, QKeySequence(QKeySequence.Close))
    QApplication.processEvents()
    assert not dock.isVisible() and not action.isChecked()
    action.trigger()
    QApplication.processEvents()
    assert dock.isVisible() and not dock.isFloating()
    assert dock.parentWidget().dockWidgetArea(dock) == Qt.RightDockWidgetArea
    assert dock.widget() is editor and editor.starts == 1 and editor.stops == 0
    assert editor.toPlainText() == "draft"


def test_editing_shortcuts_do_not_affect_model(dock):
    window = dock.parentWidget()
    cancel = QAction("Cancel", window)
    cancel.setShortcut(QKeySequence("Esc"))
    window.addAction(cancel)
    cancelled = QSignalSpy(cancel.triggered)
    dock.toggleViewAction().trigger()
    window.activateWindow()
    dock.panel.setFocus()
    QApplication.processEvents()
    QTest.keyClick(dock.panel, Qt.Key_Escape)
    assert cancelled.count() == 0


def test_chat_lifetime_is_independent_of_parts_and_close_cancellation(monkeypatch):
    pytest.importorskip("pyvistaqt")
    from test_file_gui import ready
    from watcad.ui import ViewerWindow

    app = QApplication.instance() or QApplication(["watcad-chat-workbench"])
    monkeypatch.setitem(sys.modules, "watcad.ai.panel", SimpleNamespace(ChatPanel=StubPanel))
    window = ViewerWindow()
    window.show()
    try:
        dock = window.ai_dock
        assert not window.documents and dock.panel is None
        view = next(action.menu() for action in window.menuBar().actions() if action.text() == "View")
        assert dock.toggleViewAction() in view.actions()
        dock.toggleViewAction().trigger()
        editor = dock.panel
        editor.setPlainText("draft")
        window.sample_action.trigger()
        ready(window)
        assert window.viewport.isValid() and window.can_switch()
        first = window.active_key
        dock.pop.click()
        window.new_action.trigger()
        ready(window)
        window.workspace.set_windowed(True)
        assert window.active_key != first and window.activate_document(first)
        assert dock.isFloating() and dock.panel is editor
        window.close_all_action.trigger()
        ready(window)
        assert not window.documents and dock.isVisible()
        assert editor.toPlainText() == "draft" and editor.starts == 1
        with monkeypatch.context() as patch:
            patch.setattr(window.files, "close_all", lambda **kwargs: False)
            assert not window.close()
        assert editor.stops == 0 and dock.isVisible()
        assert window.close() and editor.stops == 1
    finally:
        if window in app.topLevelWidgets():
            window.close()
        app.processEvents()
