"""Application-only manual recording. Never sample desktop or screen pixels."""
from time import monotonic
from weakref import WeakSet

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QCursor, QImage, QPainter, QPen, QPolygon, QRegion
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QLineEdit,
                               QMenu, QWidget)

from ..chrome import ToolPalette

# Only CAD controls whose content belongs in a demonstration. Unknown top-level
# widgets, even if parented to WATCAD, must never enter a frame.
_PANELS = {
    "assemblymove", "assemblyui", "booleanui", "panels", "patternui", "geometrypanel",
    "shapesetdialogs", "measurepanel", "dressuppanel", "materialui", "constraintpanel",
    "sim.panels", "sim.mesh_panel", "sim.evaluation_panel", "sim.mechanism.dialogs",
    "sim.mechanism.display", "sim.mechanism.setup",
}


def _related(widget, parent):
    while widget is not None:
        if widget is parent:
            return True
        widget = widget.parentWidget()
    return False


def _allowed(widget, main):
    if isinstance(widget, QFileDialog):
        return False
    if any(edit.echoMode() != QLineEdit.EchoMode.Normal for edit in widget.findChildren(QLineEdit)):
        return False
    if not _related(widget, main):
        return False
    if isinstance(widget, (QMenu, ToolPalette)):
        return True
    if widget.windowType() == Qt.Popup and isinstance(widget.parentWidget(), QComboBox):
        return True
    return isinstance(widget, QDialog) and type(widget).__module__.removeprefix("watcad.") in _PANELS


def fit(image, width, height, crop=None):
    if image.isNull():
        raise ValueError("No frame is available. Restore the 3D view and try again.")
    if crop:
        x, y, right, bottom = crop
        image = image.copy(round(x*image.width()), round(y*image.height()),
                           round((right-x)*image.width()), round((bottom-y)*image.height()))
    image.setDevicePixelRatio(1)
    if (image.width(), image.height()) == (width, height):
        return image
    frame = QImage(width, height, QImage.Format.Format_RGB32)
    frame.fill(QColor("#152331"))
    size = image.size().scaled(width, height, Qt.KeepAspectRatio)
    rect = QRect((width-size.width())//2, (height-size.height())//2, size.width(), size.height())
    with QPainter(frame) as p:
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(rect, image)
    return frame


class ManualCapture(QObject):
    """Compose the active CAD workspace and its own approved pop-ups in widget coordinates."""

    def __init__(self, w, panel, whole):
        super().__init__(panel)
        self.w, self.panel, self.whole = w, panel, whole
        self.native = w.menuBar().isNativeMenuBar()
        self.watched = WeakSet()
        self.click = None
        if whole and self.native:
            w.menuBar().setNativeMenuBar(False)

    def close(self):
        if self.whole and self.native:
            self.w.menuBar().setNativeMenuBar(True)
        for widget in list(self.watched):
            try:
                widget.removeEventFilter(self)
            except RuntimeError:
                pass
        self.deleteLater()

    def _watch(self, widget):
        # No application-level Python event filter (WebEngine can create
        # private, unwrappable objects while a hidden report is still loading).
        if widget not in self.watched:
            widget.installEventFilter(self)
            self.watched.add(widget)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            self.click = (self.w.mapFromGlobal(event.globalPosition().toPoint()), monotonic())
        return False

    def surfaces(self):
        w = self.w
        if w.isMinimized() or not w.isVisible():
            return None
        if self.whole and (w.ai_dock.isVisible() or w.workspace.windowed
                           or w.workspace.current not in w.documents and w.workspace.current is not None):
            return None
        dialogs = []
        for widget in QApplication.topLevelWidgets():
            if not widget.isVisible() or widget is w or _related(widget, self.panel):
                continue
            if widget.windowType() == Qt.ToolTip:
                continue
            if not _allowed(widget, w):
                return None
            dialogs.append(widget)
        return sorted(dialogs, key=lambda widget: widget.windowType() == Qt.Popup)

    def frame(self, dialogs):
        from .scene import manual_frame
        w = self.w
        if not self.whole:
            return manual_frame(w)
        view = w.viewport
        region = QRegion(w.rect())
        if view is not None and view.isVisible():
            at = view.mapTo(w, QPoint())
            rect = QRect(at, view.size())
            region -= QRegion(rect)
            pixels = manual_frame(w, include_controls=True)
        else:
            pixels = None
        ratio = w.devicePixelRatioF()
        output = QImage(round(w.width()*ratio), round(w.height()*ratio), QImage.Format.Format_RGB32)
        output.setDevicePixelRatio(ratio)
        output.fill(QColor("#243340"))
        with QPainter(output) as p:
            # QWidget.render includes child controls but never the contents of
            # a separate top-level window. VTK supplies its own framebuffer.
            w.render(p, QPoint(), region)
            if pixels is not None:
                p.drawImage(rect, pixels)
            for widget in dialogs:
                widget.render(p, w.mapFromGlobal(widget.mapToGlobal(QPoint())))
            self._pointer(p, dialogs)
        output.setDevicePixelRatio(1)
        return output

    def _pointer(self, painter, dialogs):
        pos = QCursor.pos()
        w = self.w
        if not QApplication.activeWindow() or self.panel.frameGeometry().contains(pos):
            return
        for widget in [*reversed(dialogs), w]:
            local = widget.mapFromGlobal(pos)
            if widget.rect().contains(local):
                child = widget.childAt(local) or widget
                self._watch(child)
                break
        else:
            return
        buttons = QApplication.mouseButtons()
        if buttons and not getattr(self, "_buttons", None):
            self.click = w.mapFromGlobal(pos), monotonic()
        self._buttons = buttons
        painter.setRenderHint(QPainter.Antialiasing)
        if self.click:
            point, when = self.click
            age = (monotonic()-when)/.42
            if 0 <= age <= 1:
                painter.setPen(QPen(QColor(255, 183, 50, round(255*(1-age))), 3))
                radius = round(6+age*18)
                painter.drawEllipse(point, radius, radius)
        painter.translate(w.mapFromGlobal(pos))
        painter.setPen(QPen(Qt.white, 1.4))
        painter.setBrush(QColor("#182e45"))
        painter.drawPolygon(QPolygon([QPoint(x, y) for x, y in
                                      ((0, 0), (1, 20), (6, 15), (10, 23), (14, 21), (10, 13), (17, 13))]))


class FrameClock:
    """Retain the last output and at most one sample at its real capture time."""
    def __init__(self, fps, count):
        self.fps, self.count = fps, count
        self.started = self.paused = None
        self.repeats = 0
        self.last = None
        self.pending = None
        self.captured = 0

    def target(self, now, protected):
        if self.started is None:
            self.started = now
        if protected:
            if self.paused is None:
                self.paused = now
            return None
        if self.paused is not None:
            self.started += now-self.paused
            self.paused = None
        return min(int((now-self.started)*self.fps), self.count-1)

    def next(self, now, capture):
        surfaces = capture.surfaces()
        index = self.target(now, surfaces is None)
        if index is None or index < self.captured:
            return None
        # Snapshot the missed deadline once. When encoding itself is slower
        # than the frame rate, chasing a moving deadline would repeat the very
        # first image until the entire clip had elapsed.
        if self.pending is None:
            self.pending = index, capture.frame(surfaces)
        if self.captured < self.pending[0]:
            self.repeats += 1
        else:
            self.last = self.pending[1]
            self.pending = None
        self.captured += 1
        return self.last
