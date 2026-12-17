"""Transient Part Design references and sweep guides in a parallel 3D view."""

from dataclasses import dataclass
import math

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .cadview import PLANES, to_world
from .document import outline
from .references import reference_name, through_distance
from .sketch import materialize
from .sketchcanvas import HOVER, SELECTED


COLORS = {"X": "#ff7266", "Y": "#69df8e", "Z": "#74b7ff"}
UNAVAILABLE = "#a8b2bf"
DASH = Qt.PenStyle.DashLine


@dataclass
class Hit:
    ref: dict | None
    paths: list
    error: str = ""
    surface: bool = False


def _datum(plane):
    corners = [[-12, -12], [12, -12], [12, 12], [-12, 12], [-12, -12]]
    return to_world(PLANES[plane], corners)


def _distance(cursor, a, b):
    delta = b-a
    t = max(0., min(1., float((cursor-a) @ delta) / max(1e-12, float(delta @ delta))))
    return math.dist(cursor, a+t*delta), t


def _rotate(points, origin, axis, angles):
    """Rotate a batch of world points, including axes outside the sketch plane."""
    relative = points-origin
    parallel = np.outer(relative @ axis, axis)
    radial = relative-parallel
    return origin + parallel + np.cos(angles)*radial + np.sin(angles)*np.cross(axis, radial)


def _guides(profile, origin, direction, linear, extent):
    """End contours, selected generators, rotation axis, and an oriented arrow."""
    points = np.vstack(profile)
    # Include both ends of independently drawn lines. Duplicate seam points
    # on closed curves would bias the arrow and overdraw the same guide.
    anchors = np.unique(np.vstack([curve[::max(1, (len(curve)-1)//8)] for curve in profile]).round(10), axis=0)
    if linear:
        end = direction * extent
        center = anchors.mean(axis=0)
        return ([curve+end for curve in profile], [np.array([p, p+end]) for p in anchors],
                None, np.array([center, center+end]))

    axial = (points-origin) @ direction
    margin = max(2., np.ptp(axial)*.14)
    axis = origin + np.outer([min(axial)-margin, max(axial)+margin], direction)
    angle = math.radians(extent)
    ends = [_rotate(curve, origin, direction, angle) for curve in profile]
    radii = np.linalg.norm(np.cross(direction, points-origin), axis=1)
    outer = int(radii.argmax())
    angles = np.linspace(0, angle, max(4, math.ceil(extent/4)+1))[:, None]
    arcs = [_rotate(p[None, :], origin, direction, angles) for p in anchors[::max(1, len(anchors)//32)]]
    heads = np.linspace(0, min(angle, math.pi/3), 18)[:, None]
    return ends, arcs, axis, _rotate(points[outer:outer+1], origin, direction, heads)


class FeatureView(QWidget):
    """A click-through layer. CADViewport dispatches clicks after drag detection."""

    def __init__(self, window):
        super().__init__(window.viewport)
        self.owner, self.view = window, window.viewport
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.view.installEventFilter(self)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._track_camera)
        self.hovered = None
        self.message = None
        self.refresh()

    def closeEvent(self, event):
        self.timer.stop()
        self.view.removeEventFilter(self)
        self._message(None)
        super().closeEvent(event)

    def refresh(self):
        self._message(None)
        self.hovered = self.guides = self.arrow = self.reference = None
        self.axes, self.lines, self.profile = {}, [], []
        self.selected_path = self.selected_face = None
        win = self.owner
        panel = win.panel
        self.selecting = bool(panel and panel.target in ("axis", "direction"))
        self.timer.stop()
        if not panel or win.preview_active:
            self.hide()
            return

        self.reference = panel.reference()
        sid = panel.sketch.currentData()
        snapshot = win.reference_snapshot or win.visible_snapshot
        self.snapshot = snapshot
        frames = snapshot["frames"]
        selected = self.reference or {}
        if selected.get("kind") == "edge":
            self.selected_path = next((np.asarray(edge["points"]) for edge in snapshot.get("edge_refs", ())
                                       if edge and selected["faces"] == edge["faces"]), None)
        elif selected.get("kind") == "plane":
            self.selected_path = _datum(selected["plane"])
        elif selected.get("kind") == "face" and snapshot is win.visible_snapshot and self.view.data:
            matches = [f["index"] for f in snapshot["faces"] if f["feature"] == selected["feature"]
                       and f["role"] == selected["role"] and f["planar"]]
            if len(matches) == 1:
                self.selected_face = self._face_points(matches[0])
        for sketch in win.history.document.sketches:
            key = sketch["id"]
            if key not in frames:
                continue
            shown = key == sid or win.sketch_display.visible.get(key)
            if key != sid and not (self.selecting and shown) and key != selected.get("sketch_id"):
                continue
            entities = materialize(sketch) if sketch.get("version") == 2 else sketch["entities"]
            for entity in entities:
                if entity["kind"] == "point":
                    continue
                curve = to_world(frames[key], outline(entity))
                if key == sid and not entity.get("construction"):
                    self.profile.append(curve)
                if entity["kind"] == "line":
                    ref = {"kind": "line", "sketch_id": key, "entity_id": entity["id"]}
                    if ref == self.reference:
                        self.selected_path = curve
                    if self.selecting and shown:
                        self.lines.append((ref, curve, entity.get("construction", False)))

        if self.selecting:
            for name in COLORS:
                ref = {"kind": "global", "axis": name}
                self.axes[name] = Hit(ref, [], win.reference_error(ref))
        geometry = win.feature_geometry() if self.profile else None
        if geometry is not None:
            linear = panel.feature["kind"] in ("Pad", "Pocket")
            extent = panel.length.value() if linear else panel.angle.value()
            if panel.feature["kind"] == "Pocket" and panel.through_all.isChecked() and snapshot["metrics"]:
                extent = through_distance(snapshot["metrics"]["bounds"], frames[sid], geometry[1])
            self.guides = _guides(self.profile, *geometry, linear, extent)
        if not self.selecting and self.guides is None:
            self.hide()
            return
        self.setGeometry(self.view.rect())
        self.camera_key = None
        self.show()
        self._track_camera()
        self.timer.start(16)

    def _track_camera(self):
        view = self.view
        key = view.camera.GetMTime(), view.width(), view.height()
        if key == self.camera_key or min(view.render_window.GetSize()) <= 0:
            return
        self.camera_key = key
        self.setGeometry(view.rect())
        self.hovered = None
        self._message(None)
        # Orthographic projection is affine. Sample the basis once per camera
        # change, so drawing a circle does not make a VTK call per vertex.
        self.zero = np.array(view.qt_position([0, 0, 0]))
        self.basis = np.array([view.qt_position(a) for a in np.eye(3)]) - self.zero
        self.mm_per_pixel = 2*view.camera.parallel_scale/max(1, view.height())
        labels = []
        for hit, vector in zip(self.axes.values(), self.basis):
            delta = vector*self.mm_per_pixel*88
            end = self.zero + delta
            # Use an offset leader when looking down an axis. Where two
            # positive axes project to the same ray, stagger the labels.
            if math.dist(end, self.zero) < 22:
                end = self.zero + np.array([-25., 25.])
            elif any(math.dist(end, p) < 24 for p in labels):
                end += delta * 26/np.linalg.norm(delta)
            labels.append(end)
            hit.paths = [np.array([self.zero, end])]
        if self.guides:
            self.arrow = self.project(self.guides[3])
            if len(self.arrow) == 2:
                vector = self.arrow[1]-self.arrow[0]
                length = np.linalg.norm(vector)
                if length > .2:
                    # Keep the handle reachable even for very short or long
                    # pads. The dashed contour always shows the true depth.
                    self.arrow[1] = self.arrow[0]+vector*np.clip(length, 32, 80)/length
        self.update()

    def project(self, xyz):
        return self.zero + xyz @ self.basis

    def _message(self, text):
        bar = self.owner.statusBar()
        if text:
            if self.message != text:
                if not self.message or self.message != bar.currentMessage():
                    self.previous = bar.currentMessage()
                bar.showMessage(text)
        elif self.message and bar.currentMessage() == self.message:
            bar.showMessage(self.previous)
        self.message = text

    def _line_hit(self, cursor):
        best = None
        limit = 7.
        for ref, points, _ in self.lines:
            a, b = self.project(points)
            distance, t = _distance(cursor, a, b)
            if distance >= limit:
                continue
            p = points[0]+(points[1]-points[0])*t
            surface = self.view.pick_surface(*self.project(p))
            if surface and (p-surface[1]) @ self.view.camera.direction > .05:
                continue
            best = Hit(ref, [np.array([a, b])])
            limit = distance
        return best

    def _hit(self, x, y):
        cursor = np.array([x, y])
        if self.axes:
            # Give a label precedence over another overlapping axis shaft.
            for axis in self.axes.values():
                if math.dist(cursor, axis.paths[0][-1]) <= 11:
                    return axis
            closest = min(self.axes.values(), key=lambda a: _distance(cursor, *a.paths[0])[0])
            if math.dist(cursor, self.zero) > 9 and _distance(cursor, *closest.paths[0])[0] <= 9:
                return closest
        if self.arrow is not None and math.dist(cursor, self.arrow[-1]) <= 12:
            return Hit({"kind": "reverse"}, [])
        if not self.selecting:
            return None
        hit = self._line_hit(cursor)
        if hit is None:
            hit = self._model_hit(x, y)
        if hit and hit.ref:
            hit.error = self.owner.reference_error(hit.ref)
        return hit

    def _face_points(self, index):
        data = self.view.data
        return data.points[data.triangles[data.face_ids == index]]

    def _model_hit(self, x, y):
        view = self.view
        if self.snapshot is not self.owner.visible_snapshot:
            return None
        edge = view.pick(x, y, "edge")
        if edge is not None:
            path = self.project(view.data.edges[edge.index])
            metadata = self.snapshot["edge_refs"][edge.index]
            if metadata:
                return Hit({"kind": "edge", "faces": metadata["faces"]}, [path])
            return Hit(None, [path], "Select a straight edge with two uniquely identified adjacent faces.")
        if self.owner.panel.target != "direction":
            return None
        plane = view.pick_datum(x, y)
        if plane:
            return Hit({"kind": "plane", "plane": plane}, [self.project(_datum(plane))])
        face = view.pick(x, y, "face")
        if face is None:
            return None
        meta = self.snapshot["faces"][face.index]
        paths = self.project(self._face_points(face.index))
        if not meta["planar"]:
            return Hit(None, paths, "Select a planar face to use its normal.", surface=True)
        ref = {"kind": "face", "feature": meta["feature"], "role": meta["role"]}
        return Hit(ref, paths, surface=True)

    def click(self, x, y):
        if self.owner.busy:
            return True
        if self.isHidden():
            return False
        self._track_camera()
        hit = self._hit(x, y)
        if hit and hit.ref:
            if hit.ref["kind"] == "reverse":
                self.owner.panel.reverse.toggle()
            else:
                self.owner.choose_reference(hit.ref)
            return True
        if self.selecting:
            self._message(hit.error if hit else "Select a highlighted direction or axis.")
            return True
        return False

    def eventFilter(self, obj, event):
        if obj is self.view and not self.isHidden() and not self.owner.busy:
            kind = event.type()
            if kind == QEvent.Type.MouseMove and not event.buttons():
                self._track_camera()
                hit = self._hit(event.position().x(), event.position().y())
                self.hovered = hit
                text = None
                if hit:
                    if hit.error:
                        text = hit.error
                    elif hit.ref["kind"] == "reverse":
                        text = "Click the arrow to reverse direction."
                    else:
                        text = reference_name(self.owner.history.document, hit.ref) + " — Click to select."
                self._message(text)
                self.update()
            elif kind in (QEvent.Type.MouseButtonPress, QEvent.Type.Leave, QEvent.Type.Wheel):
                self.hovered = None
                self._message(None)
                self.update()
        return False

    @staticmethod
    def _path(painter, points, color, width=1.7, style=Qt.PenStyle.SolidLine):
        painter.setPen(QPen(QColor(color), width, style))
        painter.drawPolyline(QPolygonF([QPointF(*p) for p in points]))

    @staticmethod
    def _shade(painter, triangles, color, alpha):
        painter.save()
        shade = QColor(color)
        shade.setAlpha(alpha)
        painter.setBrush(shade)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for triangle in triangles:
            painter.drawPolygon(QPolygonF([QPointF(*p) for p in triangle]))
        painter.restore()

    def _draw_axes(self, painter):
        for name, hit in self.axes.items():
            color = UNAVAILABLE if hit.error else COLORS[name]
            if self.reference == hit.ref:
                color = SELECTED
            if self.hovered is hit:
                color = UNAVAILABLE if hit.error else HOVER
            path = hit.paths[0]
            self._path(painter, path, color, 3 if self.hovered is hit else 2)
            x, y = path[-1]
            box = QRectF(x-10, y-10, 20, 20)
            painter.setBrush(QColor("#192f47"))
            painter.drawEllipse(box)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, name)

    def _draw_arrow(self, painter):
        color = HOVER if self.hovered and self.hovered.ref == {"kind": "reverse"} else SELECTED
        tip = self.arrow[-1]
        delta = tip - self.arrow[-2]
        length = np.linalg.norm(delta)
        if length < .2:
            # A direction parallel to the line of sight has no projected
            # arrowhead. A dot means toward the viewer, a cross means away.
            painter.setPen(QPen(QColor(color), 2.3))
            painter.setBrush(QColor("#18304c"))
            painter.drawEllipse(QPointF(*tip), 9, 9)
            if np.dot(self.guides[3][-1]-self.guides[3][-2], self.view.camera.direction) > 0:
                for i in (-1, 1):
                    offset = np.array([4, 4*i])
                    painter.drawLine(QPointF(*(tip-offset)), QPointF(*(tip+offset)))
            else:
                painter.setBrush(QColor(color))
                painter.drawEllipse(QPointF(*tip), 3, 3)
        else:
            self._path(painter, self.arrow, color, 2.4)
            u = delta/length
            n = np.array([-u[1], u[0]])
            base = tip-13*u
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            painter.drawPolygon(QPolygonF([QPointF(*p) for p in (tip+3*u, base+6*n, base-6*n)]))
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def paintEvent(self, event):
        if self.camera_key is None:
            return
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self.selected_face is not None:
                self._shade(painter, self.project(self.selected_face), SELECTED, 60)
            for curve in self.profile:
                self._path(painter, self.project(curve), SELECTED)
            if self.selected_path is not None:
                self._path(painter, self.project(self.selected_path), SELECTED, 3.2)
            for ref, line, construction in self.lines:
                if construction and ref != self.reference:
                    self._path(painter, self.project(line), "#aad8f1", 1.5, Qt.PenStyle.DashDotLine)
            if self.guides:
                ends, rails, axis, _ = self.guides
                if axis is not None:
                    self._path(painter, self.project(axis), SELECTED, 2.2, Qt.PenStyle.DashDotLine)
                for curve in ends:
                    self._path(painter, self.project(curve), SELECTED, 1.5, DASH)
                for rail in rails:
                    self._path(painter, self.project(rail), SELECTED, 1., Qt.PenStyle.DotLine)
                self._draw_arrow(painter)
            hit = self.hovered
            if hit is not None:
                color = UNAVAILABLE if hit.error else HOVER
                if hit.surface:
                    self._shade(painter, hit.paths, color, 95)
                elif hit.ref not in (a.ref for a in self.axes.values()):
                    for path in hit.paths:
                        self._path(painter, path, color, 3.5)
            self._draw_axes(painter)
