"""Sketcher toolbar and repeatable commands in horizontal icon palettes."""

from PySide6.QtCore import QElapsedTimer, QEvent, QSettings, Qt
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QApplication, QCheckBox, QToolButton

from .chrome import ToolPalette, highlight_tool, single_activation, tool_icon
from .sketchui import DIMENSIONS, SketchEditor


GEOMETRY = {
    "line": "Line", "profile": "Profile", "rectangle": "Rectangle", "circle": "Circle",
    "arc": "Arc", "point": "Point", "axis": "Construction Axis",
}
SETTINGS = (("Grid", "grid"), ("Auto Constraints", "auto"),
            ("Show Constraints", "show_constraints"), ("Show Dimensions", "show_dimensions"))


def _active_tool(editor):
    # Numeric input can also start a dimension from a preselection in Select.
    return "dimension" if editor.tool in DIMENSIONS or editor.dimensions.active else editor.tool


def _activate(window, tool, *, repeat=False):
    """Toggle only toolbar requests. Scripts still set a tool explicitly."""
    editor = window.panel
    if not isinstance(editor, SketchEditor):
        return
    if tool == _active_tool(editor):
        if not repeat:
            # Discard the whole pending command, including nested numeric input.
            window.set_sketch_tool("Select")
            return
        if not editor.solving:
            # The first click already started the tool. Keep its preview intact.
            editor.repeat = True
            editor.draw()
            return
    window.set_sketch_tool(tool, repeat=repeat)


class SketchButton(QToolButton):
    def __init__(self, bar, name, title, repeat=None):
        super().__init__(bar)
        self.repeat_action = repeat
        self.setObjectName(name)
        self.setIcon(tool_icon(name))
        self.setIconSize(bar.iconSize())
        self.setToolTip(title)
        self.setAccessibleName(title)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        bar.addWidget(self)

    def mouseDoubleClickEvent(self, event):
        if self.repeat_action and event.button() == Qt.MouseButton.LeftButton:
            self.setDown(False)
            self.repeat_action()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class SketchPalette(ToolPalette):
    """Start immediately and upgrade a double click to continuous drawing."""

    def __init__(self, window, title, entries):
        super().__init__(window.sketch_toolbar, title + "Palette", title)
        self.window_owner = window
        self.click_time = QElapsedTimer()
        self.consume_release = False
        for key, label in entries.items():
            action = QAction(tool_icon(key.title()), label, self)
            action.setData(key)
            action.setToolTip(label)
            self.add_command(action)
            action.triggered.connect(lambda checked=False, k=key: _activate(window, k))

    def _repeat(self, action):
        self.click_time.invalidate()
        self._choose(action)
        _activate(self.window_owner, action.data(), repeat=True)

    def eventFilter(self, obj, event):
        kind = event.type()
        press, double = QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick
        if kind not in (press, double, QEvent.Type.MouseButtonRelease):
            return super().eventFilter(obj, event)
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        view = self.window_owner.viewport
        if kind == QEvent.Type.MouseButtonRelease:
            if obj is view and self.consume_release:
                self.consume_release = False
                return True
            if obj is not view and obj is not self.opener and self.isVisible() and obj.isDown():
                self.click_pos = event.globalPosition().toPoint()
                self.click_action = obj.defaultAction()
                self.click_time.start()
            return False

        # The first click hides the popup. The second can reach the canvas
        # underneath as a new press because it belongs to another native window.
        if obj is view or obj is self.opener:
            self.consume_release = False
            if self.click_time.isValid():
                elapsed = self.click_time.elapsed()
                self.click_time.invalidate()
                delta = event.globalPosition().toPoint() - self.click_pos
                editor = self.window_owner.panel
                if (elapsed <= QApplication.doubleClickInterval()
                        and delta.manhattanLength() <= QApplication.styleHints().mouseDoubleClickDistance()
                        and isinstance(editor, SketchEditor) and editor.tool in ("Select", self.click_action.data())):
                    # A first click on the already active tool returned to Select.
                    # A double click still requests repeat, never a canvas pick.
                    self.consume_release = obj is view
                    self._repeat(self.click_action)
                    return True
            if obj is view or self.opener.corner().contains(event.position().toPoint()):
                return False
        if kind == double:
            self._repeat((self.current_button if obj is self.opener else obj).defaultAction())
            return True
        return False


class SketchTools:
    def __init__(self, window):
        self.window = window
        bar = window.sketch_toolbar
        bar.setStyleSheet("""
            QToolButton:checked { background: #bcd7ed; border: 1px solid #567c9e; }
            QToolButton[activeTool="true"], QToolButton#Construction:checked {
                background: #ffb553; border: 1px solid #965014;
            }
            QToolButton[repeat="true"] { border: 2px solid #924000; background: #ff9d24; }
            QToolButton[activeTool="true"]:checked { border-color: #326f9f; }
        """)
        self.select = SketchButton(bar, "Select", "Select / Edit")
        self.select.clicked.connect(lambda: window.set_sketch_tool("Select"))
        self.palettes = {"Geometry": SketchPalette(window, "Geometry", GEOMETRY)}
        self.dimension = SketchButton(bar, "Dimension", "Dimension",
                                      lambda: _activate(window, "dimension", repeat=True))
        self.dimension.clicked.connect(lambda: _activate(window, "dimension"))
        self.constraints = SketchButton(bar, "Constraints", "Constraints")
        single_activation(self.constraints)
        self.constraints.clicked.connect(lambda: _activate(window, "constraints"))
        self.trim = SketchButton(bar, "Trim", "Quick Trim", lambda: _activate(window, "trim", repeat=True))
        self.trim.clicked.connect(lambda: _activate(window, "trim"))
        bar.addSeparator()
        self.construction = bar.addAction(tool_icon("Construction"), "Standard / Construction")
        self.construction.setCheckable(True)
        bar.widgetForAction(self.construction).setObjectName("Construction")
        self.construction.triggered.connect(lambda: window.panel.toggle_construction()
                                            if isinstance(window.panel, SketchEditor) else None)
        numeric = bar.addAction(tool_icon("Numeric"), "Numeric Input")
        self.numeric = bar.widgetForAction(numeric)
        single_activation(self.numeric)
        numeric.triggered.connect(self.toggle_numeric)
        bar.addSeparator()
        bar.addAction(window._action("Exit Sketcher", window.finish_sketch, icon="Exit"))
        bar.addAction(window._action("Cancel Sketch", window.cancel_command, icon="Cancel"))

    def add_settings(self, toolbar):
        self.settings = QActionGroup(toolbar)
        self.settings.setExclusive(False)
        self.settings.addAction(toolbar.addSeparator())
        for label, attribute in SETTINGS:
            action = self.settings.addAction(tool_icon(label), label)
            action.setToolTip(label)
            action.setCheckable(True)
            action.setChecked(True)
            action.setData(attribute)
            action.toggled.connect(lambda checked, attr=attribute: self.toggle(attr, checked))
            toolbar.addAction(action)

    def add_radius_switch(self, toolbar):
        self.preferences = QSettings("WATCAD", "WATCAD")
        self.radius = QCheckBox("Radius (R)", toolbar)
        self.radius.setChecked(self.preferences.value("sketch/radius", False, type=bool))
        self.radius.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.radius.toggled.connect(self._change_radius)
        self.radius_action = toolbar.addWidget(self.radius)
        self.radius_action.setVisible(False)

    def _change_radius(self, checked):
        self.preferences.setValue("sketch/radius", checked)
        editor = self.window.panel
        if isinstance(editor, SketchEditor):
            editor.dimensions.set_radius(checked)

    def toggle_numeric(self):
        editor = self.window.panel
        if isinstance(editor, SketchEditor):
            if editor.input is not None:
                editor.close_input()
            else:
                editor.numeric()

    def toggle(self, attribute, checked):
        editor = self.window.panel
        if isinstance(editor, SketchEditor):
            setattr(editor, attribute, checked)
            editor.refresh_pick()
            editor.draw()

    def restore_settings(self, editor):
        for action in self.settings.actions():
            if action.isCheckable():
                setattr(editor, action.data(), action.isChecked())

    def sync(self, editor):
        active = _active_tool(editor)
        self.construction.setEnabled(editor.tool != "constraints")
        highlight_tool(self.select, active == "Select", False)
        highlight_tool(self.dimension, active == "dimension", active == "dimension" and editor.repeat)
        highlight_tool(self.numeric, editor.input is not None)
        highlight_tool(self.constraints, editor.tool == "constraints", False)
        self.radius_action.setVisible(editor.dimensions.circle_mode)
        highlight_tool(self.trim, editor.tool == "trim", editor.tool == "trim" and editor.repeat)
        for palette in self.palettes.values():
            palette.sync(active, editor.repeat)
        self.construction.setChecked(editor.construction)
