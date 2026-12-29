"""Transient, world-space section plane for the Simulation viewport."""
from math import cos, sin
import numpy as np
from PySide6.QtCore import QEvent, QPointF, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QSlider, QVBoxLayout, QWidget,
)

from ..chrome import single_activation
from .scene_controls import _button


_NORMALS = {"XY": (0., 0., 1.), "YZ": (1., 0., 0.), "ZX": (0., 1., 0.)}


class _Panel(QFrame):
    def __init__(self, section):
        super().__init__(section.view)
        self.setObjectName("section")
        self.setStyleSheet("""
            QFrame#section { background: #203246; border: 1px solid #7990a6; }
            QLabel { color: #f2f7fc; font-size: 12px; }
            QToolButton { background: #394f65; color: white; padding: 4px; border-radius: 3px; }
            QToolButton:checked { background: #ffad37; color: #162336; }
            QToolButton:disabled { color: #97a4b0; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 7)
        layout.setSpacing(4)
        header = QHBoxLayout()
        header.addWidget(QLabel("<b>Section View</b>"), 1)
        dismiss = _button(header, "×", section.close)
        dismiss.setToolTip("Close Section View")
        dismiss.setFixedWidth(22)
        layout.addLayout(header)
        row = QHBoxLayout()
        self.presets = {key: _button(row, key, lambda _, p=key: section.reset(p), True)
                        for key in _NORMALS}
        self.face = _button(row, "Face", section.pick_face, True)
        single_activation(self.face)
        self.face.setToolTip("Select a planar face")
        layout.addLayout(row)
        self.prompt = QLabel("Select a planar face in Setup.")
        self.prompt.hide()
        layout.addWidget(self.prompt)
        self.adjust = QWidget()
        layout.addWidget(self.adjust)
        controls = QVBoxLayout(self.adjust)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(3)
        row = QHBoxLayout()
        row.addWidget(QLabel("Offset"))
        self.offset = QDoubleSpinBox()
        self.offset.setAccessibleName("Section offset")
        self.offset.setDecimals(5)
        self.offset.setSuffix(" mm")
        self.offset.setKeyboardTracking(False)
        self.offset.valueChanged.connect(section.translate)
        row.addWidget(self.offset, 1)
        controls.addLayout(row)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName("Section offset")
        self.slider.setRange(0, 1000)
        self.slider.valueChanged.connect(lambda t: section.translate(
            section.low + t * section.span / 1000, dragging=self.slider.isSliderDown()))
        self.slider.sliderReleased.connect(section.flush)
        controls.addWidget(self.slider)
        row = QHBoxLayout()
        self.reverse = _button(row, "Reverse", section.reverse)
        _button(row, "Reset", lambda: section.reset())
        controls.addLayout(row)
        self.hide()


class SectionController(QWidget):
    """Mouse-transparent overlay. Only the handles and face picking intercept clicks."""
    changed = Signal(bool)

    def __init__(self, scene):
        super().__init__(scene.view)
        self.scene, self.view = scene, scene.view
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.active = False
        self.drag = self.restore = None
        self._frame = QTimer(self, singleShot=True, interval=34, timerType=Qt.TimerType.PreciseTimer)
        self._frame.timeout.connect(self._sync)
        self.panel = _Panel(self)
        self.hide()
        self.view.interactor.installEventFilter(self)
        self._observer = self.view.camera.AddObserver("ModifiedEvent", self._camera_changed)

    def _camera_changed(self, *_):
        if self.active:
            self.update()

    def dispose(self):
        self._frame.stop()
        self.view.camera.RemoveObserver(self._observer)
        self.view.interactor.removeEventFilter(self)
        self.active = False
        self.panel.hide()
        self.panel.deleteLater()
        self.hide()
        self.deleteLater()

    def set_busy(self, value):
        self.panel.setEnabled(not value)
        if value:
            self.drag = None
            self.flush()
            if self.restore is not None:
                self._restore()
                self._sync()
        self.update()

    def place(self):
        if not self.active:
            return
        self.setGeometry(self.view.rect())
        c, p = self.scene.controls, self.panel
        height = p.sizeHint().height()
        width = c.width()
        bottom = int(self.height() * .87) if self.scene.mode == "results" else self.height() - 12
        top = c.geometry().bottom() + 8
        left = c.geometry().right() - width + 1
        if top + height > bottom:
            width = min(260, width)
            left = max(0, c.x() - width - 8)
            top = max(0, min(158, bottom - height))
        p.setGeometry(left, top, width, height)
        self.raise_()
        c.raise_()
        p.raise_()

    def toggle(self):
        if self.active:
            self.close()
            return
        if self.scene.mode == "results" and self.scene.plot:
            points = self.scene.plot.xyz
        elif self.scene.current_mesh is not None:
            points = self.scene.current_mesh["points"]
        elif self.scene.data is not None:
            points = self.scene.data.points
        else:
            return
        self.bounds = np.array([points.min(axis=0), points.max(axis=0)])
        self.active = True
        self.panel.face.setEnabled(self.scene.doc.part is not None)
        self.reset()
        self.show()
        self.panel.show()
        self.scene.controls.place()
        self.changed.emit(True)

    def close(self):
        if self.active:
            self._frame.stop()
            self.drag = None
            self.active = False
            self.hide()
            self.panel.hide()
            self.scene.set_plane(None)
            self._restore()
            self.scene.controls.place()
            self.changed.emit(False)

    def reset(self, preset="YZ"):
        self._restore()
        self._orient(preset, self.bounds.mean(axis=0), _NORMALS[preset])

    def _orient(self, preset, center, normal):
        self.preset = preset
        self.base = np.asarray(center, float)
        self.normal = np.asarray(normal, float) / np.linalg.norm(normal)
        direction = np.eye(3)[np.argmin(abs(self.normal))]
        self.u = np.cross(self.normal, direction)
        self.u /= np.linalg.norm(self.u)
        self.v = np.cross(self.normal, self.u)
        self.translate(0.)

    def flush(self):
        if self._frame.isActive():
            self._sync()

    def _sync(self, *, dragging=False):
        if not self.active or self.restore is not None:
            return
        # Rebuild the cut at most once per frame using the latest pose. Avoid
        # restarting the timer on moves, so even a continuous drag is rendered.
        if dragging:
            if not self._frame.isActive():
                self._frame.start()
            return
        self._frame.stop()
        panel = self.panel
        for key, button in panel.presets.items():
            button.setChecked(key == self.preset)
        panel.face.setChecked(self.preset == "Face" or self.restore is not None)
        # Project the complete model bounds along the current normal.
        extent = .5 * np.ptp(self.bounds, axis=0) @ abs(self.normal)
        middle = (self.bounds.mean(axis=0) - self.base) @ self.normal
        self.low, self.span = middle - extent, 2. * extent
        with QSignalBlocker(panel.offset), QSignalBlocker(panel.slider):
            distance = np.linalg.norm(np.ptp(self.bounds, axis=0))
            panel.offset.setRange(-2 * distance, 2 * distance)
            panel.offset.setValue(self.offset)
            panel.slider.setValue(round(1000 * (self.offset - self.low) / max(self.span, 1e-10)))
        self.scene.set_plane((self.origin.copy(), self.normal.copy()))
        self.update()

    def translate(self, offset, *, dragging=False):
        self.offset = float(offset)
        self.origin = self.base + self.offset * self.normal
        self._sync(dragging=dragging)

    def reverse(self):
        self.normal = -self.normal
        self.offset = -self.offset
        self._sync()

    def pick_face(self):
        if self.restore is not None:
            self._restore()
            self._sync()
            return
        scene = self.scene
        self._frame.stop()
        self.restore = scene.mode, scene.results, scene.result_index
        scene.set_plane(None)
        if scene.mode != "setup":
            scene.switch("setup")
            # Face picking is temporary, including if the user saves mid-pick.
            scene.doc.view["mode"] = self.restore[0]
        self.panel.face.setChecked(True)
        self.panel.adjust.hide()
        self.panel.prompt.show()
        scene.controls.setEnabled(False)
        self.hide()
        scene.controls.place()

    def _restore(self):
        if self.restore is None:
            return
        mode, results, index = self.restore
        self.restore = None
        scene = self.scene
        self.panel.prompt.hide()
        self.panel.adjust.show()
        scene.controls.setEnabled(not scene.busy)
        if mode == "results":
            scene._results(results)
            if index:
                scene.choose(index)
        elif mode == "mesh":
            scene.switch("mesh")
        self.setVisible(self.active)
        scene.controls.place()

    def _select_face(self, pos):
        index = self.scene._pick(pos.x(), pos.y())
        face = next((f for f in self.scene.doc.part.faces if f.index == index), None)
        if face is None or face.kind != "plane" or face.normal is None:
            return
        self._restore()
        self._orient("Face", face.center_mm, face.normal)

    def _handles(self):
        # Orthographic projection. Keep the handles at a usable size as the
        # camera zooms, and derive drag sensitivity from the projected axes.
        scale = self.height() / (2. * self.view.camera.parallel_scale)
        center = np.asarray(self.view.qt_position(self.origin))
        axes = (self.view.qt_positions(self.origin + np.array([self.normal, self.u, self.v])) - center) / scale
        n, u, v = axes
        # For a face-on view use a vertical drag to adjust depth.
        arrow = n / np.linalg.norm(n) if np.linalg.norm(n) > .1 else np.array([0., -1.])
        move = arrow / (scale * max(.3, abs(n @ arrow))) if np.linalg.norm(n) > .1 else arrow / scale
        yield "move", np.linspace(center, center + 86 * arrow, 44), move
        for name, tangent, radius in (("u", u, 44), ("v", v, 64)):
            # Prefer the part of each 3D ring with the greatest projected
            # tangent. This leaves a draggable arc even in a principal view.
            start = np.pi / 2 if np.linalg.norm(tangent) < .5 else 0.
            theta = np.linspace(-.92, .92, 49)[:, None] + start
            track = center + radius * (np.cos(theta) * n + np.sin(theta) * tangent)
            velocity = radius * (-np.sin(theta) * n + np.cos(theta) * tangent)
            yield name, track, velocity / np.maximum(24.**2, (velocity**2).sum(axis=1, keepdims=True))

    def paintEvent(self, event):
        if self.scene.busy or self.view._disposed or not min(self.view.render_window.GetSize()):
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        handles = list(self._handles())
        center = handles[0][1][0]
        # Make a dashed frame just outside the projected model on the cut plane.
        corners = np.array(np.meshgrid(*self.bounds.T)).reshape(3, -1).T
        axes = np.array([self.u, self.v])
        uv = (corners - self.origin) @ axes.T
        low, high = uv.min(axis=0), uv.max(axis=0)
        pad = .12 * (high - low)
        uv = np.where([[0, 0], [1, 0], [1, 1], [0, 1]], high+pad, low-pad)
        frame = self.view.qt_positions(self.origin + uv @ axes)
        painter.setPen(QPen(QColor("#b7e8fc"), 1.2, Qt.PenStyle.DashLine))
        painter.drawPolygon(QPolygonF([QPointF(*p) for p in frame]))
        for (name, track, _), color in zip(handles, ("#ffb744", "#52ead9", "#91c8ff")):
            path = QPolygonF([QPointF(*p) for p in track])
            width = 4 if self.drag and self.drag[0] == name else 2.5
            painter.setPen(QPen(QColor("#1c3446"), width + 2))
            painter.drawPolyline(path)
            painter.setPen(QPen(QColor(color), width))
            painter.drawPolyline(path)
            painter.setPen(QPen(QColor("#1c3446"), 1.3))
            painter.setBrush(QColor(color))
            if name == "move":
                direction = (track[-1] - center) / 86
                side = 6 * np.array([-direction[1], direction[0]])
                base = track[-1] - 14 * direction
                painter.drawPolygon(QPolygonF([QPointF(*track[-1]), QPointF(*(base+side)), QPointF(*(base-side))]))
                painter.drawEllipse(QPointF(*center), 4., 4.)
            else:
                for point in (path.first(), path.last()):
                    painter.drawEllipse(point, 4., 4.)
        painter.end()

    def _press(self, pos):
        candidates = []
        for name, track, rate in self._handles():
            distance = np.linalg.norm(track - pos, axis=1)
            i = distance.argmin()
            if distance[i] <= 8:
                candidates.append((distance[i], name, rate if name == "move" else rate[i]))
        if candidates:
            _, name, rate = min(candidates, key=lambda item: item[0])
            tangent = None if name == "move" else getattr(self, name)
            self.drag = name, pos, rate, self.offset, self.normal, tangent, self.preset
            self.view.interactor.setFocus()
            self.update()
            return True
        return False

    def _move(self, pos, *, dragging=False):
        name, start, rate, offset, normal, tangent, preset = self.drag
        delta = (pos - start) @ rate
        if name == "move":
            value = np.clip(offset + delta, min(self.low, offset), max(self.low + self.span, offset))
            self.translate(value, dragging=dragging)
        else:
            self.preset = None if delta else preset
            # Rotate about the current point on the section, never the world origin.
            self.normal = cos(delta) * normal + sin(delta) * tangent
            setattr(self, name, cos(delta) * tangent - sin(delta) * normal)
            self.base = self.origin - self.offset * self.normal
            self._sync(dragging=dragging)

    def eventFilter(self, obj, event):
        if not self.active or self.scene.busy:
            return False
        kind = event.type()
        if kind == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.close()
            return True
        if kind in (QEvent.Type.WindowDeactivate, QEvent.Type.Hide, QEvent.Type.UngrabMouse):
            self.drag = None
            self.flush()
        if self.drag:
            if kind in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease):
                self._move(np.array(event.position().toTuple()), dragging=kind == QEvent.Type.MouseMove)
                if kind == QEvent.Type.MouseButtonRelease:
                    self.drag = None
                    self.update()
                return True
            return kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick, QEvent.Type.Wheel)
        pointer = self.view.pointer
        if self.restore is not None:
            if (kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton
                    and pointer.buttons == {"left"} and not pointer.had_chord and not pointer.dragged):
                self.view.cancel_navigation()
                self._select_face(event.position())
                return True
            return False
        if (kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton
                and not pointer.buttons and not event.modifiers()):
            return self._press(np.array(event.position().toTuple()))
        return False
