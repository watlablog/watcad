"""Transient, projected angular dimensions for Circular Pattern."""

import math

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPen, QPolygonF
from PySide6.QtWidgets import QLineEdit, QMenu

from .sketchcanvas import FIXED, HOVER, NORMAL, SELECTED, draw_text


def _arrow(painter, start, toward):
    dx, dy = toward - start
    length = math.hypot(dx, dy)
    if length > .15:
        tip = QPointF(*start)
        base = tip + QPointF(dx, dy) * (7 / length)
        side = QPointF(-dy, dx) * (2.6 / length)
        painter.drawPolygon(QPolygonF([tip, base + side, base - side]))


class PitchDimensions(QObject):
    """Handle just the dimension labels before normal face/axis picking, including in Preview."""

    def __init__(self, guides, window):
        super().__init__(guides)
        self.guides, self.window = guides, window
        self.view, self.panel = guides.view, window.panel
        self.editor = QLineEdit(self.view)
        self.editor.setAccessibleName("Angular spacing in degrees")
        self.editor.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.editor.setFixedWidth(112)
        self.editor.installEventFilter(self)
        self.view.installEventFilter(self)
        self.hovered = self.pressed = self.editing = None
        self.clear()

    def clear(self):
        self._cancel_edit()
        self._hover(None)
        self.gaps = ()
        self.labels = {}

    def close(self):
        self.view.removeEventFilter(self)
        self.editor.deleteLater()

    def configure(self, center, radial, axis, extent, gaps):
        self.center = center
        self.extent = extent / max(1e-8, np.linalg.norm(radial))
        tangent = np.cross(axis, radial)
        self.frame = np.array([radial, -tangent if self.panel.feature["reverse"] else tangent])
        self.gaps = gaps
        self.selected = self.panel.interval.currentIndex()
        self.angles = np.radians(np.cumsum([0., *gaps]))

    def select(self, index):
        self._cancel_edit()
        self.selected = index
        self.guides.update()

    def _hover(self, index):
        if index == self.hovered:
            return
        self.hovered = index
        if index is not None:
            self.window.preselection.clear()
        self.view.set_tool_cursor(None if index is None else Qt.CursorShape.PointingHandCursor)
        self.guides.update()

    def _cancel_edit(self):
        if self.editing is not None:
            self.window.hint(self, None)
        self.editing = None
        self.editor.hide()

    def edit(self, index):
        if not self.gaps or self.window.busy:
            return
        self.panel.interval.setCurrentIndex(index)
        self.editing = index
        self.editor.setText(f"{self.gaps[index]:.12g}")
        self.editor.setStyleSheet("")
        self._place_editor()
        self.editor.show()
        self.editor.raise_()
        self.window.activateWindow()
        self.editor.setFocus()
        self.editor.selectAll()
        self.guides.update()

    def _place_editor(self):
        anchor = self.labels.get(self.editing, QRectF(self.view.rect())).center()
        rect = self.editor.rect()
        rect.moveCenter(anchor.toPoint())
        rect.moveLeft(max(2, min(rect.left(), self.view.width() - rect.width() - 2)))
        self.editor.move(rect.topLeft())

    def _apply(self):
        try:
            value = float(self.editor.text().strip().removesuffix("°"))
        except ValueError:
            value = math.nan
        try:
            self.panel.set_pitch(self.editing, value)
        except ValueError as error:
            self.editor.setStyleSheet("QLineEdit {border: 2px solid #c24830;}")
            self.editor.selectAll()
            self.window.hint(self, str(error))
            return
        self.view.setFocus()

    def eventFilter(self, obj, event):
        kind = event.type()
        if obj is self.editor:
            if kind == QEvent.Type.FocusOut and self.editing is not None:
                self._cancel_edit()
            if kind in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress) and event.key() in (
                    Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter):
                event.accept()
                if kind == QEvent.Type.KeyPress:
                    if event.key() == Qt.Key.Key_Escape:
                        self._cancel_edit()
                        self.view.setFocus()
                        self.window._prompt()
                    else:
                        self._apply()
                return True
            return False
        if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            self.pressed = None
        if kind == QEvent.Type.MouseButtonRelease and self.pressed == event.button():
            self.pressed = None
            return True
        if not self.gaps or self.window.busy:
            return False
        if kind in (QEvent.Type.Leave, QEvent.Type.Wheel, QEvent.Type.FocusOut):
            self._hover(None)
        if kind not in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseMove):
            return False
        if self.view.pointer.buttons or event.modifiers() & Qt.KeyboardModifier.AltModifier:
            self._hover(None)
            return False
        index = next((i for i, rect in self.labels.items() if rect.contains(event.position())), None)
        if kind == QEvent.Type.MouseMove:
            self._hover(index)
            return index is not None
        if index is None or event.button() not in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            self._hover(None)
            return False
        self.pressed = event.button()
        self.window.preselection.clear()
        self.panel.interval.setCurrentIndex(index)
        if event.button() == Qt.MouseButton.RightButton:
            menu = QMenu(self.guides)
            menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            action = menu.addAction("Reset to Automatic", lambda: self.panel.set_pitch(index, None))
            action.setEnabled(str(index) in self.panel.overrides)
            menu.popup(event.globalPosition().toPoint())
        elif kind == QEvent.Type.MouseButtonDblClick:
            self.edit(index)
        return True

    def draw(self, painter, zero, basis):
        if not self.gaps:
            return
        center = zero + self.center @ basis
        frame = self.frame @ basis
        size = max(np.linalg.norm(frame, axis=1))
        if size < 1e-6:
            return
        # Work in the projected sketch of the orbit. Growing this ellipse
        # by a fixed screen distance keeps short pitches legible on zoom.
        scale = self.extent + 23. / size
        rays = np.column_stack((np.cos(self.angles), np.sin(self.angles))) @ frame
        self.labels.clear()
        metrics = painter.fontMetrics()
        available = QRectF(self.view.rect()).adjusted(6, 6, -6, -6)
        # Always allow the chosen interval, even on a 360-instance pattern
        # viewed along its plane. The interval picker exposes every hidden one.
        order = sorted(range(len(self.gaps)), key=lambda i: (i != self.selected, str(i) not in self.panel.overrides))
        labels = []
        for i in order:
            selected = i == self.selected
            manual = str(i) in self.panel.overrides
            color = HOVER if i == self.hovered else FIXED if manual else NORMAL
            a, b = self.angles[i:i+2]
            half = (a + b) * .5
            v = np.array([math.cos(half), math.sin(half)]) @ frame
            anchor = center + scale * v
            text = f"{self.gaps[i]:.6g}°"
            width = metrics.horizontalAdvance(text) + 10
            rect = QRectF(0., 0., width, metrics.height() + 5)
            rect.moveCenter(QPointF(*(anchor + (width / 2 + 5) * v / max(.01, np.linalg.norm(v)))))
            if selected:
                rect.moveLeft(max(available.left(), min(rect.x(), available.right() - width)))
                rect.moveTop(max(available.top(), min(rect.y(), available.bottom() - rect.height())))
            elif not available.contains(rect) or any(other.intersects(rect) for other in self.labels.values()):
                continue
            self.labels[i] = rect
            labels.append((rect, text, color))
            line = QColor(SELECTED if selected else color)
            painter.setPen(QPen(line, 1.8 if selected else 1.1))
            painter.setBrush(line)
            for ray in rays[i:i+2]:
                painter.drawLine(QPointF(*(center + ray)), QPointF(*(center + (scale + 4 / size) * ray)))
            t = np.linspace(a, b, max(6, int((b - a) * 28)))
            arc = center + scale * (np.column_stack((np.cos(t), np.sin(t))) @ frame)
            painter.drawPolyline(QPolygonF([QPointF(*p) for p in arc]))
            if np.linalg.norm(arc[0] - arc[-1]) > 17 or b - a > math.pi:
                _arrow(painter, arc[0], arc[1])
                _arrow(painter, arc[-1], arc[-2])
            if selected and not available.contains(QPointF(*anchor)):
                painter.drawLine(QPointF(*anchor), rect.center())
        for rect, text, color in labels:
            draw_text(painter, rect, text, color)
        if self.editing is not None:
            self._place_editor()
