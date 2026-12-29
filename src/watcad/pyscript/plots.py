"""Local viewer for completed, static script figures."""

from pathlib import Path

from PySide6.QtCore import QIODevice, QPointF, QRectF, QSaveFile, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)


class _Canvas(QWidget):
    def __init__(self):
        super().__init__()
        self.image = QImage()
        self.fit = True
        self.scale = 1.
        self.offset = QPointF()
        self.drag = None
        self.setMinimumSize(160, 90)

    def reset(self, fit=True):
        self.fit = fit
        self.drag = None
        if not self.image.isNull():
            self.scale = min(self.width() / self.image.width(),
                             self.height() / self.image.height()) if fit else 1.
            self.offset = QPointF((self.width() - self.image.width() * self.scale) / 2,
                                  (self.height() - self.image.height() * self.scale) / 2)
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.update()

    def resizeEvent(self, event):
        if self.fit:
            self.reset()
        super().resizeEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        if self.image.isNull():
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                             "Run a Matplotlib script to view its figures here.")
            return
        rect = QRectF(self.offset, self.image.size().toSizeF() * self.scale)
        painter.fillRect(rect, Qt.GlobalColor.white)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(rect, self.image)

    def wheelEvent(self, event):
        if self.image.isNull():
            return
        self.fit = False
        steps = max(-8, min(8, event.angleDelta().y() / 120))
        new_scale = min(8., max(.01, self.scale * 1.2 ** steps))
        anchor = event.position()
        self.offset = anchor - (anchor - self.offset) * (new_scale / self.scale)
        self.scale = new_scale
        self.update()
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.image.isNull():
            self.drag = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            self.fit = False
            self.offset += event.position() - self.drag
            self.drag = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        if self.drag is not None and event.button() == Qt.MouseButton.LeftButton:
            self.drag = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)


class PlotViewer(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.images = []
        self.index = 0
        self.folder = None
        layout = QVBoxLayout(self)
        tools = QHBoxLayout()
        layout.addLayout(tools)
        self.canvas = _Canvas()
        layout.addWidget(self.canvas, 1)

        def button(text, callback):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(callback)
            tools.addWidget(b)
            return b

        self.prev = button("◀", lambda: self._select(self.index - 1))
        self.prev.setAccessibleName("Previous Figure")
        self.caption = QLabel()
        tools.addWidget(self.caption)
        self.next = button("▶", lambda: self._select(self.index + 1))
        self.next.setAccessibleName("Next Figure")
        self.previous_run = QLabel("Previous Run")
        tools.addWidget(self.previous_run)
        tools.addStretch()
        self.fit = button("Fit All", lambda: self.canvas.reset())
        self.full = button("100%", lambda: self.canvas.reset(False))
        self.save = button("Save PNG", self._save)
        self._select(0)
        self.previous_run.hide()

    def set_result(self, images: list[QImage]):
        self.previous_run.setVisible(bool(self.images) and not images)
        if images:
            self.images = images
            self._select(0)

    def clear(self):
        """Previous Run applies only to another run of this buffer."""
        self.folder = None
        self.images = []
        self.canvas.image = QImage()
        self.canvas.unsetCursor()
        self.canvas.reset()
        self.previous_run.hide()
        self._select(0)

    def _select(self, index):
        total = len(self.images)
        self.prev.setEnabled(index > 0)
        self.next.setEnabled(index < total - 1)
        for button in (self.fit, self.full, self.save):
            button.setEnabled(bool(total))
        self.index = index
        self.caption.setText(f"Figure {index + 1} / {total}" if total else "No figures")
        if total:
            self.canvas.image = self.images[index]
            self.canvas.reset()

    def _save(self):
        image = self.canvas.image
        target = Path(self.folder or Path.home()) / f"Figure-{self.index + 1}.png"
        name, _ = QFileDialog.getSaveFileName(
            self, "Save PNG", str(target), "PNG image (*.png)",
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not name:
            return
        path = Path(name if name.lower().endswith(".png") else name + ".png")
        if path.exists() and QMessageBox.question(
                self, "Replace PNG?", f"Replace {path.name}?", defaultButton=QMessageBox.No
        ) != QMessageBox.Yes:
            return
        out = QSaveFile(str(path))
        if not (out.open(QIODevice.OpenModeFlag.WriteOnly)
                and image.save(out, "PNG") and out.commit()):
            QMessageBox.warning(self, "Save PNG", f"Could not save the plot. {out.errorString()}")
