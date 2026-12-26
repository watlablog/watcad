"""Results overlays. Keep sampling in material coordinates, separate from rendering."""
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .evaluations import evaluate, unit
from .scene_plot import material_point


def pick_point(scene, x, y):
    hit = scene.view.pick_surface(x, y)
    if not hit:
        return None
    picker = scene.view.surface_picker
    actor = picker.GetActor()
    if actor is None or actor not in (scene.plot.contour, scene.plot.cap):
        return None
    return material_point(scene.plot.result.arrays, actor.mapper.dataset, hit[0], picker.GetPCoords())


def rim(scene, x, y):
    """Look up analytic CAD data only when it matches this result's geometry."""
    if scene.plot.cad is None or scene.doc.part is None:
        raise ValueError("Matching CAD is unavailable. Enter the circle dimensions.")
    # A click precisely on a silhouette may just miss the displayed triangles.
    # Try a small screen-space neighbourhood and verify the picked CAD curve.
    tol = 12 * scene.view.camera.parallel_scale / max(1, scene.view.height())
    curves = [e for e in scene.doc.part.snapshot["bodies"][0]["measure_items"]["edge"]
              if e["kind"] in ("circle", "arc")]
    found = []
    for dx, dy in ((0, 0), (3, 0), (-3, 0), (0, 3), (0, -3)):
        p = pick_point(scene, x + dx, y + dy)
        if p is None:
            continue
        for edge in curves:
            vec = p - edge["center"]
            normal = np.asarray(edge["normal"])
            z = vec @ normal
            radial = vec - z*normal
            length = np.linalg.norm(radial)
            dist = np.hypot(z, length - edge["radius"])
            if edge["kind"] == "arc" and dist <= tol and length:
                # The chord divides the support circle into two arcs. Only
                # the side containing the stored midpoint belongs to this rim.
                a, mid, b = np.asarray(edge["points"])
                side = np.cross(normal, b - a)
                foot = edge["center"] + radial*(edge["radius"]/length)
                if ((mid - a) @ side) * ((foot - a) @ side) < 0:
                    dist = min(np.linalg.norm(p - a), np.linalg.norm(p - b))
            if dist <= tol:
                found.append((dist, edge))
        if found:
            return min(found, key=lambda pair: pair[0])[1]
    raise ValueError("Pick a circular CAD rim or enter the circle dimensions.")


def _curve(painter, xy, visible, color, width):
    path = QPainterPath()
    for i, ok in enumerate(visible):
        if ok:
            if i and visible[i-1]:
                path.lineTo(*xy[i])
            else:
                path.moveTo(*xy[i])
    painter.setPen(QPen(QColor(color), width))
    painter.drawPath(path)


class Evaluations:
    """Model-space annotations painted in the existing transparent Qt overlay."""

    def __init__(self, scene):
        self.scene = scene
        self.clear()

    def clear(self):
        self.rows = {}
        self.editor = self.draft = self.index = self.focus = self.case = None

    def refresh(self):
        self.clear()
        scene = self.scene
        self.case = next((c for c in scene.doc.cases
                          if scene.doc.results.get(c["id"]) is scene.plot.result), None)
        if self.case:
            for item in self.case.get("evaluations", []):
                try:
                    values = evaluate(scene.plot.result, item)
                except (ValueError, RuntimeError):
                    values = None
                self.rows[item["id"]] = item, values
        self.update()

    def update(self):
        overlay = self.scene.overlay
        overlay.setVisible(bool(overlay.guides or self.rows or self.draft))
        overlay.update()

    def preview(self, item=None, table=None, index=0):
        self.draft = (item, table) if table is not None else None
        self.index = index
        self.update()

    def paint(self, painter):
        scene = self.scene
        items = [row for uid, row in self.rows.items() if row[0]["visible"]
                 and not (self.editor and self.editor.uid == uid)]
        if self.draft:
            items.append(self.draft)
        if not items:
            return
        scale = scene.controls.scale.value()
        for item, table in items:
            if table is None:
                continue
            mask = table["valid"].copy()
            xyz = table["xyz_mm"] + scale*table["displacement"]
            if scene.plane is not None:
                origin, normal = scene.plane
                mask &= (xyz - origin) @ normal <= 1.e-6
            if not mask.any():
                continue
            selected = self.focus == item["id"] or self.draft and item is self.draft[0]
            xy = scene.view.qt_positions(xyz)
            color = "#ffb644" if selected else "#8af6ef"
            _curve(painter, xy, mask, "#122334", 4)
            _curve(painter, xy, mask, color, 2)
            i = self.index if self.draft and item is self.draft[0] else int(np.argmax(mask))
            if not mask[i]:
                continue
            p = QPointF(*xy[i])
            painter.setPen(QPen(QColor("#122334"), 1.5))
            painter.setBrush(QColor(color))
            painter.drawEllipse(p, 5., 5.)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            name = item["name"]
            if item["type"] == "probe" or selected:
                field = item["field"]
                title = field.replace("_", " ").replace("stress ", "σ ").replace("displacement ", "U ")
                name += f"   {title}   {table[field][i]:.6g} {unit(field)}"
            text = painter.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, 290)
            label = QRectF(p.x()+9, p.y()-27, painter.fontMetrics().horizontalAdvance(text)+14, 22)
            painter.fillRect(label, QColor(19, 38, 57, 235))
            painter.setPen(QColor(color))
            painter.drawText(label, Qt.AlignmentFlag.AlignCenter, text)


class PathGraph(QWidget):
    hovered = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(135)
        self.setMouseTracking(True)
        self.x = self.index = None

    def show_data(self, table, field, angle=False):
        self.x = self.index = None
        if table is not None:
            self.index = 0
            self.x = np.asarray(table["angle_deg"] if angle else table["distance_mm"])
            self.axis = "Angle [°]" if angle else "Distance [mm]"
            self.y, self.units = table[field], unit(field)
            self.mask = table["valid"] & np.isfinite(self.y) & np.isfinite(self.x)
        self.update()

    def _plot(self):
        return QRectF(77, 13, self.width()-95, self.height()-47)

    def mouseMoveEvent(self, event):
        if self.x is not None:
            box = self._plot()
            first, last = self.x[0], self.x[-1]
            x = first + (event.position().x()-box.left()) / max(1, box.width()) * (last-first)
            self.hovered.emit(int(np.abs(self.x-x).argmin()))

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.fillRect(self.rect(), QColor("#152839"))
            p.setPen(QColor("#cde3f4"))
            if self.x is None or not self.mask.any():
                p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No points inside the mesh")
                return
            box = self._plot()
            ymin, ymax = min(self.y[self.mask]), max(self.y[self.mask])
            if abs(ymax-ymin) < 1e-12:
                ymin, ymax = ymin-1, ymax+1
            x0, x1 = self.x[0], self.x[-1]
            xy = np.column_stack((box.left() + box.width()*(self.x-x0)/(x1-x0 or 1),
                                  box.bottom() - box.height()*(self.y-ymin)/(ymax-ymin)))
            for t in (0., .5, 1.):
                y = box.bottom()-box.height()*t
                p.setPen(QColor("#446077"))
                p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
                p.setPen(QColor("#cde3f4"))
                p.drawText(QRectF(0, y-10, 72, 20), Qt.AlignmentFlag.AlignCenter, f"{ymin+t*(ymax-ymin):.4g}")
            p.drawText(QPointF(8, self.height()-10), self.units)
            p.drawText(QPointF(box.left(), self.height()-10), f"{x0:g}")
            p.drawText(QRectF(box.left(), box.bottom()+5, box.width(), 24),
                       Qt.AlignmentFlag.AlignCenter, self.axis)
            p.drawText(QRectF(box.left(), box.bottom()+5, box.width(), 24),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{x1:.5g}")
            _curve(p, xy, self.mask, "#71e4df", 2)
            if self.mask.sum() <= 80:
                for point in xy[self.mask]:
                    p.drawEllipse(QPointF(*point), 1.8, 1.8)
            p.setPen(QColor("#ffb446"))
            x, y = xy[self.index]
            p.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))
            if self.mask[self.index]:
                p.setBrush(QColor("#ffb446"))
                p.drawEllipse(QPointF(x, y), 4., 4.)
