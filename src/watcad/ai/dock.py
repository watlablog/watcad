"""One lazily connected chat per workbench, independent of document windows."""

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication, QDockWidget, QFrame, QHBoxLayout, QLabel, QToolButton

from ..chrome import tool_icon


class AIChatDock(QDockWidget):
    def __init__(self, window):
        super().__init__("WATCAD AI", window)
        self.setObjectName("AIChatDock")
        self.panel = None
        self.setAllowedAreas(Qt.RightDockWidgetArea)
        title = QFrame(self)
        title.setObjectName("AIChatTitle")
        title.setStyleSheet("""
            #AIChatTitle { background: #d6dbe2; border: 1px solid #a6afbb; }
            QLabel { color: #243448; font-weight: bold; }
            QToolButton { padding: 3px; color: #243448; font-size: 18px; }
        """)
        layout = QHBoxLayout(title)
        layout.setContentsMargins(10, 3, 4, 3)
        layout.setSpacing(2)
        layout.addWidget(QLabel(self.windowTitle()), 1)
        self.pop = QToolButton()
        self.pop.setIconSize(QSize(18, 18))
        self.pop.clicked.connect(lambda: self.setFloating(not self.isFloating()))
        self.dismiss = QToolButton()
        self.dismiss.setText("×")
        self.dismiss.setToolTip("Hide")
        self.dismiss.setAccessibleName("Hide")
        self.dismiss.clicked.connect(self.close)
        for button in (self.pop, self.dismiss):
            button.setFixedSize(28, 28)
            button.setFocusPolicy(Qt.NoFocus)
            layout.addWidget(button)
        self.setTitleBarWidget(title)
        self.topLevelChanged.connect(self._sync_title)
        self._sync_title(False)
        QApplication.instance().screenRemoved.connect(self._screen_removed)
        self.hide()
        window.addDockWidget(Qt.RightDockWidgetArea, self)

    def showEvent(self, event):
        super().showEvent(event)
        if self.panel is None:
            # No authentication, network operations or credential lookup on CAD startup.
            from .panel import ChatPanel

            self.model_bridge = getattr(self.parentWidget(), "model_bridge", None)
            self.panel = ChatPanel(self)
            self.setWidget(self.panel)
            self.panel.hide_requested.connect(self.close)
            self.panel.show()
            self.parentWidget().resizeDocks([self], [360], Qt.Horizontal)
            self.panel.start()

    def _sync_title(self, floating):
        label = "Dock" if floating else "Pop Out"
        self.pop.setIcon(tool_icon(label))
        self.pop.setToolTip(label)
        self.pop.setAccessibleName(label)
        if floating:
            self._fit_screen()

    def _screen_removed(self, screen):
        # Qt migrates native windows after screenRemoved is delivered.
        QTimer.singleShot(0, self, self._fit_screen)

    def _fit_screen(self):
        if not self.isFloating():
            return
        screen = QApplication.screenAt(self.frameGeometry().center()) or self.parentWidget().screen()
        area = screen.availableGeometry()
        self.resize(self.size().boundedTo(area.size()))
        self.move(max(area.left(), min(self.x(), area.right() + 1 - self.width())),
                  max(area.top(), min(self.y(), area.bottom() + 1 - self.height())))

    def event(self, event):
        # Catch shortcuts left unhandled by text widgets before CAD actions
        # can consume them (e.g. Paste Body when a chat button has focus).
        if event.type() == QEvent.ShortcutOverride and (
            event.key() == Qt.Key_Escape or any(event.matches(key) for key in (
                QKeySequence.Copy, QKeySequence.Paste, QKeySequence.Undo, QKeySequence.Redo, QKeySequence.Close
            ))
        ):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Close):
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        super().closeEvent(event)
        if event.isAccepted() and self.isFloating():
            # Hide without discarding the session. Next show is always docked.
            self.hide()
            self.setFloating(False)

    def shutdown(self):
        if self.panel is not None:
            self.panel.shutdown()
        self.hide()
