"""Screen-space rendering for the normal-to-plane, parallel Sketcher camera."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from . import sketch as sk
from .chrome import tool_icon


NORMAL = "#f1f3f5"
SELECTED = "#ff9d24"
HOVER = "#59dfff"
FIXED = "#65e58a"
ERROR = "#ff5959"
SYMBOLS = {
    "coincident": "●", "horizontal": "H", "vertical": "V", "parallel": "∥",
    "perpendicular": "⊥", "concentric": "◎", "tangent": "T", "equal": "=",
    "symmetry": "≡", "fix": "F", "midpoint": "M",
}
SNAP_SYMBOLS = {**SYMBOLS, "origin": "⊕", "center": "◎", "intersection": "×",
                "point": "●", "endpoint": "□"}


def _scissors(ratio):
    """Put the trim hotspot at the blade crossing, with a light and dark outline."""
    image = QPixmap(round(28 * ratio), round(28 * ratio))
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.GlobalColor.transparent)
    with QPainter(image) as painter:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for width, color in ((4, "#122943"), (1.8, NORMAL)):
            painter.setPen(QPen(QColor(color), width))
            for sign in (-1, 1):
                painter.drawLine(QPointF(4, 12 + 8*sign), QPointF(20, 12 - 5*sign))
                painter.drawEllipse(QPointF(22, 12 - 6*sign), 3.5, 3.5)
    return QCursor(image, 14, 12)


class SketchCanvas(QWidget):
    """Cache the stationary drawing separately from the cursor and live guides."""

    def __init__(self, editor):
        super().__init__(editor.view)
        self.editor = editor
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setGeometry(editor.view.rect())
        self.background = None
        self.current = None
        self.trim_cursor = _scissors(self.devicePixelRatioF())
        self.tool_icons = {tool: tool_icon(tool.title()) for tool in editor.drawing}
        self.show()

    def refresh(self, sketch):
        if self.current is not sketch:
            self.current = sketch
            self.curves = {e["id"]: e for e in sk.materialize(sketch)}
            self.handles = {sk.ORIGIN: [0., 0.]}
            for key in sketch["points"]:
                self.handles[("p", key)] = sketch["points"][key]
            for e in sketch["entities"]:
                if e["kind"] == "arc":
                    for ref in sk.endpoints(sketch, ("e", e["id"])):
                        self.handles[ref] = sk.position(sketch, ref)
        self.background = None
        self.update()

    def point(self, xy):
        return QPointF(*self.editor.screen(xy))

    def line(self, painter, a, b):
        painter.drawLine(self.point(a), self.point(b))

    def marker(self, painter, xy, color, radius=4):
        painter.setPen(QPen(QColor(color), 2))
        painter.drawEllipse(self.point(xy), radius, radius)

    def curve(self, painter, curve, color, width=2):
        pen = QPen(QColor(color), width)
        if curve.get("construction"):
            pen.setStyle(Qt.PenStyle.DashDotLine if curve.get("axis") else Qt.PenStyle.DashLine)
        painter.setPen(pen)
        if curve["kind"] == "line":
            self.line(painter, *curve["points"])
        elif curve["kind"] == "point":
            self.marker(painter, curve["points"][0], color)
        else:
            r = curve["radius"] * self.editor.scale
            center = self.point(curve["center"])
            if curve["kind"] == "arc":
                box = QRectF(center.x()-r, center.y()-r, 2*r, 2*r)
                start = round(16 * math.degrees(curve["start"]))
                painter.drawArc(box, start, round(16 * math.degrees(curve["end"])) - start)
            else:
                painter.drawEllipse(center, r, r)

    def grid(self, painter):
        editor = self.editor
        x, y = editor.screen((0, 0))
        w, h = self.width(), self.height()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        if editor.grid:
            step = editor.spacing * editor.scale
            while step < 5:
                step *= 5
            for axis, (origin, length) in enumerate(((x, w), (y, h))):
                for index in range(math.floor(-origin/step), math.ceil((length-origin)/step)):
                    pos = round(origin + index*step)
                    painter.setPen(QPen(QColor(190, 212, 237, 47 if index % 10 == 0 else 18), 0))
                    painter.drawLine(*((pos, 0, pos, h) if axis == 0 else (0, pos, w, pos)))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for label, color, a, b, text in (
            ("H", "#ffb290", (0, y), (w, y), (x+75, y-6)),
            ("V", "#94eab4", (x, 0), (x, h), (x+6, y-75)),
        ):
            painter.setPen(QPen(QColor(color), 1))
            painter.drawLine(QPointF(*a), QPointF(*b))
            painter.drawText(QPointF(*text), label)

    def paint_static(self, painter):
        editor = self.editor
        self.grid(painter)
        for key, curve in self.curves.items():
            color = NORMAL if key in editor.session.result.free else FIXED
            if curve.get("construction"):
                color = HOVER
            self.curve(painter, curve, ERROR if key in editor.problem else color)
        painter.setPen(QPen(QColor(NORMAL), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for xy in self.handles.values():
            painter.drawPoint(self.point(xy))
        editor.dimensions.paint(painter, self.current)

    def highlight(self, painter, ref, color):
        if ref in self.handles:
            self.marker(painter, self.handles[ref], color, 5)
        elif ref[0] == "e" and ref[1] in self.curves:
            self.curve(painter, self.curves[ref[1]], color, 3)
        elif ref[0] == "c":
            c = next((c for c in self.current["constraints"] if c["id"] == ref[1]), None)
            if c:
                for target in c["refs"]:
                    self.highlight(painter, target, color)
        elif ref in (sk.H_AXIS, sk.V_AXIS):
            painter.setPen(QPen(QColor(color), 2))
            x, y = self.editor.screen((0, 0))
            if ref == sk.H_AXIS:
                painter.drawLine(QPointF(0, y), QPointF(self.width(), y))
            else:
                painter.drawLine(QPointF(x, 0), QPointF(x, self.height()))

    def badge(self, painter, point, text, warning=False):
        width = painter.fontMetrics().horizontalAdvance(text) + 16
        x, y = point.x()+17, point.y()+17
        if x + width > self.width():
            x = point.x()-17-width
        if warning and "center" in self.editor.preview:
            center = self.point(self.editor.preview["center"])
            if point.y() < center.y() and point.y() > 44:
                y = point.y()-42
            if point.x() < center.x() and point.x() > width + 18:
                x = point.x()-17-width
        if y + 25 > self.height():
            y = point.y() - (42 if warning else 64)
        elif not warning and point.y() <= 34:
            y = point.y()+40
        box = QRectF(max(0, x), max(0, y), width, 23)
        painter.fillRect(box, QColor("#9a292a") if warning else QColor(11, 31, 52, 224))
        painter.setPen(QColor("#ecfaff"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def symbol(self, painter, point, *, tool=None, snap=None):
        # Keep the tool and inference separated from the pointer and the value.
        offset = 14 if tool else -34
        if point.x() < 36:
            offset = 14 if tool else 37
        elif point.x() > self.width() - 36:
            offset = -34 if tool else -57
        x = max(0, min(self.width() - 20, point.x() + offset))
        y = point.y() - 34 if point.y() > 34 else point.y() + 14
        rect = QRectF(x, y, 20, 20)
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#e3edf6" if tool else "#123352"))
        painter.drawRoundedRect(rect, 4, 4)
        if tool:
            self.tool_icons[tool].paint(painter, rect.toRect())
        else:
            painter.setPen(QColor(HOVER))
            font = painter.font()
            font.setBold(True)
            font.setPixelSize(14)
            painter.setFont(font)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, SNAP_SYMBOLS[snap])
        painter.restore()

    def snap(self, painter, pick):
        if not pick or not pick.kind:
            return
        for ref in pick.refs:
            self.highlight(painter, ref, HOVER)
        painter.setPen(QPen(QColor(HOVER), 1, Qt.PenStyle.DashLine))
        for start, end in pick.guides:
            a, b = self.point(start), self.point(end)
            delta = b - a
            extra = delta * (28 / max(1., math.hypot(delta.x(), delta.y())))
            painter.drawLine(a - extra, b + extra)
        self.marker(painter, pick.xy, HOVER, 6)
        self.symbol(painter, self.point(pick.xy), snap=pick.kind)

    def preview(self, painter):
        editor = self.editor
        if editor.preview is not None:
            self.curve(painter, dict(editor.preview, construction=False), ERROR, 5)
            for xy in editor.cuts:
                self.marker(painter, xy, HOVER)
            for rect, identifier in editor.label_hits:
                if identifier in editor.removed:
                    painter.setPen(QPen(QColor(ERROR), 2))
                    painter.drawLine(rect.bottomLeft(), rect.topRight())
            if editor.trim_warning:
                self.badge(painter, self.point(editor.raw), editor.trim_warning, warning=True)
        if editor.drag_pick and not editor.hover_error:
            self.snap(painter, editor.drag_pick)
        if editor.provisional:
            for curve in editor.provisional:
                self.curve(painter, curve, SELECTED)
        if editor.hover is None or editor.tool not in editor.drawing:
            return
        xy, tool, pick = editor.hover, editor.tool, editor.pick
        cursor = self.point(xy)
        painter.setPen(QPen(QColor(NORMAL), 1))
        painter.drawLine(cursor-QPointF(9, 0), cursor+QPointF(9, 0))
        painter.drawLine(cursor-QPointF(0, 9), cursor+QPointF(0, 9))
        text = ""
        if editor.pending:
            a = editor.pending[-1]
            self.marker(painter, a, HOVER)
            dx, dy = xy[0]-a[0], xy[1]-a[1]
            length, angle = math.hypot(dx, dy), math.atan2(dy, dx)
            construction = editor.construction or tool == "axis"
            color = HOVER if construction else NORMAL
            if tool == "rectangle":
                text = f"W {abs(dx):.2f}   H {abs(dy):.2f} mm"
                pen = QPen(QColor(color), 2)
                if construction:
                    pen.setStyle(Qt.PenStyle.DashLine)
                painter.setPen(pen)
                painter.drawRect(QRectF(self.point(a), cursor).normalized())
            elif tool in ("circle", "arc"):
                center = editor.pending[0]
                painter.setPen(QPen(QColor(HOVER), 1, Qt.PenStyle.DashLine))
                self.line(painter, center, xy)
                if len(editor.pending) == 1:
                    text = f"Ø {2*length:.2f} mm" if tool == "circle" else f"R {length:.2f} mm"
                    curve = dict(kind="circle", center=center, radius=length)
                else:
                    self.line(painter, center, a)
                    self.marker(painter, center, HOVER)
                    start = math.atan2(a[1]-center[1], a[0]-center[0])
                    sweep = (math.atan2(xy[1]-center[1], xy[0]-center[0])-start) % sk.TAU
                    radius = math.dist(center, a)
                    text = f"R {radius:.2f} mm   {math.degrees(sweep):.2f}°"
                    curve = dict(kind="arc", center=center, radius=radius, start=start, end=start+sweep)
                self.curve(painter, dict(curve, construction=construction), color)
            else:
                self.curve(painter, dict(kind="line", points=[a, xy], construction=construction,
                                         axis=tool == "axis"), color)
                text = f"L {length:.2f} mm   {math.degrees(angle):.2f}°"
                if tool == "profile" and len(editor.pending) > 1:
                    self.marker(painter, editor.pending[0], HOVER)
        # Input has focus. Keep the pending shape visible without a duplicate
        # value or a snap symbol at the numeric editor's position.
        if editor.input:
            return
        if editor.closing_profile:
            self.marker(painter, editor.pending[0], HOVER, 10)
        else:
            self.snap(painter, pick)
        self.symbol(painter, cursor, tool=tool)
        if text:
            self.badge(painter, cursor, text)

    def paintEvent(self, event):
        editor = self.editor
        if editor.closed or self.current is None or not self.width() or not self.height():
            return
        editor.update_transform()
        ratio = self.devicePixelRatioF()
        size = self.size() * ratio
        if self.background is None or self.background.size() != size or self.background.devicePixelRatio() != ratio:
            self.background = QPixmap(size)
            self.background.setDevicePixelRatio(ratio)
            self.background.fill(Qt.GlobalColor.transparent)
            with QPainter(self.background) as painter:
                font = painter.font()
                font.setPointSize(10)
                painter.setFont(font)
                self.paint_static(painter)
        with QPainter(self) as painter:
            painter.drawPixmap(0, 0, self.background)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            font = painter.font()
            font.setPointSize(11)
            painter.setFont(font)
            if editor.preselection and not editor.view.navigating:
                self.highlight(painter, editor.preselection, HOVER)
            for ref in editor.selection:
                self.highlight(painter, ref, SELECTED)
            if not editor.view.navigating and (not editor.hover_hidden or editor.input):
                self.preview(painter)
                editor.dimensions.paint_preview(painter)
