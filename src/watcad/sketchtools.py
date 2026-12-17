"""Sketcher command groups. Main click uses the last command in each group."""

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QToolButton

from .chrome import tool_icon
from .sketchui import CONSTRAINTS, DIMENSIONS, SketchEditor


SYMBOLS = {
    "coincident": "⊙", "horizontal": "H", "vertical": "V", "parallel": "∥",
    "perpendicular": "⊥", "concentric": "◎", "tangent": "T", "equal": "=",
    "symmetry": "≡", "fix": "F", "length": "L", "distance": "↔", "dx": "ΔX",
    "dy": "ΔY", "radius": "R", "diameter": "Ø", "angle": "∠", "numeric": "N",
    "settings": "⚙",
}
SETTINGS = (("Grid", "grid"), ("Auto Constraints", "auto"),
            ("Show Constraints", "show_constraints"), ("Show Dimensions", "show_dimensions"))


def icon(key):
    if key not in SYMBOLS:
        return tool_icon(key.title())
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    with QPainter(pixmap) as painter:
        font = painter.font()
        font.setPixelSize(34 if len(SYMBOLS[key]) > 1 else 44)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#273a4a"))
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, SYMBOLS[key])
    return QIcon(pixmap)


def flyout(button):
    menu = QMenu(button)
    button.setMenu(menu)
    menu.aboutToShow.connect(lambda: QTimer.singleShot(0, lambda: menu.move(
        button.mapToGlobal(QPoint(-menu.sizeHint().width(), 0)))))
    return menu


class CommandButton(QToolButton):
    def __init__(self, window, entries):
        super().__init__(window.sketch_toolbar)
        self.owner = window
        self.entries = entries
        self.setObjectName(next(iter(entries)).title() + "Palette")
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(44, 36)
        self.choose(next(iter(entries)))
        self.clicked.connect(lambda: window.set_sketch_tool(self.key))
        if len(entries) > 1:
            self.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
            menu = flyout(self)
            for key, title in entries.items():
                action = menu.addAction(icon(key), title)
                action.triggered.connect(lambda checked=False, k=key: window.set_sketch_tool(k))

    def choose(self, key):
        self.key = key
        self.setIcon(icon(key))
        hint = "" if key == "Select" else " — Double-click to repeat, Esc to stop"
        self.setToolTip(self.entries[key] + hint)
        self.setAccessibleName(self.entries[key])

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.key != "Select":
            self.setDown(False)
            self.owner.set_sketch_tool(self.key, repeat=True)
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)


class SketchTools:
    def __init__(self, window):
        self.window = window
        bar = window.sketch_toolbar
        bar.setStyleSheet("""
            QToolButton:checked {background: #ffb553; border: 1px solid #965014;}
            QToolButton[repeat="true"] {border: 2px solid #924000; background: #ff9d24;}
            QToolButton::menu-button {width: 10px; border-left: 1px solid #b4bec9;}
            QToolButton::menu-arrow {subcontrol-position: bottom right;}
        """)
        self.buttons = []
        for entries in (
            {"Select": "Select / Edit"},
            {"line": "Line", "profile": "Profile", "point": "Point", "axis": "Construction Axis"},
            {"rectangle": "Rectangle"}, {"circle": "Circle", "arc": "Arc"},
            DIMENSIONS, CONSTRAINTS, {"trim": "Quick Trim"},
        ):
            button = CommandButton(window, entries)
            self.buttons.append(button)
            bar.addWidget(button)
        bar.addSeparator()
        numeric = bar.addAction(icon("numeric"), "Numeric Input (N)")
        numeric.triggered.connect(lambda: window.panel.numeric() if isinstance(window.panel, SketchEditor) else None)
        self.construction = bar.addAction(tool_icon("Axis"), "Standard / Construction")
        self.construction.setCheckable(True)
        self.construction.triggered.connect(lambda: window.panel.toggle_construction()
                                            if isinstance(window.panel, SketchEditor) else None)
        settings = QToolButton(bar)
        settings.setIcon(icon("settings"))
        settings.setToolTip("Sketch Settings")
        settings.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.settings = flyout(settings)
        for label, attribute in SETTINGS:
            action = self.settings.addAction(label)
            action.setCheckable(True)
            action.setChecked(True)
            action.setData(attribute)
            action.toggled.connect(lambda checked, attr=attribute: self.toggle(attr, checked))
        bar.addWidget(settings)
        bar.addSeparator()
        bar.addAction(window._action("Exit Sketcher", window.finish_sketch, icon="Exit"))
        bar.addAction(window._action("Cancel Sketch", window.cancel_command, icon="Cancel"))

    def toggle(self, attribute, checked):
        editor = self.window.panel
        if isinstance(editor, SketchEditor):
            setattr(editor, attribute, checked)
            editor.refresh_pick()
            editor.draw()

    def restore_settings(self, editor):
        for action in self.settings.actions():
            setattr(editor, action.data(), action.isChecked())

    def sync(self, editor):
        for button in self.buttons:
            active = editor.tool in button.entries
            if active and button.key != editor.tool:
                button.choose(editor.tool)
            button.setChecked(active)
            repeat = active and editor.repeat
            if button.property("repeat") != repeat:
                button.setProperty("repeat", repeat)
                button.style().unpolish(button)
                button.style().polish(button)
        self.construction.setChecked(editor.construction)
