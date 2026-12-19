"""Sketcher toolbar and repeatable commands in horizontal icon palettes."""

from PySide6.QtCore import QEvent, QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QApplication, QCheckBox, QToolButton

from .chrome import ToolPalette, tool_icon
from .sketchui import DIMENSIONS, SketchEditor


GEOMETRY = {
    "line": "Line", "profile": "Profile", "rectangle": "Rectangle", "circle": "Circle",
    "arc": "Arc", "point": "Point", "axis": "Construction Axis",
}
SETTINGS = (("Grid", "grid"), ("Auto Constraints", "auto"),
            ("Show Constraints", "show_constraints"), ("Show Dimensions", "show_dimensions"))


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


def _highlight(button, active, repeat):
    # The opener's checked state belongs to the popup, independently of the
    # command that is currently active on the canvas.
    if (button.property("activeTool"), button.property("repeat")) == (active, repeat):
        return
    button.setProperty("activeTool", active)
    button.setProperty("repeat", repeat)
    button.style().unpolish(button)
    button.style().polish(button)
    button.update()


class SketchPalette(ToolPalette):
    """Resolve a click once, before a preselection can trigger a constraint."""

    def __init__(self, window, title, entries):
        opener = SketchButton(window.sketch_toolbar, title, title)
        super().__init__(opener)
        opener.setObjectName(title + "Palette")
        self.window_owner = window
        self.buttons = {}
        self.pending = None
        self.timer = QTimer(self, singleShot=True)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._accept)
        opener.installEventFilter(self)
        for key, label in entries.items():
            action = QAction(tool_icon(key.title()), label, self)
            action.setData(key)
            action.setToolTip(label)
            button = self.add_command(action, close_on_trigger=False)
            self.buttons[key] = button
            button.installEventFilter(self)
            action.triggered.connect(lambda checked=False, b=button: self._choose(b))

    def _choose(self, button):
        # Commit as soon as the pointer leaves for the canvas. Keep the
        # button depressed while a second click can still arrive on it.
        self.pending = button
        button.setDown(True)
        self.timer.start(QApplication.doubleClickInterval())

    def _accept(self, repeat=False):
        if self.pending is None:
            return
        key = self.pending.defaultAction().data()
        # A native popup can send a synchronous Leave as it disappears.
        self._clear_pending()
        self.hide()
        self.window_owner.set_sketch_tool(key, repeat=repeat)

    def eventFilter(self, obj, event):
        if obj is self.opener:
            if event.type() in (QEvent.Type.Hide, QEvent.Type.EnabledChange) and self.isVisible():
                self.hide()
        elif (event.type() == QEvent.Type.MouseButtonDblClick
              and event.button() == Qt.MouseButton.LeftButton):
            self.pending = obj
            self._accept(repeat=True)
            return True
        elif obj is self.pending and event.type() == QEvent.Type.Leave:
            self._accept()
        return super().eventFilter(obj, event)

    def _clear_pending(self):
        self.timer.stop()
        if self.pending is not None:
            self.pending.setDown(False)
            self.pending = None

    def hideEvent(self, event):
        self._clear_pending()
        super().hideEvent(event)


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
                                      lambda: window.set_sketch_tool("dimension", repeat=True))
        self.dimension.clicked.connect(lambda: window.set_sketch_tool("dimension"))
        self.constraints = SketchButton(bar, "Constraints", "Constraints")
        self.constraints.clicked.connect(lambda: window.set_sketch_tool("constraints"))
        self.trim = SketchButton(bar, "Trim", "Quick Trim", lambda: window.set_sketch_tool("trim", repeat=True))
        self.trim.clicked.connect(lambda: window.set_sketch_tool("trim"))
        bar.addSeparator()
        self.construction = bar.addAction(tool_icon("Construction"), "Standard / Construction")
        self.construction.setCheckable(True)
        bar.widgetForAction(self.construction).setObjectName("Construction")
        self.construction.triggered.connect(lambda: window.panel.toggle_construction()
                                            if isinstance(window.panel, SketchEditor) else None)
        numeric = bar.addAction(tool_icon("Numeric"), "Numeric Input")
        numeric.triggered.connect(lambda: window.panel.numeric() if isinstance(window.panel, SketchEditor) else None)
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
        self.construction.setEnabled(editor.tool != "constraints")
        _highlight(self.select, editor.tool == "Select", False)
        _highlight(self.dimension, editor.tool in DIMENSIONS, editor.tool in DIMENSIONS and editor.repeat)
        _highlight(self.constraints, editor.tool == "constraints", False)
        self.radius_action.setVisible(editor.dimensions.circle_mode)
        _highlight(self.trim, editor.tool == "trim", editor.tool == "trim" and editor.repeat)
        for palette in self.palettes.values():
            active = editor.tool in palette.buttons
            _highlight(palette.opener, active, active and editor.repeat)
            for key, button in palette.buttons.items():
                _highlight(button, key == editor.tool, key == editor.tool and editor.repeat)
        self.construction.setChecked(editor.construction)
