"""Compact tool icons and a transparent specification tree over the scene."""

from dataclasses import dataclass

from PySide6.QtCore import QByteArray, QElapsedTimer, QEvent, QMimeData, QObject, QPoint, QRect, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QStyleOptionToolButton, QToolButton, QToolTip, QTreeWidget, QVBoxLayout,
)


from .viewdata import VIEW_MODES

# Shared, machine-readable freshness status for the lower Update button.
UPDATE_ROLE = Qt.ItemDataRole.UserRole + 10


# All glyphs use a 32-unit canvas, including the tree and cursor-sized variants.
_INK = "#24394d"
_BLUE = "#14669a"
_COPPER = "#b35316"
_GOLD = "#ffca5d"
_CORNER = '<path d="M1 31v-8l8 8Z" fill="#20374c" stroke="none"/>'

STANDARD_VIEWS = {
    "iso": "Isometric", "front": "Front", "back": "Back", "left": "Left",
    "right": "Right", "top": "Top", "bottom": "Bottom",
}


def _path(d, color=_INK, weight=2, fill="none"):
    return f'<path d="{d}" stroke="{color}" stroke-width="{weight}" fill="{fill}"/>'


def _nodes(*points):
    return "".join(f'<circle cx="{x}" cy="{y}" r="2.5" fill="{_GOLD}"/>' for x, y in points)


def _shaft(*sections):
    # Paint each journal from back to front so the near shoulder conceals
    # the neck of the following section. An inset journal denotes a groove.
    shape = [
        '<defs><linearGradient id="metal" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#efab3c"/><stop offset=".24" stop-color="#fff1a1"/>'
        '<stop offset=".66" stop-color="#e7aa43"/><stop offset="1" stop-color="#9f5b21"/>'
        '</linearGradient></defs><g transform="rotate(-29 16 16)" stroke-width="1.45">'
    ]
    for near, far, radius, inset in reversed(sections):
        side = "#376989" if inset else "url(#metal)"
        face = "#7db9d5" if inset else "#ffe297"
        rx = .42 * radius
        shape.append(
            f'<path d="M{near} {16-radius}H{far}a{rx} {radius} 0 0 1 0 {2*radius}H{near}Z" fill="{side}"/>'
            f'<ellipse cx="{near}" cy="16" rx="{rx}" ry="{radius}" fill="{face}"/>'
        )
    return "".join(shape) + "</g>"


def _view_cube(face=None):
    """Keep one orientation. Show a far face through the outline of the cube."""
    far = {"Back": "M16 2 29 9V23L16 16Z", "Left": "M3 9 16 2V16L3 23Z",
           "Bottom": "M3 23 16 16 29 23 16 30Z"}
    if face in far:
        return (_path("M3 9 16 2 29 9V23L16 30 3 23Z", _INK, 1.7, "#e4f5ff")
                + _path(far[face], _COPPER, 1.7, _GOLD)
                + _path("M3 9 16 16 29 9M16 16V30", _INK, 1.7))
    planes = (("Top", "M3 9 16 2 29 9 16 16Z", "#e4f5ff"),
              ("Front", "M3 9v14l13 7V16Z", "#8fcae8"),
              ("Right", "M29 9v14l-13 7V16Z", "#4394c8"))
    return "".join(_path(d, _INK, 1.7, _GOLD if name == face else shade) for name, d, shade in planes)


def _style_block(style):
    """A rounded block with two tangent boundaries, shown in each view mode."""
    silhouette = "M3 13Q3 9 7 7L16 2 29 9V23L16 30 3 23Z"
    sharp = silhouette + "M29 9 20 14Q16 16 16 20V30"
    smooth = "M7 7 20 14M3 13 16 20"
    rear = "M16 2V16L3 23M16 16 29 23"
    if style == "wireframe":
        return _path(rear, _BLUE, 1.8) + _path(sharp + smooth, _INK, 1.8)
    block = (_path(silhouette, "none", 0, "#519eca")
             + _path("M7 7 16 2 29 9 20 14Z", "none", 0, "#dff5ff")
             + _path("M3 13 16 20V30L3 23Z", "none", 0, "#86c4e6")
             + _path("M7 7 20 14Q16 16 16 20L3 13Q3 9 7 7Z", "none", 0, "#b6e2f9"))
    if style == "shading":
        return block
    if style == "soft":
        return block + _path(sharp + smooth, "#5885a3", 1.2)
    if style == "hidden":
        block += f'<path d="{rear}" stroke="#773d12" stroke-dasharray="2.5 3" fill="none"/>'
    if style != "sharp":
        block += _path(smooth, "#7195ad" if style == "half" else _INK, 1.8)
    return block + _path(sharp, _INK, 1.8)


def _dressed_corner(rounded):
    """Show the same edge cut by a quarter circle or a straight bevel."""
    near = "C15.2 9 21 14.8 21 22" if rounded else "L21 22"
    far = "C30 8.8 24.2 3 17 3" if rounded else "L17 3"
    return (_path("M2 9 11 3H17L8 9Z", fill="#e4f5ff")
            + _path("M21 22 30 16V23L21 29Z", fill="#4394c8")
            + _path(f"M2 9H8{near}V29H2Z", fill="#8fcae8")
            + _path(f"M8 9{near}L30 16{far}Z", _INK, 1.8, _GOLD)
            + (_path("M16 13 25 7", "#fff4c5", 2.7) if rounded else ""))


_EYE = _path("M12 23Q21 11 30 23 21 35 12 23Z", _INK, 1.8, "#ffffff") + (
    '<circle cx="21" cy="23" r="3" fill="#14669a" stroke="none"/>'
)
_RULER = _path("M5 6v19M27 6v19") + _path("M6 14h20M10 11l-4 3 4 3m12-6 4 3-4 3", _BLUE)
def _boolean_icon(kind):
    # Paired blocks, with a contrasting common region or tool cut.
    body = (_path("M2 10 12 5 23 10 13 16Z", fill="#c3e8fa")
            + _path("M2 10v12l11 6V16Z", fill="#68badc")
            + _path("M13 16v12l10-6V10Z", fill="#347aa9"))
    tool = (_path("M12 16 21 11 30 16 21 21Z", fill="#fff2ad")
            + _path("M12 16v9l9 5v-9Z", fill=_GOLD)
            + _path("M21 21v9l9-5v-9Z", fill="#d8842b"))
    if kind == "Intersect":
        return ('<g opacity=".48">' + body + tool + '</g>'
                + _path("M12 16 21 11 24 13V22L15 27 12 25Z", fill=_GOLD)
                + _path("M12 16l3 2 9-5M15 18v9", _INK, 1.6))
    if kind == "RemoveLump":
        return ('<g transform="translate(0 7) scale(.8)">' + body + '</g>'
                + _path("M19 7 25 4 30 7v7l-6 3-5-3Z", fill="#f4bca2")
                + _path("M18 4l12 13M30 4 18 17", "#b62326", 2.8))
    symbol, color = {
        "Add": ("M24 2v10M19 7h10", "#087350"),
        "Remove": ("M19 7h10", "#b22431"),
        "Assemble": ("M5 4v8M1 8h8M21 7h9", _BLUE),
        "UnionTrim": ("M11 26 27 8M20 25l8 4", "#b22431"),
    }[kind]
    return body + tool + _path(symbol, "white", 5) + _path(symbol, color, 2.9)


_SHAPES = {
    **{name: _boolean_icon(name) for name in ("Add", "Remove", "Assemble", "Intersect", "UnionTrim", "RemoveLump")},
    "Pop Out": _path("M15 6H5v21h21V17", _INK, 2.6) + _path("M14 18 28 4M18 4h10v10", _BLUE, 3),
    "Dock": _path("M15 6H5v21h21V17", _INK, 2.6) + _path("M28 4 14 18M14 8v10h10", _BLUE, 3),
    "Fit All": _path("M3 10V3h7m12 0h7v7M3 22v7h7m12 0h7v-7", _BLUE, 2.6)
               + '<g transform="translate(6 6) scale(.625)">' + _view_cube() + "</g>",
    "Normal View": _path("M3 27 10 14h19l-7 13Z", fill="#a9daf2")
                   + _path("M16 20h5v-5", _BLUE, 1.8)
                   + _path("M16 20V9h-5l5-7 5 7h-5", _INK, 2.2, _GOLD),
    **{label: _view_cube(label) for label in STANDARD_VIEWS.values()},
    **{label: _style_block(key) for key, label in VIEW_MODES.items()},
    "Grid": _path("M4 4h24v24H4Z", _INK, 1.8, "#f3f9fe")
            + _path("M12 4v24M20 4v24M4 12h24M4 20h24", _BLUE, 1.6),
    "Auto Constraints": _path("M5 5v21h22M5 18h8v8", _BLUE, 2.5)
                        + _path("M18 3h9l-5 7h7L16 23l3-9h-6Z", _INK, 1.7, _GOLD),
    "Show Constraints": _path("M5 4v19h8M5 14h7v7M16 6h12M16 11h12", _BLUE, 2.4) + _EYE,
    "Show Dimensions": _path("M4 4v21M28 4v11") + _path("M5 10h22M10 6l-5 4 5 4M22 6l5 4-5 4", _BLUE, 2.3) + _EYE,
    "Body": (
        '<path d="M4 10 16 4 28 10 16 16Z" fill="#cdf3d0"/><path d="M4 10v13l12 6V16Z" fill="#6fbe99"/>'
        '<path d="M16 16v13l12-6V10Z" fill="#399374"/>'
        + _path("M24 2v10M19 7h10", "#f7fcff", 4) + _path("M24 2v10M19 7h10", _BLUE)
    ),
    "NegativeBody": _path("M4 10 16 4 28 10V23L16 29 4 23Z", fill="#faa59c")
                    + _path("M4 10 16 16 28 10M16 16v13") + _path("M17 7h13", "white", 6)
                    + _path("M17 7h13", "#ba2836", 3.6),
    "Sketch": _path("M5 7h20v19H5z", fill="#faf2ba") + _path("m11 23 13-17 3 3-13 17-4 1z", fill="#df934b"),
    "Line": _path("M5 26 27 6", _BLUE, 2.5) + _nodes((5, 26), (27, 6)),
    "Profile": _path("M4 24 9 6 25 9 28 21 17 27Z", _BLUE) + _nodes((4, 24), (9, 6), (25, 9), (28, 21), (17, 27)),
    "Rectangle": _path("M5 7h22v18H5Z", _BLUE) + _path("M5 20h5v5", _INK, 1.4) + _nodes((5, 7), (27, 25)),
    "Circle": '<circle cx="16" cy="16" r="11.5" fill="none" stroke="#14669a" stroke-width="2.2"/>' + _nodes((16, 16)),
    "Arc": _path("M4 25A19 19 0 0 1 27 6", _BLUE, 2.5) + _nodes((4, 25), (27, 6)),
    "Point": _path("M16 4v6m0 12v6M4 16h6m12 0h6", _BLUE) + '<circle cx="16" cy="16" r="4" fill="#ffca5d"/>',
    "Axis": _path("M4 28 11 21M14 18l1-1M18 14 27 5M21 5h6v6", _BLUE, 2.5) + _nodes((5, 27)),
    "Dimensions": _RULER + _path("M12 22h15v5H12zM17 22v2m5-2v2", _INK, 1.5, _GOLD) + _CORNER,
    "Dimension": _RULER + _path("M14 20l12 5-6 1-2 5Z", _INK, 1.5, _GOLD),
    "Length": _path("M8 27 27 8", _BLUE, 2.5) + _nodes((8, 27), (27, 8))
              + _path("M3 20 20 3M3 15v5h5M15 3h5v5"),
    "Distance": _path("M3 11 23 4M9 28l20-7", _BLUE, 2.4)
                + _path("M13 8l6 16M11 13l2-5 5 3M14 21l5 3 2-5"),
    "Dx": _path("M5 25V6M27 25V14", _BLUE) + _nodes((5, 6), (27, 14))
          + _path("M5 22h22M10 19l-5 3 5 3M22 19l5 3-5 3"),
    "Dy": _path("M6 5h19M14 27h11", _BLUE) + _nodes((6, 5), (14, 27))
          + _path("M22 5v22M19 10l3-5 3 5M19 22l3 5 3-5"),
    "Angle": _path("M16 4 4 26h24", _BLUE, 2.4) + _path("M11 13a15 15 0 0 1 8 13M16 11l-5 2 2 5M16 22l3 4 3-4"),
    "Radius": _path("M4 21A13 13 0 1 1 28 21", _BLUE, 2.3)
              + _path("M16 16 25 7M19 7h6v6M7 29v-8h3a2 2 0 0 1 0 4H7m3 0 3 4") + _nodes((16, 16)),
    "Diameter": '<circle cx="16" cy="16" r="12" fill="none" stroke="#14669a" stroke-width="2.2"/>'
                + _path("M8 24 24 8M18 8h6v6M8 18v6h6"),
    "Constraints": _path("M5 5v17h23M5 14h8v8", _BLUE, 2.5)
                   + _path("M17 9l4 4 8-9", _COPPER, 3),
    "Coincident": _path("M4 4l12 12 12-6M16 16v12", _BLUE, 2.4)
                  + '<circle cx="16" cy="16" r="5" fill="none" stroke="#b35316"/>' + _nodes((16, 16)),
    "Horizontal": _path("M4 20h24", _BLUE, 2.6) + _nodes((4, 20), (28, 20)) + _path("M13 6v9m6-9v9m-6-5h6"),
    "Vertical": _path("M12 4v24", _BLUE, 2.6) + _nodes((12, 4), (12, 28)) + _path("M18 11l4 10 4-10"),
    "Parallel": _path("M5 27 15 5M17 27 27 5", _BLUE, 2.5) + _path("M6 14l5-1 2 5M18 14l5-1 2 5", _COPPER),
    "Perpendicular": _path("M4 25h24M10 5v20", _BLUE, 2.6) + _path("M10 17h8v8", _COPPER),
    "Concentric": '<circle cx="16" cy="16" r="12" fill="none" stroke="#14669a"/>'
                  '<circle cx="16" cy="16" r="7" fill="none" stroke="#14669a"/>' + _nodes((16, 16)),
    "Tangent": '<circle cx="16" cy="13" r="10" fill="none" stroke="#14669a" stroke-width="2"/>'
               + _path("M4 23h24", _INK, 2.4) + _nodes((16, 23)),
    "Equal": _path("M5 6h22M5 26h22", _BLUE, 2.6)
             + _path("M12 3v6m8-6v6M12 23v6m8-6v6") + _path("M10 14h12m-12 4h12", _COPPER, 2.4),
    "Symmetry": _path("M16 3v6m0 4v6m0 4v6")
                + _path("M4 24h7V8ZM28 24h-7V8Z", _BLUE, 2, "#a4d9ee"),
    "Fix": _path("M9 14V9a7 7 0 0 1 14 0v5", _INK, 2.6) + _path("M6 14h20v14H6z", fill=_GOLD)
           + _path("M16 19v4", _INK, 3),
    "Trim": _path("M6 4l15 18M26 4 11 22", _BLUE, 2.5) + _nodes((16, 16))
            + '<circle cx="9" cy="25" r="4" fill="none"/><circle cx="23" cy="25" r="4" fill="none"/>',
    "Construction": _path("M4 11h24", _BLUE, 2.4) + _path("M4 22h5m5 0h4m5 0h5", _BLUE, 2.4),
    "Numeric": _path("M5 3h22v26H5z", fill="#f5f9fa") + _path("M9 7h14v5H9z", _BLUE, 1.6, "#a4d9ee")
               + _path("M10 18h1m5 0h1m5 0h1M10 24h1m5 0h1m5 0h1", _INK, 3),
    "Pad": (
        _path("M3 15 16 9 29 15 16 21Z", fill="#ffdf8c")
        + _path("M3 15v9l13 6v-9Z", fill="#eeb74b") + _path("M16 21v9l13-6v-9Z", fill="#bc7522")
        + _path("M16 15V2m-5 5 5-5 5 5", "#fff8d3", 4.6) + _path("M16 15V2m-5 5 5-5 5 5", _BLUE, 2.6)
    ),
    "Pocket": (
        _path("M2 14 16 7 30 14 16 21Z", fill="#ffe09a")
        + _path("M2 14v9l14 7v-9Z", fill="#d3ad63") + _path("M16 21v9l14-7v-9Z", fill="#ae7e40")
        + _path("M8 14 16 10 24 14 16 18Z", _INK, 1.3, "#244665")
        + _path("M16 2v12m-4-5 4 5 4-5", "#fff8d3", 4.5) + _path("M16 2v12m-4-5 4 5 4-5", _BLUE, 2.5)
    ),
    "Shaft": _shaft((4, 12, 4.5, False), (12, 21, 9.5, False), (21, 28, 6, False)),
    "Groove": _shaft((5, 12, 8, False), (12, 20, 5, True), (20, 27, 8, False)),
    "EdgeFillet": _dressed_corner(True),
    "Chamfer": _dressed_corner(False),
    "CircularPattern": (
        _path("M5 12a12 12 0 1 1 2 12", _BLUE, 2.3)
        + _path("M5 23l6-1-1 6", _BLUE, 2.3)
        + _path("M13 16h6m-3-3v6", _INK, 1.5)
        + "".join(f'<g transform="translate({x} {y})">'
                  + _path("M-4 -2l4-2 4 2v4L0 4l-4-2Z", _INK, 1.35, fill)
                  + _path("M-4 -2L0 0l4-2M0 0v4", _INK, 1.1)
                  + "</g>" for x, y, fill in ((5, 16, _GOLD), (16, 5, "#8ad9fa"),
                                               (27, 16, "#8ad9fa"), (16, 27, "#8ad9fa")))
    ),
    "Solid": _view_cube("Front"),
    "Isolated": (_path("M16 2 30 16 16 30 2 16Z", fill="#f8dc86")
                 + _path("M10 14V8h12v6M8 14h16v9H8z", _INK, 2, "#5a91ad")),
    "Exit": _path("M5 5h14v22H5z", fill="#eddfb8") + _path("M13 16h15m-6-6 6 6-6 6", _BLUE, 2.6),
    "Select": _path("m7 3 19 17-10 1-5 9z", fill="#faf2ba"),
    "Cancel": _path("m7 7 18 18m0-18L7 25", "#b74739", 4),
}


def tool_icon(name, *, error=False):
    return render_icon(_SHAPES[name], error=error)


def render_icon(shape, *, error=False):
    """Render a 32-unit tool drawing with the shared outline and optional error badge."""
    badge = ('<circle cx="22" cy="21" r="10" fill="#dc1927" stroke="white" stroke-width="1.6"/>'
             '<path d="M22 15v7m0 4v.1" stroke="white" stroke-width="3.5"/>') if error else ""
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">'
           f'<g stroke="{_INK}" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round">'
           f'{shape}{badge}</g></svg>')
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    with QPainter(pixmap) as painter:
        QSvgRenderer(QByteArray(svg.encode())).render(painter)
    # Render into physical pixels before tagging the 32-point Retina icon.
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def highlight_tool(button, active, repeat=False):
    """Command activity is independent of whether the popup is open."""
    if (button.property("activeTool"), button.property("repeat")) == (active, repeat):
        return
    button.setProperty("activeTool", active)
    button.setProperty("repeat", repeat)
    button.style().unpolish(button)
    button.style().polish(button)
    button.update()


def _second_press(event):
    return (event.type() == QEvent.Type.MouseButtonDblClick
            and event.button() == Qt.MouseButton.LeftButton)


class _SingleActivation(QObject):
    def __init__(self, button, on_double_click):
        super().__init__(button)
        self.on_double_click = on_double_click

    def eventFilter(self, button, event):
        if not _second_press(event):
            return False
        # Qt already delivered the first click. Never toggle the tool off
        # on the second release, even if it upgrades the tool to repeat.
        button.setDown(False)
        if self.on_double_click and button.isEnabled():
            self.on_double_click()
        return True


def single_activation(button, *, on_double_click=None):
    """Activate once, optionally upgrading the running command on double click."""
    button.installEventFilter(_SingleActivation(button, on_double_click))


class PaletteButton(QToolButton):
    """The icon runs the current tool. Only the arrow opens the list."""

    expand_requested = Signal()

    def __init__(self, bar, name, title, upward):
        super().__init__(bar)
        self.group_title = title
        self.upward = upward
        self.corner_pressed = False
        self.setObjectName(name)
        self.setIconSize(bar.iconSize())
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        corner = "upper-left" if upward else "lower-left"
        self.setAccessibleDescription(f"Open {title} with the {corner} arrow.")
        bar.addWidget(self)

    def corner(self):
        return QRect(0, 0 if self.upward else self.height() - 13, 13, 13)

    def paintEvent(self, event):
        # A feature definition prevents a second launch. Keep the current
        # feature legible in full color while the rest of the bar is disabled.
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        if self.property("activeTool"):
            option.state |= QStyle.StateFlag.State_Enabled
        with QPainter(self) as painter:
            self.style().drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option, painter, self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            triangle = QPainterPath()
            y = 2 if self.upward else self.height() - 2
            triangle.moveTo(2, y)
            triangle.lineTo(2, y + (9 if self.upward else -9))
            triangle.lineTo(11, y)
            triangle.closeSubpath()
            painter.strokePath(triangle, QPen(QColor("#f4f7fa"), 2))
            color = _BLUE if self.corner_pressed else _INK
            painter.fillPath(triangle, QColor(color if self.isEnabled() else "#8997a8"))

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip and self.corner().contains(event.pos()):
            QToolTip.showText(event.globalPos(), self.group_title, self, self.corner())
            return True
        return super().event(event)

    def nextCheckState(self):
        # Only the popup's visibility changes the checked state.
        pass

    def mousePressEvent(self, event):
        self.corner_pressed = (event.button() == Qt.MouseButton.LeftButton
                               and self.corner().contains(event.position().toPoint()))
        if self.corner_pressed:
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if self.corner_pressed and event.button() == Qt.MouseButton.LeftButton:
            self.corner_pressed = False
            self.update()
            event.accept()
            if self.corner().contains(event.position().toPoint()):
                self.expand_requested.emit()
            return
        super().mouseReleaseEvent(event)


class ToolPalette(QFrame):
    """A session-local command followed by the complete, fixed-order tool list."""

    def __init__(self, bar, name, title, *, upward=False):
        opener = PaletteButton(bar, name, title, upward)
        super().__init__(opener, Qt.WindowType.Popup)
        self.opener = opener
        self.buttons = {}
        self.last_action = None
        self.setObjectName("ToolPalette")
        self.setStyleSheet("""
            QFrame#ToolPalette { background: #d6dbe2; border: 1px solid #8997a8; }
            QToolButton { padding: 1px; }
            QToolButton#CurrentCommand { background: #e5ebf1; border-%s: 1px solid #8997a8; }
            QToolButton:hover, QToolButton#CurrentCommand:hover { background: #edf2f7; border-color: #8b9daf; }
            QToolButton:pressed { background: #bcd7ed; border-color: #567c9e; }
            QToolButton[activeTool="true"], QToolButton#CurrentCommand[activeTool="true"] {
                background: #ffb553; border: 1px solid #965014;
            }
            QToolButton[repeat="true"], QToolButton#CurrentCommand[repeat="true"] {
                background: #ff9d24; border: 2px solid #924000;
            }
        """ % ("bottom" if upward else "right"))
        layout = QVBoxLayout(self) if upward else QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(0)
        self.current_button = self._button()
        self.current_button.setObjectName("CurrentCommand")
        opener.installEventFilter(self)
        opener.expand_requested.connect(self._toggle)
        opener.clicked.connect(lambda: self.current_button.defaultAction().trigger())

    def _button(self):
        button = QToolButton(self)
        button.setIconSize(self.opener.iconSize())
        button.setFixedSize(button.iconSize().width() + 6, button.iconSize().height() + 8)
        button.installEventFilter(self)
        self.layout().addWidget(button)
        return button

    def add_command(self, action):
        button = self._button()
        button.setDefaultAction(action)
        button.setAccessibleName(action.text())
        self.buttons[action.data()] = button
        # Connect before the command handler so popup input is released
        # and the icon is updated even if the command opens a modal panel.
        action.triggered.connect(lambda checked=False: self._choose(action))
        if self.last_action is None:
            self.last_action = action
            self._display(action)

    def _display(self, action):
        old = self.current_button.defaultAction()
        if old is action:
            return
        if old is not None:
            self.current_button.removeAction(old)
        self.current_button.setDefaultAction(action)
        self.current_button.setAccessibleName(action.text())
        self.opener.setIcon(action.icon())
        self.opener.setToolTip(action.text())
        self.opener.setAccessibleName(action.text())

    def _choose(self, action):
        # Closing a command opened from the tree must restore the previously
        # chosen icon. Only a new tool choice changes the session preference.
        if not (self.current_button.defaultAction() is action and self.opener.property("activeTool")):
            self.last_action = action
            self._display(action)
        self.hide()

    def sync(self, tool=None, repeat=False):
        active = self.buttons.get(tool)
        # Tree edits can temporarily show a different feature without
        # changing the last command explicitly picked on the toolbar.
        self._display(active.defaultAction() if active else self.last_action)
        for button in (self.opener, self.current_button):
            highlight_tool(button, active is not None, active is not None and repeat)
        for button in self.buttons.values():
            if button.defaultAction().isCheckable():
                button.defaultAction().setChecked(button is active)
            highlight_tool(button, button is active, button is active and repeat)

    def eventFilter(self, obj, event):
        if _second_press(event) and (obj is self.opener or obj is self.current_button
                                     or obj in self.buttons.values()):
            return True
        if (obj is self.opener and event.type() in (QEvent.Type.Hide, QEvent.Type.EnabledChange)
                and self.isVisible()):
            self.hide()
        return super().eventFilter(obj, event)

    def _toggle(self):
        if self.isVisible():
            self.hide()
            return
        self.opener.setChecked(True)
        self.adjustSize()
        origin = self.opener.mapToGlobal(QPoint(0, 0))
        center = self.opener.mapToGlobal(self.opener.rect().center())
        screen = (QApplication.screenAt(center) or self.opener.screen()).availableGeometry()
        if self.opener.upward:
            x = origin.x() + (self.opener.width() - self.width()) // 2
            y = origin.y() - self.height()
        else:
            x = origin.x() + self.opener.width() - self.width()
            y = origin.y() + (self.opener.height() - self.height()) // 2
        self.move(max(screen.left(), min(x, screen.right() + 1 - self.width())),
                  max(screen.top(), min(y, screen.bottom() + 1 - self.height())))
        self.show()

    def mousePressEvent(self, event):
        if not self.rect().contains(event.position().toPoint()):
            # A dismissing click must not reopen the palette or select a face.
            self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
            self.hide()
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    def hideEvent(self, event):
        self.opener.setChecked(False)
        super().hideEvent(event)


class RepeatToolPalette(ToolPalette):
    """Recognize a second click even when the first one closed the popup."""

    def __init__(self, window, bar, name, title):
        super().__init__(bar, name, title)
        self.window_owner = window
        self.click_time = QElapsedTimer()
        self.consume_release = False

    def eventFilter(self, obj, event):
        kind = event.type()
        press, double = QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick
        if kind not in (press, double, QEvent.Type.MouseButtonRelease):
            return super().eventFilter(obj, event)
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        view = self.window_owner.viewport
        if (obj is not view and obj is not self.opener and obj is not self.current_button
                and obj not in self.buttons.values()):
            return False
        if kind == QEvent.Type.MouseButtonRelease:
            if obj is view and self.consume_release:
                self.consume_release = False
                return True
            if obj is not view and obj is not self.opener and self.isVisible() and obj.isDown():
                self.click_pos = event.globalPosition().toPoint()
                self.click_action = obj.defaultAction()
                self.click_time.start()
            return False

        # A second press on the canvas belongs to a different native window.
        # Consume the matching release as well so the model is never picked.
        if obj is view or obj is self.opener:
            self.consume_release = False
            if self.click_time.isValid():
                elapsed = self.click_time.elapsed()
                self.click_time.invalidate()
                delta = event.globalPosition().toPoint() - self.click_pos
                if (elapsed <= QApplication.doubleClickInterval()
                        and delta.manhattanLength() <= QApplication.styleHints().mouseDoubleClickDistance()
                        and self._can_repeat(self.click_action)):
                    self.consume_release = obj is view
                    self._repeat(self.click_action)
                    return True
            if obj is view or self.opener.corner().contains(event.position().toPoint()):
                return False
        if kind == double:
            self.click_time.invalidate()
            obj.setDown(False)
            action = (self.current_button if obj is self.opener else obj).defaultAction()
            if action.isEnabled():
                self._repeat(action)
            return True
        return False


class TreeTextDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        option = QStyleOptionViewItem(option)
        self.initStyleOption(option, index)
        tree = self.parent()
        # Linked 3D owners look selected without joining Qt's deletion or
        # range selection. A direct tree action starts with an empty set.
        if index.data(Qt.ItemDataRole.UserRole) in tree.linked_keys:
            option.state |= QStyle.StateFlag.State_Selected
        style = option.widget.style() if option.widget else QApplication.style()
        rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, option, option.widget)
        text, option.text = option.text, ""
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, option, painter, option.widget)
        if tree.drop_target is not None and tree.drop_target == index.data(Qt.ItemDataRole.UserRole):
            painter.fillRect(option.rect, QColor(37, 174, 190, 145))
        path = QPainterPath()
        baseline = rect.y() + (rect.height() - option.fontMetrics.height()) / 2 + option.fontMetrics.ascent()
        path.addText(rect.x(), baseline, option.font, text)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.strokePath(path, QPen(QColor("#24374a"), 2))
        brush = index.data(Qt.ItemDataRole.ForegroundRole)
        selected = option.state & QStyle.StateFlag.State_Selected
        color = "#fff2b6" if selected else "#edf3fa"
        if not selected and tree.preselected and index.data(Qt.ItemDataRole.UserRole) == tree.preselected:
            color = tree.preselection_color
        if brush and not selected and tree.preselected != index.data(Qt.ItemDataRole.UserRole):
            color = brush.color()
        painter.fillPath(path, QColor(color))
        # The outline delegate draws paths, so Qt does not draw font underlines.
        if option.font.underline():
            painter.setPen(QPen(QColor(color), 1.5))
            painter.drawLine(rect.x(), round(baseline + 3),
                             rect.x() + option.fontMetrics.horizontalAdvance(text), round(baseline + 3))
        painter.restore()


@dataclass(frozen=True)
class TreeInsertion:
    """A gap among siblings. A plain row key instead means 'inside'."""
    parent: tuple
    before: tuple | None = None


class SpecificationTree(QTreeWidget):
    _SET_MIME = "application/x-watcad-tree-rows"

    def __init__(self, parent):
        super().__init__(parent)
        self._mask_pending = False
        self.linked_keys = set()
        self.preselected = self.preselection_color = None
        self.can_move_sets = self.move_sets = None
        self.script_commands = None
        self._moving_sets = []
        self.drop_target = None
        self._drop_line = None
        self._drag_scroll = QTimer(self, interval=90)
        self._drag_scroll.timeout.connect(self._scroll_drag)
        self.setDropIndicatorShown(False)
        self.setHeaderHidden(True)
        self.setItemDelegate(TreeTextDelegate(self))
        self.setFrameShape(QTreeWidget.Shape.NoFrame)
        self.setIndentation(19)
        self.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("""
            QTreeWidget { background: transparent; color: #edf3fa; border: none; font-size: 13px; }
            QTreeWidget::item { min-height: 23px; padding-right: 5px; }
            QTreeWidget::item:selected { background: rgba(71, 119, 169, 145); color: #fff2b6; }
            QTreeWidget::item:hover { background: rgba(92, 134, 175, 65); }
            QTreeWidget::branch { background: transparent; }
            QScrollBar:vertical { background: rgba(20, 35, 54, 80); width: 8px; }
            QScrollBar::handle:vertical { background: #a4b8ca; min-height: 20px; }
        """)
        self.expanded.connect(self.schedule_mask)
        self.collapsed.connect(self.schedule_mask)
        # Linked selections can expand ancestors while QSignalBlocker silences
        # the tree's expanded signal. Its selection model still reports the move.
        self.selectionModel().currentChanged.connect(self.schedule_mask)

    @staticmethod
    def _key(row):
        return row.data(0, Qt.ItemDataRole.UserRole) if row is not None else None

    @staticmethod
    def _script_row(key):
        return bool(key and key[0] in ("script", "folder", "markdown_folder", "markdown_document"))

    def _script_draggable(self, key):
        return self._script_row(key) and self.script_commands is not None and self.script_commands.can_edit()

    def _draggable(self, row):
        key = self._key(row)
        if self._script_row(key):
            return self._script_draggable(key)
        return key and len(key) == 2 and (key[0] in ("group", "geometry")
                        or (key[0] == "body" and key[1] != 0
                            and self._key(row.parent()) == ("part", None)))

    def _python_target(self, row):
        scripts = self.script_commands
        if (scripts and scripts.can_edit() and any(
                e.isVisible() and not e.in_output for e in scripts.candidates(scripts.owner))):
            from .pyscript.references import record_key
            return record_key(self._key(row))

    def mousePressEvent(self, event):
        # Preserve the normal range-selection gesture on all other rows.
        item = self.itemAt(event.position().toPoint())
        self.setDragEnabled(bool((self._draggable(item) or self._python_target(item))
                                 and event.button() == Qt.MouseButton.LeftButton))
        super().mousePressEvent(event)

    def _drag_roots(self):
        items = self.selectedItems()
        if not all(self._draggable(item) for item in items):
            return []
        # Preserve visual order even when Ctrl-clicks were made in reverse.
        # Children travel with a selected parent and never get flattened.
        selected = {self._key(item) for item in items}
        if len({(self._script_row(key), key[0].startswith("markdown_")) for key in selected}) > 1:
            return []
        roots = []
        for item in items:
            path = []
            current = item
            while current.parent() is not None:
                parent = current.parent()
                if self._key(parent) in selected:
                    break
                path.append(parent.indexOfChild(current))
                current = parent
            else:
                roots.append((path[::-1], self._key(item)))
        return [key for _, key in sorted(roots)]

    def startDrag(self, supported_actions):
        # Keep IDs in this tree. Never let QTreeWidget move or delete rows
        # itself: only the validated document transaction may change parents.
        if not supported_actions & Qt.DropAction.MoveAction:
            return
        keys = self._drag_roots()
        moving = keys and (self._script_row(keys[0]) or (
            callable(self.can_move_sets) and callable(self.move_sets)))
        items = self.selectedItems()
        target = self._python_target(items[0]) if len(items) == 1 else None
        if not moving and not target:
            return
        drag = QDrag(self)
        mime = QMimeData()
        if target:
            mime.setData("application/x-watcad-python-reference", target.encode())
        if moving:
            mime.setData(self._SET_MIME, b"1")
        drag.setMimeData(mime)
        drag.setPixmap(self.selectedItems()[0].icon(0).pixmap(28, 28))
        if not moving:
            drag.exec(Qt.DropAction.CopyAction)
            drag.deleteLater()
            return
        self._moving_sets = keys
        # During an internal drag the blank area below the last row is a
        # destination too. Normally it belongs to the 3D viewport.
        self.clearMask()
        # Outside this gesture .watPart drops pass through to the main window.
        self.setAcceptDrops(True)
        try:
            actions = Qt.DropAction.MoveAction
            if target:
                actions |= Qt.DropAction.CopyAction
            drag.exec(actions)
        finally:
            self._drag_scroll.stop()
            self._moving_sets = []
            self.setAcceptDrops(False)
            self._highlight_drop(None)
            self.update_mask()
            drag.deleteLater()

    def _internal_drag(self, event):
        return (self._moving_sets and event.source() is self
                and event.mimeData().hasFormat(self._SET_MIME)
                and event.possibleActions() & Qt.DropAction.MoveAction)

    def _highlight_drop(self, key, line=None):
        if (key, line) != (self.drop_target, self._drop_line):
            self.drop_target, self._drop_line = key, line
            self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._drop_line is not None:
            with QPainter(self.viewport()) as painter:
                start = self._drop_line
                painter.setPen(QPen(QColor("#6afff4"), 2))
                painter.drawLine(start, QPoint(self.viewport().width() - 6, start.y()))
                painter.drawEllipse(start, 3, 3)

    def _gap(self, row, below):
        # A line after an expanded row belongs below its entire visible subtree.
        parent = row.parent()
        index = parent.indexOfChild(row) + int(below)
        before = self._key(parent.child(index))
        if before == ("body", 0):
            return None, None
        if before and (before[0] == "measures" or
                       self._script_row(before) and not self._script_row(self._key(row))):
            before = None
        rect = self.visualItemRect(row)
        y = rect.top()
        if below:
            while row.isExpanded() and row.childCount():
                row = row.child(row.childCount() - 1)
            y = self.visualItemRect(row).bottom() + 1
        return TreeInsertion(self._key(parent), before), QPoint(rect.left(), y)

    def _drop_site(self, pos):
        root = self.topLevelItem(0)
        if not root or not self.viewport().rect().contains(pos):
            return None, None
        row = self.itemAt(pos)
        if row is None:
            if not root.isExpanded() or not root.childCount():
                return None, None
            # CAD rows end before the optional measures and scripts sections.
            for i in reversed(range(root.childCount())):
                last = root.child(i)
                if self._key(last)[0] not in ("measures", "folder"):
                    return self._gap(last, True)
            return None, None
        key = self._key(row)
        rect = self.visualItemRect(row)
        margin = max(4, rect.height() // 4)
        above, below = pos.y() - rect.top() < margin, rect.bottom() - pos.y() < margin
        if row.parent() is root:
            if key[0] in ("body", "group") and (above or below):
                return self._gap(row, below)
            if key[0] == "measures" and above:
                return self._gap(row, False)
        elif row is not root and (above or below):
            # At the end of a subtree, the indentation distinguishes a gap
            # inside the container from the gap after the entire container.
            if (key[0] in ("group", "geometry") and pos.x() >= rect.left()
                    and all(k in ("group", "geometry") for k, _ in self._moving_sets)):
                return self._gap(row, below)
            following = self.itemBelow(row)
            if below and (following is None or following.parent() is root):
                while row.parent() is not root:
                    row = row.parent()
                if self._key(row)[0] in ("body", "group"):
                    return self._gap(row, True)
        if key[0] in ("part", "body", "group") and key not in self._moving_sets:
            return key, None
        return None, None

    def _destination(self, pos):
        if self._moving_sets and self._script_row(self._moving_sets[0]):
            from .pyscript.drag import destination
            return destination(self, pos)
        key, line = self._drop_site(pos)
        if key is not None and callable(self.can_move_sets) and callable(self.move_sets):
            if self.can_move_sets(self._moving_sets, key):
                return key, line
        return None, None

    def _scroll_drag(self):
        bar = self.verticalScrollBar()
        delta = -1 if self._drag_pos.y() < 16 else 1
        previous = bar.value()
        bar.setValue(previous + delta)
        if bar.value() == previous:
            self._drag_scroll.stop()
        self._highlight_drop(*self._destination(self._drag_pos))

    def dragEnterEvent(self, event):
        # Enter can occur over a source row. Check the destination on each
        # move and again on release, even when the cursor has not moved.
        if self._internal_drag(event):
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if not self._internal_drag(event):
            event.ignore()
            return
        pos = self._drag_pos = event.position().toPoint()
        self._highlight_drop(*self._destination(pos))
        if pos.y() < 16 or pos.y() >= self.viewport().height() - 16:
            if not self._drag_scroll.isActive():
                self._drag_scroll.start()
        else:
            self._drag_scroll.stop()
        if self.drop_target is not None:
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._drag_scroll.stop()
        self._highlight_drop(None)
        event.accept()

    def dropEvent(self, event):
        self._drag_scroll.stop()
        key = self._destination(event.position().toPoint())[0] if self._internal_drag(event) else None
        self._highlight_drop(None)
        if key is None:
            event.ignore()
            return
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()
        if self._script_row(self._moving_sets[0]):
            from .pyscript.drag import move
            move(self, key)
        else:
            self.move_sets(self._moving_sets, key)

    def set_preselection(self, key, color=None):
        """Tint a linked row without selecting it or expanding its ancestors."""
        self.preselected, self.preselection_color = key, color
        self.viewport().update()

    def set_linked(self, keys):
        self.linked_keys = set(keys)
        self.viewport().update()

    def schedule_mask(self):
        # An expansion, selection and scroll may all belong to one layout pass.
        if self._mask_pending:
            return
        self._mask_pending = True
        QTimer.singleShot(0, self, self.update_mask)

    def update_mask(self):
        self._mask_pending = False
        if self._moving_sets:
            return
        # Only rows and scrollbars receive input. Empty transparent space
        # belongs to the underlying OpenGL widget, including its drag gestures.
        region = QRegion()
        iterator = self.invisibleRootItem()
        def visit(parent, depth):
            nonlocal region
            for index in range(parent.childCount()):
                item = parent.child(index)
                rect = self.visualItemRect(item)
                if rect.isValid():
                    width = min(self.width(), depth * 19 + self.fontMetrics().horizontalAdvance(item.text(0)) + 48)
                    region |= QRegion(QRect(0, rect.y(), width, rect.height()))
                if item.isExpanded():
                    visit(item, depth + 1)
        visit(iterator, 1)
        if self.verticalScrollBar().isVisible():
            bar = self.verticalScrollBar()
            region |= QRegion(QRect(bar.mapTo(self, QPoint()), bar.size()))
        self.setMask(region)

    def drawBranches(self, painter, rect, index):
        if self.model().hasChildren(index):
            x, y = rect.right() - 9, rect.center().y()
            path = QPainterPath()
            if self.isExpanded(index):
                path.moveTo(x - 4, y - 2); path.lineTo(x + 4, y - 2); path.lineTo(x, y + 3)
            else:
                path.moveTo(x - 2, y - 4); path.lineTo(x + 3, y); path.lineTo(x - 2, y + 4)
            path.closeSubpath()
            painter.fillPath(path, QColor("#dce7f1"))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.schedule_mask()

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self.schedule_mask()
