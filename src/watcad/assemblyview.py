"""Camera-following assembly symbols projected from occurrence-local geometry."""

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .assembly import matrix, world_poses
from .assemblyicons import icon
from .assemblyrefs import resolve_target


def primitive(target, parts, world):
    """The solver already maps an external child's shape into its local root."""
    obj = resolve_target(target, parts)
    m = matrix(world[target["node"]])
    origin = m[:3, :3] @ obj["origin"] + m[:3, 3]
    center = m[:3, :3] @ obj.get("centroid", obj["origin"]) + m[:3, 3]
    direction = obj.get("direction")
    if direction is not None:
        direction = m[:3, :3] @ direction
    return origin, center, direction, obj.get("area", 0.)


def _visible(doc, node):
    while node != "root":
        record = doc.node(node)
        if not record["visible"]:
            return False
        node = record["parent"]
    return True


def _component_center(ws, doc, world, node):
    # Fix and Fix Together target whole branches. Use the bounds of the visible
    # solids, including the relative poses of external subassembly leaves.
    branch = {node, *doc.descendants(node)}
    corners = []
    resolved = getattr(ws, "resolved", None)
    for key, (_, snap, relative) in ws.parts.items():
        owner = key[0]
        if owner not in branch or not _visible(doc, owner):
            continue
        if resolved and key not in resolved.visible:
            continue
        hidden = resolved.sources[key].history.hidden_bodies if resolved else ()
        transform = matrix(world[owner]) @ matrix(relative)
        for bid, body in snap["bodies"].items():
            if bid in hidden or bid in snap.get("consumed", {}) or not body.get("metrics"):
                continue
            low, high = np.asarray(body["metrics"]["bounds"])
            center = transform[:3, :3] @ ((low + high) / 2) + transform[:3, 3]
            radius = np.abs(transform[:3, :3]) @ ((high - low) / 2)
            corners.extend((center - radius, center + radius))
    if not corners:
        return matrix(world[node])[:3, 3]
    return (np.min(corners, axis=0) + np.max(corners, axis=0)) / 2


def _text(c):
    if c["kind"] == "Offset":
        return f'{c["value"]:g} mm'
    if c["kind"] == "Angle":
        return {"parallel": "∥", "perpendicular": "90°"}.get(c["mode"], f'{c["value"]:g}°')
    return ""


class ConstraintLayer(QWidget):
    """Non-interactive overlay. The workspace routes clicks on symbol rectangles."""

    def __init__(self, ws):
        super().__init__(ws.viewport)
        self.ws = ws
        self.view = ws.viewport
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.view.installEventFilter(self)
        self.labels = {}
        self.records = []
        self.hide()

    def eventFilter(self, obj, event):
        if obj is self.view and event.type() == QEvent.Type.Resize:
            self.setGeometry(self.view.rect())
        return False

    def refresh(self, doc, preview=None, editing=None):
        self.records.clear()
        self.labels.clear()
        ws = self.ws
        world = world_poses(doc)
        applied = {c["id"]: c for c in doc.applied}
        for c in [*doc.constraints, preview]:
            if not c or c is not preview and (not c["visible"] or c["id"] == editing):
                continue
            anchors, areas = [], []
            for t in c["targets"]:
                try:
                    if not _visible(doc, t["node"]):
                        continue
                    if c["kind"] in ("Fix", "Fix Together", "Manipulation"):
                        point = _component_center(ws, doc, world, t["node"])
                        anchors.append((point, None))
                    else:
                        key = t["node"], tuple(t.get("path", ()))
                        if hasattr(ws, "resolved") and key not in ws.resolved.visible:
                            continue
                        _, center, direction, area = primitive(t, ws.parts, world)
                        anchors.append((center, direction))
                        areas.append(area)
                except (KeyError, ValueError, IndexError, StopIteration):
                    continue  # A broken link may leave just one valid endpoint.
            if not anchors:
                continue
            selected = c is preview or c["id"] == ws.selected_constraint
            if c["kind"] == "Contact" and len(areas) == 2:
                # One plate may be shared by many fasteners. Put the compact
                # leader on the smaller contact face. Keep its label stable
                # during selection so a second click can open the definition.
                if areas[0] > areas[1]:
                    anchors.reverse()
                if (not selected and c["id"] not in ws.errors and c["id"] in applied
                        and c["targets"] == applied[c["id"]]["targets"]):
                    anchors = anchors[:1]
            color = "#89ebac"
            if not c.get("enabled", True):
                color = "#adb5c4"
            elif c["id"] in ws.errors:
                color = "#ff7777"
            elif c["id"] in ws.warnings or (doc.pending and c != applied.get(c["id"])):
                color = "#ffe788"
            self.records.append((c, anchors, "#ffae39" if selected else color, selected))
        self.setGeometry(self.view.rect())
        self.setVisible(bool(self.records))
        self.update()

    def hit(self, x, y):
        return next((key for key, box in self.labels.items() if box.contains(QPointF(x, y))), None)

    def _arrow(self, painter, start, end):
        d = end - start
        length = np.hypot(d.x(), d.y())
        if length < 9:
            return
        d /= length
        n = QPointF(-d.y(), d.x())
        painter.drawLine(start, end)
        painter.drawPolyline(QPolygonF([end - d*7 + n*3, end, end - d*7 - n*3]))

    def paintEvent(self, event):
        view = self.view
        if view._disposed or min(view.render_window.GetSize()) <= 0:
            return
        self.labels.clear()
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            for c, anchors, color, selected in self.records:
                points = [QPointF(*view.qt_position(x)) for x, _ in anchors]
                center = points[0] if c["kind"] == "Contact" else sum(points, QPointF()) / len(points)
                if not self.rect().contains(center.toPoint()):
                    continue
                text = _text(c)
                box = QRectF(0, 0, 24 + (p.fontMetrics().horizontalAdvance(text)+6 if text else 0), 24)
                side = -1 if c["kind"] == "Contact" else 1
                for i in range(2 * len(self.labels) + 2):
                    y = (1 if i % 2 else -1) * (24 + 27 * (i // 2))
                    box.moveCenter(center + QPointF(side * 35, y))
                    box.moveLeft(max(2, min(box.left(), self.width() - box.width() - 2)))
                    box.moveTop(max(2, min(box.top(), self.height() - box.height() - 2)))
                    if box.top() >= 0 and box.bottom() < self.height() and not any(
                            box.intersects(rect) for rect in self.labels.values()):
                        break
                pen = QPen(QColor(color), 2.2 if selected else 1.5)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                for j, pt in enumerate(points):
                    p.drawLine(pt, center)
                    if c["kind"] == "Offset":
                        self._arrow(p, center, pt)
                    direction = anchors[j][1]
                    if selected and direction is not None:
                        scale = 68 * view.camera.parallel_scale / max(1, self.height())
                        self._arrow(p, pt, QPointF(*view.qt_position(anchors[j][0] + direction * scale)))
                p.drawLine(center, box.center())
                p.setBrush(QColor(17, 39, 62, 218))
                p.drawRoundedRect(box, 4, 4)
                icon(c["kind"]).paint(p, QRectF(box.x()+2, box.y()+2, 20, 20).toRect())
                if text:
                    p.drawText(box.adjusted(23, 0, -1, 0), Qt.AlignmentFlag.AlignCenter, text)
                if c["id"]:
                    self.labels[c["id"]] = box
