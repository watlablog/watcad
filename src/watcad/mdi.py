"""Document presentation for the shared workbench.

Keep each renderer in one QMdiSubWindow for its lifetime. A separate tab bar
lets the shell veto switches and closes before Qt touches a live editor.
"""

from contextlib import contextmanager
from math import ceil, sqrt

from PySide6.QtCore import QEvent, QPointF, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QBrush, QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import (
    QApplication, QMdiArea, QMdiSubWindow, QProxyStyle, QStyle, QStyleOptionTitleBar, QTabBar,
    QVBoxLayout, QWidget,
)

from .branding import workspace_logo
from .chrome import tool_icon


_FRAMED = (Qt.SubWindow | Qt.WindowTitleHint | Qt.WindowSystemMenuHint
           | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint)
_BORDERLESS = Qt.SubWindow | Qt.FramelessWindowHint


class _FrameStyle(QProxyStyle):
    def styleHint(self, hint, option=None, widget=None, returnData=None):
        # macOS's global menu bar cannot reliably host child window controls.
        # Keep the title bar, including Restore, inside the maximized child.
        if hint == QStyle.StyleHint.SH_Workspace_FillSpaceOnMaximize:
            return 1
        return super().styleHint(hint, option, widget, returnData)

    def drawComplexControl(self, control, option, painter, widget=None):
        # Focus may be in a shared toolbar or in a modeless editor. Keep the
        # edit target identifiable even when macOS deactivates the MDI area.
        if control == QStyle.CC_TitleBar and isinstance(widget, _DocumentWindow):
            option = QStyleOptionTitleBar(option)
            active = Qt.WindowActive.value | QStyle.State_Active.value
            if widget.key == widget.owner.current:
                option.titleBarState |= active
                option.state |= QStyle.State_Active
                option.palette.setCurrentColorGroup(QPalette.Active)
                option.palette.setColor(QPalette.Highlight, QColor("#246490"))
                option.palette.setColor(QPalette.HighlightedText, QColor("#ffffff"))
            else:
                option.titleBarState &= ~active
                option.state &= ~QStyle.State_Active
        super().drawComplexControl(control, option, painter, widget)


class _DocumentArea(QMdiArea):
    """Paint the empty state behind documents without an input overlay."""

    def __init__(self):
        super().__init__()
        self.setBackground(QBrush(Qt.white))
        self._logo = workspace_logo()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.subWindowList():
            return
        view = self.viewport()
        bounds = QSize(min(960, round(view.width() * .60)), view.height())
        # Apply opacity once to the complete logo, including the overlapping letters.
        image = self._logo.pixmap(bounds, view.devicePixelRatioF())
        size = image.deviceIndependentSize()
        origin = QPointF((view.width() - size.width()) / 2, (view.height() - size.height()) / 2)
        with QPainter(view) as painter:
            painter.setOpacity(.18)
            painter.drawPixmap(origin, image)


class _DocumentWindow(QMdiSubWindow):
    def __init__(self, owner, key):
        super().__init__()
        self.owner, self.key = owner, key
        self.placement = None
        self.setWindowIcon(tool_icon("Isometric"))
        self.refresh_inputs = QTimer(self, singleShot=True)
        self.refresh_inputs.timeout.connect(self.watch_inputs)

    def watch_inputs(self):
        """Route the first click before a background document's own pickers."""
        self.refresh_inputs.stop()
        if not self.owner.windowed or self.key not in self.owner.windows:
            return
        self.installEventFilter(self.owner)
        for widget in self.findChildren(QWidget):
            widget.installEventFilter(self.owner)

    def closeEvent(self, event):
        # The shell may need to complete an asynchronous save first.
        event.ignore()
        self.owner.request_close(self.key)


def _layout_icon(mode):
    pixmap = QPixmap(40, 40)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setPen(QColor("#233950"))
    rows = 1 if mode == "horizontal" else 2
    cols = 1 if mode == "vertical" else 2
    for row in range(rows):
        for col in range(cols):
            painter.setBrush(QColor("#ffba50" if not (row or col) else "#88c5e0"))
            painter.drawRect(1 + col * 9, 2 + row * 8, 18 // cols - 2, 16 // rows - 2)
    painter.end()
    return QIcon(pixmap)


class MdiWorkspace(QWidget):
    """Present Part viewports by runtime key. Only user gestures emit requests."""

    activated = Signal(int)
    close_requested = Signal(int)
    blocked = Signal()

    def __init__(self, parent, menu):
        super().__init__(parent)
        self.menu = menu
        self.windowed = self.locked = self._changing = False
        self.current = None
        self.windows = {}
        self.documents = {}
        badge = QPixmap(32, 32)
        badge.fill(Qt.transparent)
        with QPainter(badge) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setBrush(QColor("#ffac37"))
            painter.setPen(QColor("#a55c00"))
            painter.drawEllipse(7, 7, 18, 18)
        self._modified_badge = QIcon(badge)
        # QWidget does not own its QStyle. Keep the style alive even when
        # windows detached from the area are awaiting deferred deletion.
        app = QApplication.instance()
        self._style = app.findChild(_FrameStyle)
        if self._style is None:
            self._style = _FrameStyle("Fusion")
            self._style.setParent(app)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.tabs = tabs = QTabBar()
        tabs.setObjectName("DocumentTabs")
        tabs.setAccessibleName("Open documents")
        tabs.setStyle(self._style)
        tabs.setExpanding(False)
        tabs.setUsesScrollButtons(True)
        tabs.setElideMode(Qt.ElideNone)
        tabs.setTabsClosable(True)
        tabs.setFocusPolicy(Qt.NoFocus)
        tabs.setStyleSheet("""
            QTabBar { background: #cad1d8; }
            QTabBar::tab { padding: 4px 9px; color: #374956; background: #dce2e8;
                           border-right: 1px solid #abb8c3; border-top: 3px solid transparent; }
            QTabBar::tab:hover { background: #edf4f8; }
            QTabBar::tab:selected { color: #103552; background: white; border-top-color: #e79525; }
            QTabBar::scroller { width: 44px; }
            QTabBar QToolButton { padding: 0; border: 1px solid #acb8c0; background: #e4e9ee; }
            QTabBar QToolButton:hover { background: #f5faff; }
        """)
        tabs.currentChanged.connect(self._tab_changed)
        tabs.tabCloseRequested.connect(lambda index: self.request_close(tabs.tabData(index)))
        tabs.hide()
        layout.addWidget(tabs)
        self.area = _DocumentArea()
        self.area.setOption(QMdiArea.DontMaximizeSubWindowOnActivation, True)
        self.area.subWindowActivated.connect(self._window_changed)
        layout.addWidget(self.area)
        self.modes = {}
        for windowed, label in ((False, "Tabbed Mode"), (True, "Windowed Mode")):
            action = menu.addAction(label)
            action.setCheckable(True)
            action.triggered.connect(lambda checked=False, state=windowed: self.set_windowed(state))
            self.modes[windowed] = action
        menu.addSeparator()
        self.layouts = {}
        for mode in ("tile", "horizontal", "vertical"):
            action = menu.addAction(_layout_icon(mode), mode.title())
            action.triggered.connect(lambda checked=False, key=mode: self.arrange(key))
            self.layouts[mode] = action
        menu.addSeparator()
        self._sync_menu()
        # Never use a Python application-wide filter here. PySide can try to
        # wrap a private WebEngine object during QWebEngineUrlRequestJob
        # construction, before even entering eventFilter (macOS SIGSEGV).
        self.area.viewport().installEventFilter(self)

    @contextmanager
    def _changing_windows(self):
        """Suppress transient activations as Qt shows, hides or removes windows."""
        previous, self._changing = self._changing, True
        try:
            yield
        finally:
            self._changing = previous

    def _sync_menu(self):
        for mode, action in self.modes.items():
            action.setChecked(mode == self.windowed)
        for action in self.layouts.values():
            action.setEnabled(self.windowed and len(self.windows) > 1 and not self.locked)
        for key, action in self.documents.items():
            action.setChecked(key == self.current)

    def set_locked(self, locked):
        self.locked = locked
        if locked and self.current is not None and self.windows[self.current].isMinimized():
            self.activate(self.current)
        self._sync_menu()

    def add_document(self, key, widget, label, tooltip):
        with self._changing_windows():
            window = self.windows[key] = _DocumentWindow(self, key)
            window.setStyle(self._style)
            window.setWidget(widget)
            window.windowStateChanged.connect(self._state_changed)
            self.area.addSubWindow(window, _FRAMED if self.windowed else _BORDERLESS)
            if len(self.windows) == 1:
                self.area.viewport().update()
            index = self.tabs.addTab("")
            self.tabs.setTabData(index, key)
            action = self.documents[key] = QAction(self.menu)
            action.setCheckable(True)
            action.triggered.connect(lambda checked=False: self._select(key, reveal=True))
            self.menu.addAction(action)
            self.set_title(key, label, tooltip)
            self.tabs.setVisible(not self.windowed)
            if self.windowed:
                self._cascade(window, index)
                window.show()
                window.watch_inputs()
            else:
                window.hide()
            self._sync_menu()

    def set_title(self, key, label, tooltip, *, related_dirty=False, page_icon=None):
        index = list(self.windows).index(key)
        self.windows[key].setWindowTitle(label)
        escaped = label.replace("&", "&&")
        self.tabs.setTabText(index, escaped)
        self.tabs.setTabToolTip(index, tooltip)
        badge = page_icon or (self._modified_badge if related_dirty else QIcon())
        self.tabs.setTabIcon(index, badge)
        self.windows[key].setWindowIcon(badge)
        self.documents[key].setIcon(badge)
        self.documents[key].setText(f"{index + 1}  {escaped}")
        self.documents[key].setToolTip(tooltip)

    def remove_document(self, key):
        with self._changing_windows():
            index = list(self.windows).index(key)
            window = self.windows.pop(key)
            if self.current == key:
                self.current = None
            window.hide()
            self.area.removeSubWindow(window)
            if not self.windows:
                self.area.viewport().update()
            # The caller disposes the renderer before the deferred deletion.
            window.deleteLater()
            action = self.documents.pop(key)
            self.menu.removeAction(action)
            action.deleteLater()
            self.tabs.removeTab(index)
            self.tabs.setVisible(bool(self.windows) and not self.windowed)
            for i, other in enumerate(self.windows):
                self.documents[other].setText(f"{i + 1}  {self.tabs.tabText(i)}")
            self._sync_menu()

    def activate(self, key):
        """Display the shell's chosen document, including during batch Open."""
        window = self.windows[key]
        if key == self.current and not window.isMinimized() and not window.isHidden():
            return
        with self._changing_windows():
            if not self.windowed:
                if self.current is not None:
                    self.windows[self.current].hide()
                window.setGeometry(self.area.viewport().rect())
            previous, self.current = self.current, key
            self.tabs.setCurrentIndex(list(self.windows).index(key))
            if window.isMinimized():
                window.showNormal()
            window.show()
            self.area.setActiveSubWindow(window)
            window.raise_()
            if previous is not None:
                self.windows[previous].update()
                # The workbench may have installed new filters while active.
                # Reinstall last so activation precedes a consuming picker.
                if self.windowed and previous != key:
                    self.windows[previous].watch_inputs()
            window.update()
            if self.windowed and not window.geometry().intersects(self.area.viewport().rect()):
                QTimer.singleShot(0, self, self._reveal_current)
            self._sync_menu()

    def _select(self, key, *, reveal=False):
        if self._changing or key not in self.windows:
            return
        changed = key != self.current
        if self.locked:
            with self._changing_windows():
                if self.current is not None:
                    self.tabs.setCurrentIndex(list(self.windows).index(self.current))
                    self.area.setActiveSubWindow(self.windows[self.current])
                self._sync_menu()
            if changed:
                self.blocked.emit()
            return
        self.activate(key)
        self._sync_menu()
        if changed:
            self.activated.emit(key)
        if reveal:
            self._reveal_current()

    def _reveal_current(self):
        """Window-menu choices may be beyond the edge of a large layout."""
        if self.windowed and self.current is not None:
            frame = self.windows[self.current].geometry()
            view = self.area.viewport().rect()
            xbar, ybar = self.area.horizontalScrollBar(), self.area.verticalScrollBar()
            xbar.setValue(xbar.value() + min(frame.x(), max(0, frame.right() - view.right())))
            ybar.setValue(ybar.value() + min(frame.y(), max(0, frame.bottom() - view.bottom())))

    def _tab_changed(self, index):
        if index >= 0 and not self.windowed:
            self._select(self.tabs.tabData(index))

    def _window_changed(self, window):
        if window and self.windowed and not window.isMinimized():
            self._select(window.key)

    def _state_changed(self, before, after):
        if self._changing or not self.windowed or not (before ^ after) & Qt.WindowMinimized:
            return
        # Qt completes changes to the stacking order after windowStateChanged.
        key = self.sender().key
        QTimer.singleShot(0, self, lambda: self._after_minimize(key))

    def _after_minimize(self, key):
        if key not in self.windows or not self.windowed:
            return
        if not self.windows[key].isMinimized():
            if self.area.activeSubWindow() is self.windows[key]:
                self._select(key)
            return
        if self.locked:
            if key == self.current:
                self.activate(key)
                self.blocked.emit()
            return
        if key == self.current:
            for other in reversed(self.area.subWindowList(QMdiArea.StackingOrder)):
                if not other.isMinimized():
                    self._select(other.key)
                    break

    def request_close(self, key):
        if self.locked:
            self.blocked.emit()
        elif key in self.windows:
            self.close_requested.emit(key)

    def _cascade(self, window, index):
        size = self.area.viewport().size()
        width, height = max(240, size.width() * 2 // 3), max(170, size.height() * 2 // 3)
        offset = 28 * (index % max(1, (min(size.width() - width, size.height() - height) // 28 + 1)))
        window.setGeometry(offset, offset, width, height)

    def set_windowed(self, windowed):
        if self.locked or self.windowed == windowed:
            self._sync_menu()
            if self.locked and self.windowed != windowed:
                self.blocked.emit()
            return
        with self._changing_windows():
            if not windowed:
                for window in self.windows.values():
                    minimized, maximized = window.isMinimized(), window.isMaximized()
                    window.showNormal()
                    window.placement = window.geometry(), minimized, maximized
                for window in self.windows.values():
                    window.hide()
                    window.setWindowFlags(_BORDERLESS)
            self.windowed = windowed
            self.tabs.setVisible(bool(self.windows) and not windowed)
            self.layout().activate()
            policy = Qt.ScrollBarAsNeeded if windowed else Qt.ScrollBarAlwaysOff
            self.area.setHorizontalScrollBarPolicy(policy)
            self.area.setVerticalScrollBarPolicy(policy)
            if windowed:
                for index, (key, window) in enumerate(self.windows.items()):
                    window.setWindowFlags(_FRAMED)
                    if window.placement:
                        geometry, minimized, maximized = window.placement
                        window.setGeometry(geometry)
                    else:
                        self._cascade(window, index)
                        minimized = maximized = False
                    window.show()
                    if minimized and key != self.current:
                        window.showMinimized()
                    elif maximized:
                        window.showMaximized()
                    window.watch_inputs()
            if self.current is not None:
                key, self.current = self.current, None
                self.activate(key)
            self._sync_menu()

    def arrange(self, mode):
        if not self.windowed or not self.windows or self.locked:
            return
        with self._changing_windows():
            xbar, ybar = self.area.horizontalScrollBar(), self.area.verticalScrollBar()
            xbar.setValue(0)
            ybar.setValue(0)
            for window in self.windows.values():
                window.showNormal()
            n = len(self.windows)
            columns = {"horizontal": n, "vertical": 1, "tile": ceil(sqrt(n))}[mode]
            rows = ceil(n / columns)
            # Preserve enough room for title controls, using the MDI scroll
            # bars when a large number of documents cannot fit side-by-side.
            minimum_width = columns * max(w.minimumSizeHint().width() for w in self.windows.values())
            minimum_height = rows * max(110, max(w.minimumSizeHint().height() for w in self.windows.values()))
            width, height = self.area.width(), self.area.height()
            if minimum_width > width:
                height -= xbar.sizeHint().height()
            if minimum_height > height:
                width -= ybar.sizeHint().width()
            width, height = max(minimum_width, width), max(minimum_height, height)
            # Partition using integer boundaries, assigning the entire last row
            # even when the number of views is not a perfect square.
            for i, window in enumerate(self.windows.values()):
                row, col = divmod(i, columns)
                count = min(columns, n - row * columns)
                x, y = col * width // count, row * height // rows
                window.setGeometry(QRect(x, y, (col + 1) * width // count - x,
                                         (row + 1) * height // rows - y))
            if self.current is not None:
                self.area.setActiveSubWindow(self.windows[self.current])
                QTimer.singleShot(0, self, self._reveal_current)

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Resize and obj is self.area.viewport():
            if not self.windowed and not self._changing and self.current is not None:
                self.windows[self.current].setGeometry(obj.rect())
            return False
        if not self.windowed or self._changing or kind not in (
                QEvent.ChildPolished,
                QEvent.MouseButtonPress, QEvent.MouseButtonDblClick, QEvent.MouseButtonRelease,
                QEvent.MouseMove, QEvent.ContextMenu, QEvent.Wheel, QEvent.NativeGesture,
                QEvent.KeyPress, QEvent.KeyRelease):
            return False
        if not isinstance(obj, QWidget) or not self.area.isAncestorOf(obj):
            return False
        window = obj
        while window is not self.area and not isinstance(window, _DocumentWindow):
            window = window.parentWidget()
        if window is self.area or window.key == self.current:
            return False
        if kind == QEvent.ChildPolished:
            # Lazy preview / simulation widgets may still be in a constructor.
            # Never request event.child() here. Scan widgets on the next turn.
            window.refresh_inputs.start(0)
            return False
        if kind in (QEvent.MouseMove, QEvent.MouseButtonRelease, QEvent.KeyPress, QEvent.KeyRelease):
            return obj is not window or self.locked
        if self.locked:
            self.blocked.emit()
            return True
        if not window.isMinimized():
            self._select(window.key)
        return False
