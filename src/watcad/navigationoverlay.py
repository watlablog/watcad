"""Screen-space guides for camera manipulation. They never participate in picks."""

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget


def _cursor(mode, ratio):
    if mode == "pan":
        return QCursor(Qt.CursorShape.SizeAllCursor)
    pixmap = QPixmap(round(32 * ratio), round(32 * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    path = QPainterPath()
    if mode == "zoom":
        path.addEllipse(QRectF(3, 8, 13, 13))
        path.moveTo(14, 19)
        path.lineTo(21, 26)
        path.moveTo(24, 5)
        path.lineTo(24, 21)
        for y, dy in ((5, 3), (21, -3)):
            path.moveTo(21, y + dy)
            path.lineTo(24, y)
            path.lineTo(27, y + dy)
    else:
        path.addEllipse(QRectF(11, 11, 10, 10))
        path.arcMoveTo(QRectF(3, 8, 26, 16), 100)
        path.arcTo(QRectF(3, 8, 26, 16), 100, 290)
        path.moveTo(23, 10)
        path.lineTo(27, 12)
        path.lineTo(27, 7)
    with QPainter(pixmap) as painter:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for color, width in (("#132439", 4), ("#f7fcff", 1.8)):
            painter.setPen(QPen(QColor(color), width))
            painter.drawPath(path)
    return QCursor(pixmap, 16, 16)


class NavigationOverlay(QWidget):
    """One fixed-size triad at the screen center, independent of model scale."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.mode = None
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.hide()
        self.cursors = {}

    def cursor_for(self, mode):
        key = mode, self.devicePixelRatioF()
        if key not in self.cursors:
            self.cursors[key] = _cursor(*key)
        return self.cursors[key]

    def display(self, mode):
        self.mode = mode
        if not mode:
            self.hide()
            return
        self.setGeometry(self.view.rect())
        self.show()
        self.raise_()
        self.update()

    def axes(self):
        camera = self.view.camera
        right = np.cross(camera.direction, camera.up)
        right /= np.linalg.norm(right)
        up = np.cross(right, camera.direction)
        length = 36 if self.mode == "pan" else 17
        return length * np.column_stack((right, -up))

    def paintEvent(self, event):
        if not self.mode:
            return
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.translate(self.width() / 2, self.height() / 2)
            radius = min(self.width(), self.height()) * .43
            inside = QRectF(-radius*.65, -radius*.65, radius*1.3, radius*1.3)
            dirty = QRectF(event.rect()).translated(-self.width()/2, -self.height()/2)
            if self.mode == "rotate" and not inside.contains(dirty):
                for color, width in ((QColor(11, 27, 44, 88), 2), (QColor(255, 255, 255, 110), 1)):
                    pen = QPen(color, width)
                    pen.setDashPattern([4 / width, 5 / width])
                    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
                    p.setPen(pen)
                    p.drawEllipse(QPointF(), radius, radius)
            lines = self.axes() if self.mode in ("pan", "rotate") else ((9, 0), (0, 9))
            # A narrow dark edge keeps the same guide visible on light faces.
            for shadow in (True, False):
                for x, y in lines:
                    end = QPointF(x, y)
                    for point, alpha in ((end, 235), (-end, 155)):
                        p.setPen(QPen(QColor(9, 24, 40, 150) if shadow else QColor(235, 248, 255, alpha),
                                      3.2 if shadow else 1.4))
                        p.drawLine(QPointF(), point)
                if self.mode in ("pivot", "zoom"):
                    p.drawEllipse(QPointF(), 6, 6)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#f4fbff"))
            p.drawEllipse(QPointF(), 2, 2)
