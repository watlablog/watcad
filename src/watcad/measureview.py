"""Readable measurement values and mouse-transparent, camera-following annotations."""

import math

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget


def _number(value):
    if abs(value) < 1e-9:
        return "0"
    if abs(value) < 1e-5 or abs(value) >= 1e9:
        return f"{value:.7g}"
    return f"{value:.6f}".rstrip("0").rstrip(".")


def _value(v, suffix=""):
    return (", ".join(map(_number, v)) if isinstance(v, list) else _number(v)) + suffix


def rows(r):
    values = []
    mark = "≈ " if r.get("approx") else ""

    def add(key, label, suffix=" mm"):
        if key in r:
            values.append((label, mark+_value(r[key], suffix)))

    if "distance" in r:
        add("distance", "Minimum distance")
        values.extend(("Δ"+axis, mark+_value(n, " mm")) for axis, n in zip("XYZ", r["delta"]))
        if "angle" not in r:
            values.append(("Angle", "—"))
        else:
            add("angle", "Angle", "°")
        for i, p in enumerate(r["points"], 1):
            values.append((f"Point {i}", mark+_value(p, " mm")))
    elif "mass" in r:
        add("volume", "Volume", " mm³")
        add("area", "Surface area", " mm²")
        add("mass", "Mass", " kg")
        add("density", "Density", " kg/m³")
        add("centroid", "Center of gravity")
        for axis, v in zip("xyz", r["inertia"]):
            values.append((f"I{axis}x, I{axis}y, I{axis}z", _value(v, " kg·mm²")))
        add("principal", "Principal moments", " kg·mm²")
    else:
        values.append(("Geometry", r["kind"].title()))
        add("point", "Coordinates")
        add("radius", "Radius")
        if "radius" in r:
            values.append(("Diameter", mark+_value(2*r["radius"], " mm")))
        add("major_radius", "Major radius")
        add("length", "Circumference" if r["kind"] == "circle" else "Length")
        add("angle", "Central angle", "°")
        if r["kind"] in ("arc", "line", "curve"):
            values.extend([("Start", mark+_value(r["points"][0], " mm")),
                           ("End", mark+_value(r["points"][-1], " mm"))])
        add("center", "Axis point" if "axis" in r else "Center")
        add("area", "Area", " mm²")
        add("perimeter", "Perimeter")
        add("centroid", "Area centroid")
        add("origin", "Plane origin")
        add("normal", "Normal", "")
        if r["kind"] != "plane":
            add("direction", "Direction", "")
        add("axis", "Axis", "")
    return values


def summary(record):
    r = record["result"]
    prefix = "Last value · " if record.get("error") else "Fixed · " if record.get("fixed") else ""
    prefix += "≈ " if r.get("approx") else ""
    if "distance" in r:
        value = _value(r["distance"], " mm")
        if "angle" in r:
            value += "   "+_value(r["angle"], "°")
    elif "mass" in r:
        value = _value(r["mass"], " kg")
    elif "radius" in r:
        value = "R"+_value(r["radius"], " mm")
    elif "area" in r:
        value = _value(r["area"], " mm²")
    elif "length" in r:
        value = _value(r["length"], " mm")
    else:
        value = _value(r["anchor"], " mm")
    return prefix+value


class MeasureLayer(QWidget):
    """One overlay per viewport. Only the label rectangles intercept dragging."""

    def __init__(self, part):
        super().__init__(part.viewport)
        self.part = part
        self.view = part.viewport
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.view.interactor.installEventFilter(self)
        self.view.installEventFilter(self)
        self.labels = {}
        self.revealed = None
        self.live = self.editing = self.drag = None
        self.guides = []
        self.hide()

    def refresh(self):
        w = self.part.window
        if getattr(self.view, "sim_scene", None):
            self.hide()
            return
        if self.view._disposed:
            return
        active = self.part is w.manager.active
        if not active or w.state in ("Idle", "Measuring", "Dependencies", "Deleting"):
            self.revealed = None
        elif self.revealed is None:
            # Editing starts without saved labels. Explicit Show still works.
            self.revealed = set()
        records = self.part.history.document.measures
        if self.drag and (not active or self._record(self.drag[0]) is None):
            self.drag = None
        self.setVisible(bool(self.live or self.guides or any(self.shown(m) for m in records)))
        if self.isHidden():
            self.labels.clear()
        self.setGeometry(self.view.rect())
        self.update()

    def shown(self, measure):
        return not measure["hidden"] and (self.revealed is None or measure["id"] in self.revealed)

    def _record(self, mid):
        if mid == -1:
            return self.live
        return next((m for m in self.part.history.document.measures
                     if m["id"] == mid and not m["hidden"] and mid != self.editing), None)

    def _project(self, p):
        return QPointF(*self.view.qt_position(p))

    def _cross(self, painter, point, radius):
        painter.drawLine(point-QPointF(radius, 0), point+QPointF(radius, 0))
        painter.drawLine(point-QPointF(0, radius), point+QPointF(0, radius))
        painter.drawEllipse(point, radius*.58, radius*.58)

    def _distance(self, painter, r):
        a, b = map(self._project, r["points"])
        painter.drawLine(a, b)
        for p, q in ((a, b), (b, a)):
            length = math.hypot(q.x()-p.x(), q.y()-p.y())
            if length > 20:
                d = (q-p)/length
                t = QPointF(-d.y(), d.x())
                painter.drawPolyline(QPolygonF([p+d*8+t*3, p, p+d*8-t*3]))
            painter.drawEllipse(p, 2.4, 2.4)
        if "first" not in r or abs(r["angle"]) < 1e-5:
            return
        # Project an arc in the actual angle plane. Edge-on it becomes a line.
        u, v = np.asarray(r["first"]), np.asarray(r["second"])
        w = v-u*(v@u)
        if np.linalg.norm(w) < 1e-9:
            return
        w /= np.linalg.norm(w)
        o = self._project(r["anchor"])
        radius = self.view.camera.parallel_scale*68/max(1, self.height())
        du = self._project(r["anchor"]+radius*u)-o
        dv = self._project(r["anchor"]+radius*w)-o
        arc = [o+du*math.cos(t)+dv*math.sin(t) for t in np.linspace(0., math.radians(r["angle"]), 45)]
        painter.drawPolyline(QPolygonF([o]+arc+[o]))

    def paintEvent(self, event):
        if self.view._disposed or min(self.view.render_window.GetSize()) <= 0:
            return
        self.labels.clear()
        records = [m for m in self.part.history.document.measures
                   if m["id"] != self.editing and self.shown(m)]
        if self.live:
            records.append(self.live)
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            for color, path in self.guides:
                p.setPen(QPen(QColor(color), 2.2))
                if len(path) == 1:
                    self._cross(p, self._project(path[0]), 7)
                else:
                    p.drawPolyline(QPolygonF([self._project(q) for q in path]))
            for m in records:
                r = m["result"]
                origin = self._project(r["anchor"])
                offset = m["offset"]
                if self.drag and self.drag[0] == m["id"]:
                    offset = self.drag[3]
                center = origin+QPointF(38+offset[0], -34+offset[1])
                if m.get("error"):
                    ink = "#ff9089"
                elif m is self.live or self.part.selected_key == ("measure", m["id"]):
                    ink = "#ffbf59"
                else:
                    ink = "#80ede8" if not m.get("fixed") else "#d7deeb"
                p.setPen(QPen(QColor(ink), 1.6))
                if "distance" in r:
                    self._distance(p, r)
                elif "mass" in r:
                    self._cross(p, origin, 11)
                elif "center" in r and r["kind"] in ("circle", "arc"):
                    p.drawLine(self._project(r["center"]), origin)
                    self._cross(p, self._project(r["center"]), 5)
                else:
                    p.drawEllipse(origin, 3., 3.)
                text = summary(m)
                box = QRectF(0, 0, p.fontMetrics().horizontalAdvance(text)+16, p.fontMetrics().height()+8)
                box.moveCenter(center)
                if not any(offset) and not self.drag:
                    # Each move clears one label. Try below the anchor if
                    # moving up would put the text outside the viewport.
                    for direction in (-1, 1):
                        box.moveCenter(origin+QPointF(38, direction*34))
                        if 0 <= origin.x() <= self.width() and box.width() < self.width()-8:
                            box.moveLeft(max(4., min(box.left(), self.width()-box.width()-4)))
                        for _ in range(len(self.labels)):
                            if not any(rect.intersects(box) for rect in self.labels.values()):
                                break
                            box.translate(0, direction*(box.height()+4))
                        if box.top() >= 0:
                            break
                p.drawLine(origin, box.center())
                self.labels[m["id"]] = box
                p.setBrush(QColor(18, 39, 60, 245))
                p.drawRoundedRect(box, 4, 4)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QColor("#f8fbff"))
                p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize and obj is self.view:
            self.setGeometry(self.view.rect())
        if not self.isVisible() or self.part is not self.part.window.manager.active:
            return False
        w = self.part.window
        if obj is not self.view.interactor or w.state not in ("Idle", "Measuring") or w.busy:
            return False
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            if self.view.pointer.buttons or event.modifiers() & Qt.KeyboardModifier.AltModifier:
                return False
            for mid, box in reversed(self.labels.items()):
                if box.contains(event.position()) and (mid == -1 or w.can_switch()):
                    # A model update can precede the next queued paint event.
                    record = self._record(mid)
                    if record is None:
                        continue
                    origin = self._project(record["result"]["anchor"])
                    delta = box.center()-origin-QPointF(38, -34)
                    self.drag = [mid, event.position(), delta, record["offset"]]
                    w.preselection.clear()
                    return True
        if self.drag and kind == QEvent.Type.MouseMove:
            delta = self.drag[2]+event.position()-self.drag[1]
            self.drag[3] = [round(delta.x()), round(delta.y())]
            self.update()
            return True
        if self.drag and kind == QEvent.Type.MouseButtonRelease:
            mid, _, _, offset = self.drag
            self.drag = None
            if mid == -1 and self.live:
                self.live["offset"] = offset
            elif mid != -1 and offset != w.history.document.measure(mid)["offset"]:
                doc = w.history.draft()
                doc.measure(mid)["offset"] = offset
                w.history.commit(doc, w.history.snapshot)
                w.update_title()
                w._set_busy(False)
            self.update()
            return True
        return False
