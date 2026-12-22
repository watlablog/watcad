"""Screen-space handles for a successful construction preview."""

import math

import numpy as np
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from .construction import _Resolver, _sketch_curves
from .featureview import FeatureView, Hit, _guides, _rotate
from .sketchcanvas import SELECTED


def _handle(item, value, doc, snapshot):
    """Return the same world-space arrow representation as the solid sweep tools.

    A construction preview already shows the exact surface, so there is no
    need to draw extra rails or end contours over that surface.
    """
    p = item["params"]
    kind = item["kind"]
    sign = -1 if p.get("reverse") else 1
    resolver = _Resolver(snapshot["geometries"], snapshot)
    axis = None
    if kind == "Plane" and p.get("method", "offset") in ("angle", "offset"):
        frame = value["frame"]
        origin = np.asarray(frame["o"])
        normal = np.cross(frame["u"], frame["v"])
        if p.get("method") == "angle":
            _, direction = resolver.axis(p["axis"])
            angle = sign * p["angle"]
            axis = origin + np.outer([-15., 15.], direction)
            # Anchor the arc on the resulting plane. Its origin is the
            # evaluated hinge, including any projection onto the support.
            radial = np.cross(direction, normal) * 11
            arc = np.linspace(-math.radians(angle), 0., 40)
            path = _rotate((origin + radial)[None], origin, direction, arc[:, None])
            label = f"{p['angle']:g}°"
        else:
            path = np.array([origin - sign * normal * p["offset"], origin])
            label = f"{p['offset']:g} mm"
    elif kind == "Extrude":
        extent = sign * p["length"] * resolver.direction(p["direction"])
        points = np.asarray(value["mesh"]["points"])
        center = (points.max(axis=0) + points.min(axis=0)) / 2
        path = np.array([center - extent/2, center + extent/2])
        label = f"{p['length']:g} mm"
    elif kind == "Revolve":
        origin, direction = resolver.axis(p["axis"])
        angle = sign * p.get("angle", 360.)
        profile = p["profile"] if isinstance(p["profile"], list) else [p["profile"]]
        curves = []
        for ref in profile:
            if isinstance(ref, dict) and "sketch" in ref:
                sid = ref["sketch"]
                sketch = snapshot.get("resolved_sketches", {}).get(sid, doc.sketch(sid))
                inputs = {"sketches": {sid: sketch}, "frames": snapshot["frames"]}
                curves.extend(np.asarray(g["points"]) for g in _sketch_curves(inputs, ref))
            else:
                curves.append(np.asarray(resolver.curve(ref)["points"]))
        _, _, axis, path = _guides(curves, origin, direction * np.sign(angle), False, abs(angle))
        label = f"{p.get('angle', 360.):g}°"
    else:
        return None, ""
    return ([], [], axis, path), label


class GeometryGuides(FeatureView):
    """Share projection, axis painting and dimension collision handling with Pad."""

    def refresh(self, doc=None, snapshot=None, ids=()):
        self.timer.stop()
        self.clear_hover()
        self.hide()
        self.axes = {}
        self.arrow = self.guides = self.point = self.camera_key = self.dimension_box = None
        self.dimension_text = ""
        if not ids or ids[0] not in self.view.geometry_layer.actors:
            return
        identifier = ids[0]
        value = snapshot["geometries"][identifier]
        if value["kind"] == "Point":
            self.point = np.asarray(value["point"])
        else:
            try:
                self.guides, self.dimension_text = _handle(doc.geometry(identifier), value, doc, snapshot)
            except (KeyError, IndexError, ValueError, StopIteration):
                # The input reference may have disappeared from the *final*
                # solid after the step being edited. Never guess a replacement.
                return
            if not self.guides:
                return
        self._track_camera()
        self.show()
        self.timer.start(16)

    def _track_camera(self):
        previous = self.camera_key
        super()._track_camera()
        if self.camera_key == previous or self.arrow is None or len(self.arrow) <= 2:
            return
        # Maintain reachability for short arcs and keep the arrow in frame
        # when zooming in. Scale the whole curve to preserve the tangent.
        length = np.linalg.norm(np.diff(self.arrow, axis=0), axis=1).sum()
        if length > .2:
            self.arrow = self.arrow[0] + (self.arrow-self.arrow[0]) * (np.clip(length, 32., 100.)/length)

    def _near_tip(self, x, y):
        if (self.isHidden() or self.arrow is None or self.owner.busy or self.view.navigating
                or self.owner.panel is not self.panel):
            return False
        self._track_camera()
        return math.dist((x, y), self.arrow[-1]) <= 12

    def click(self, x, y):
        if not self._near_tip(x, y):
            return False
        self.clear_hover()
        self.panel.fields["reverse"].toggle()
        return True

    def eventFilter(self, obj, event):
        if self.isHidden():
            return False
        kind = event.type()
        if obj is self.view and kind == QEvent.Type.MouseMove and not event.buttons():
            if self._near_tip(event.position().x(), event.position().y()):
                if not self.hovered:
                    self.owner.preselection.clear()
                    self.hovered = Hit({"kind": "reverse"}, [])
                    self.view.set_tool_cursor(Qt.CursorShape.PointingHandCursor)
                    self.owner.hint(self, "Click the arrow to reverse direction.")
                    self.update()
                return True
            if self.hovered:
                self.clear_hover()
        elif self.hovered and kind in (QEvent.Type.Leave, QEvent.Type.Wheel, QEvent.Type.MouseButtonPress,
                                        QEvent.Type.FocusOut, QEvent.Type.WindowDeactivate):
            self.clear_hover()
        elif kind in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.Hide):
            self.update()
        return False

    def paintEvent(self, event):
        if self.camera_key is None:
            return
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self.point is not None:
                center = self.project(self.point)
                for color, width in (("#18304c", 4), (SELECTED, 2)):
                    painter.setPen(QPen(QColor(color), width))
                    for delta in (np.array([1, 0]), np.array([0, 1])):
                        painter.drawLine(QPointF(*(center - 11*delta)), QPointF(*(center + 11*delta)))
                return
            if self.guides and self.arrow is not None:
                axis = self.guides[2]
                if axis is not None:
                    self._path(painter, self.project(axis), SELECTED, 1.8, Qt.PenStyle.DashDotLine)
                self._draw_arrow(painter)
                self._draw_dimension(painter)
