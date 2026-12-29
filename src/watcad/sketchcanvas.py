"""Projected sketch geometry with pixel-sized interactive annotations."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTransform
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


def draw_text(painter, rect, text, color):
    """Upright text with a glyph-sized shadow, leaving the scene visible."""
    painter.save()
    painter.setPen(QColor(9, 25, 40, 200))
    painter.drawText(rect.translated(1, 1), Qt.AlignmentFlag.AlignCenter, text)
    painter.setPen(QColor(color))
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
    painter.restore()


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
            self.curves = {}
            self.handles = {sk.ORIGIN: [0., 0.]}
            self.circle_centers = {("p", e["center"]): ("e", e["id"])
                                   for e in sketch["entities"] if e["kind"] == "circle"}
            self._update_geometry(sketch)
        self.background = None
        self.update()

    def _update_geometry(self, sketch):
        self.curves.update((e["id"], e) for e in sk.materialize(sketch))
        for key, xy in sketch["points"].items():
            self.handles[("p", key)] = xy
        for e in sketch["entities"]:
            if e["kind"] == "arc":
                for ref in sk.endpoints(sketch, ("e", e["id"])):
                    self.handles[ref] = sk.position(sketch, ref)

    def preview_drag(self, part):
        # A drag changes coordinates, never topology. Only replace the
        # moving handles and curves, retaining the stationary pixmaps.
        self.current = self.editor.drag.merge(part)
        self._update_geometry(part)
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
            # Build a unit path in local H/V space. Qt arcs use a downward
            # y axis, so negate angles before applying the plane transform.
            box = QRectF(-1, -1, 2, 2)
            path = QPainterPath()
            if curve["kind"] == "arc":
                start = -math.degrees(curve["start"])
                path.arcMoveTo(box, start)
                path.arcTo(box, start, -math.degrees(curve["end"] - curve["start"]))
            else:
                path.addEllipse(box)
            (hx, hy), (vx, vy) = self.editor.projection.matrix.T * curve["radius"]
            center = self.editor.screen(curve["center"])
            painter.drawPath(QTransform(hx, hy, vx, vy, *center).map(path))

    def grid(self, painter):
        editor = self.editor
        if editor.grid:
            pens = [QPen(QColor(190, 212, 237, alpha), 1) for alpha in (10, 28)]
            for a, b, major in editor.projection.grid_lines(self.width(), self.height(), editor.spacing):
                painter.setPen(pens[major])
                painter.drawLine(QPointF(*a), QPointF(*b))

    def axis(self, painter, index, color="#ffdd52"):
        projection = self.editor.projection
        start = QPointF(*projection.origin)
        tip, label = projection.axis(index)
        end = QPointF(*tip)
        delta = end - start
        unit = delta / math.hypot(delta.x(), delta.y())
        side = QPointF(-unit.y(), unit.x())
        base = end - 10*unit
        painter.save()
        painter.setPen(QPen(QColor(color), 2))
        painter.drawLine(start, base)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawPolygon(QPolygonF([end, base + side*3.5, base - side*3.5]))
        font = painter.font()
        font.setBold(True)
        font.setPixelSize(13)
        painter.setFont(font)
        rect = QRectF(0, 0, 18, 18)
        rect.moveCenter(QPointF(*label))
        draw_text(painter, rect, "HV"[index], color)
        painter.restore()
        return rect

    def paint_static(self, painter):
        editor = self.editor
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.grid(painter)
        self._paint_geometry(painter, moving=False)
        self.axis_labels = [] if editor.projection.edge_on else [self.axis(painter, i) for i in (0, 1)]

    def _paint_geometry(self, painter, *, moving):
        editor = self.editor
        affected = editor.drag.ids if editor.drag else ()
        result = editor.constraint_panel.preview or editor.session.result
        for key, curve in self.curves.items():
            if (key in affected) != moving:
                continue
            color = NORMAL if key in result.free else FIXED
            if curve.get("construction"):
                color = HOVER
            self.curve(painter, curve, ERROR if key in editor.problem else color)
        painter.setPen(QPen(QColor(NORMAL), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for (_, key), xy in self.handles.items():
            if (key in affected) == moving:
                painter.drawPoint(self.point(xy))

    def selection_color(self, ref):
        if self.editor.tool == "constraints" and self.editor.constraint_panel.axis_ref == ref:
            return "#68f5ff"
        return SELECTED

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
        elif ref in (sk.H_AXIS, sk.V_AXIS) and not self.editor.projection.edge_on:
            self.axis(painter, int(ref == sk.V_AXIS), color)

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
        if warning:
            painter.fillRect(box, QColor("#9a292a"))
        draw_text(painter, box, text, "#ecfaff")
        self.reserved.append(box)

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
        self.reserved.append(rect)
        if tool:
            painter.setBrush(QColor("#e3edf6"))
            painter.drawRoundedRect(rect, 4, 4)
            self.tool_icons[tool].paint(painter, rect.toRect())
        else:
            font = painter.font()
            font.setBold(True)
            font.setPixelSize(14)
            painter.setFont(font)
            draw_text(painter, rect, SNAP_SYMBOLS[snap], HOVER)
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
                painter.drawPolygon(QPolygonF([self.point(a), self.point((xy[0], a[1])),
                                              cursor, self.point((a[0], xy[1]))]))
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
                self.paint_static(painter)
            # Cache annotations separately to break only their lines under
            # transient values, leaving the underlying sketch intact.
            self.labels = QPixmap(size)
            self.labels.setDevicePixelRatio(ratio)
            self.labels.fill(Qt.GlobalColor.transparent)
            if not editor.projection.edge_on:
                with QPainter(self.labels) as painter:
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                    font = painter.font()
                    font.setPixelSize(13)
                    painter.setFont(font)
                    fixed = (dict(self.current, constraints=editor.drag.stationary)
                             if editor.drag else self.current)
                    editor.dimensions.paint(painter, fixed, reserved=self.axis_labels,
                                            show_selection=editor.selection_box is None)
                    self.fixed_hits = editor.label_hits
                    self.fixed_bounds = editor.label_bounds
        with QPainter(self) as painter:
            painter.drawPixmap(0, 0, self.background)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if editor.drag:
                self._paint_geometry(painter, moving=True)
            editor.relations.paint(painter)
            font = painter.font()
            font.setPointSize(11)
            painter.setFont(font)
            if editor.preselection and not editor.view.navigating:
                self.highlight(painter, editor.preselection, HOVER)
            for ref in editor.displayed_selection:
                # A selected label can refer to geometry outside the window.
                # Keep those witnesses unselected after release, too.
                if ref[0] != "c" or (not editor.selection_box and ref not in editor.enclosed_labels):
                    self.highlight(painter, ref, self.selection_color(ref))
            self.reserved = []
            if not editor.projection.edge_on:
                preview = not editor.view.navigating and (not editor.hover_hidden or editor.input is not None)
                if preview:
                    self.preview(painter)
                if editor.drag and editor.drag.moving:
                    # Keep moving labels clear of stationary labels. The
                    # cached dimension lines break under their new positions.
                    moving = dict(self.current, constraints=editor.drag.moving)
                    reserved = self.axis_labels + [rect for rect, _ in self.fixed_hits] + self.reserved
                    font.setPixelSize(13)
                    painter.setFont(font)
                    editor.dimensions.paint(painter, moving, reserved=reserved)
                    self.reserved.extend(rect for rect, _ in editor.label_hits)
                    editor.label_hits = self.fixed_hits + editor.label_hits
                    editor.label_bounds.update(self.fixed_bounds)
                editor.dimensions.paint_overlay(painter, self.labels, preview=preview, reserved=self.reserved)
                if editor.selection_box:
                    self.paint_selection_box(painter, editor.selection_box)

    def paint_selection_box(self, painter, box):
        rect = QRectF(QPointF(*box.start), QPointF(*box.end)).normalized()
        painter.fillRect(rect, QColor(89, 223, 255, 25))
        painter.setPen(QPen(QColor(HOVER), 1.5))
        painter.drawRect(rect)
        selected = set(box.selection)
        painter.setPen(QPen(QColor(SELECTED), 1.5))
        for label, identifier in self.editor.label_hits:
            if ("c", identifier) in selected:
                painter.drawRect(label)
