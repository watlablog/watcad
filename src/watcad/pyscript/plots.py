"""Local viewer for completed, static script figures."""

from math import ceil
from pathlib import Path

from PySide6.QtCore import QEvent, QIODevice, QPointF, QRectF, QSaveFile, Qt, Signal
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QMessageBox, QScrollArea, QToolButton, QVBoxLayout, QWidget,
)


class _Canvas(QWidget):
    selected = Signal()
    browse = Signal(object)

    def __init__(self):
        super().__init__()
        self.image = QImage()
        self.fit = True
        self.scale = 1.
        self.offset = QPointF()
        self.drag = None
        self.fit_width = True
        self.setMinimumWidth(80)
        self.setToolTip("Scroll to browse, Ctrl or Command + scroll to zoom, drag to pan")

    def layout_image(self, width, height):
        if not self.image.isNull():
            # Bound the height for very tall NumPy slices (e.g. 4096 x 1).
            natural = min(32768, ceil(self.image.height() * width / self.image.width()))
            self.setFixedHeight(max(64, natural if self.fit_width else min(height, natural)))
            if self.fit:
                self.reset()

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
        if not event.modifiers() & (Qt.ControlModifier | Qt.MetaModifier):
            self.browse.emit(event)
            return
        self.selected.emit()
        self.zoom(event.angleDelta().y() / 120, event.position())
        event.accept()

    def zoom(self, steps, anchor=None):
        self.fit = False
        steps = max(-8, min(8, steps))
        max_scale = max(8., self.width() / self.image.width() * 4)
        new_scale = min(max_scale, max(.01, self.scale * 1.2 ** steps))
        if anchor is None:
            anchor = QPointF(self.width() / 2, self.height() / 2)
        self.offset = anchor - (anchor - self.offset) * (new_scale / self.scale)
        self.scale = new_scale
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.image.isNull():
            self.selected.emit()
            self.drag = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            if hasattr(self, "report_drag") and event.modifiers() & Qt.ShiftModifier:
                self.drag = None
                self.setCursor(Qt.OpenHandCursor)
                self.report_drag()
                return
            self.fit = False
            self.offset += event.position() - self.drag
            self.drag = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        if self.drag is not None and event.button() == Qt.MouseButton.LeftButton:
            self.drag = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)


class PlotViewer(QWidget):
    """One scrollable gallery per script. Scale only the exposed image regions."""

    availabilityChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.images = []
        self.index = 0
        self.folder = None
        self.is_temporary = lambda path: False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        tools = QHBoxLayout()
        layout.addLayout(tools)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.scroll.setMinimumHeight(120)
        self.content = QWidget()
        self.stack = QVBoxLayout(self.content)
        self.stack.setContentsMargins(6, 4, 6, 4)
        self.stack.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(self.content)
        self.scroll.viewport().installEventFilter(self)
        self.scroll.verticalScrollBar().valueChanged.connect(self._scrolled)
        layout.addWidget(self.scroll, 1)
        self.canvases = []
        self.labels = []
        self._empty = _Canvas()
        self._empty.setParent(self.content)
        self._empty.hide()

        def button(text, callback, name=None):
            b = QToolButton()
            b.setText(text)
            b.setAccessibleName(name or text)
            b.setToolTip(name or text)
            b.clicked.connect(callback)
            tools.addWidget(b)
            return b

        self.prev = button("◀", lambda: self._select(self.index - 1), "Previous Figure")
        self.caption = QLabel()
        tools.addWidget(self.caption)
        self.next = button("▶", lambda: self._select(self.index + 1), "Next Figure")
        self.previous_run = QLabel("Previous Run")
        self.previous_run.setStyleSheet("color:#b26a00; font-weight:bold")
        tools.addWidget(self.previous_run)
        tools.addStretch()
        self.width_fit = button("Fit Width", lambda: self.fit_figure(width=True))
        self.fit = button("Fit All", self.fit_figure)
        self.full = button("100%", lambda: self.canvas.reset(False))
        self.zoom_out = button("−", lambda: self.canvas.zoom(-1), "Zoom out")
        self.zoom_in = button("+", lambda: self.canvas.zoom(1), "Zoom in")
        self.save = button("Save PNG", self._save, "Save selected figure as PNG")
        self._select(0)
        self.previous_run.hide()

    @property
    def canvas(self):
        return self.canvases[self.index] if self.canvases else self._empty

    def set_result(self, images: list[QImage]):
        self.previous_run.setVisible(bool(self.images) and not images)
        if not images:
            return
        was_empty = not self.images
        self._remove_figures()
        self.images = images
        for i, image in enumerate(images):
            label = QToolButton()
            label.setText(f"Figure {i + 1} / {len(images)}")
            label.setCheckable(True)
            label.setAutoRaise(True)
            label.clicked.connect(lambda checked=False, n=i: self._select(n, reveal=False))
            self.labels.append(label)
            self.stack.addWidget(label)
            canvas = _Canvas()
            canvas.image = image
            if hasattr(self, "report_menu"):
                canvas.setToolTip(canvas.toolTip() + ". Shift + drag to insert a saved Markdown reference.")
                canvas.setContextMenuPolicy(Qt.CustomContextMenu)
                canvas.customContextMenuRequested.connect(lambda pos, c=canvas, n=i: self.report_menu(c, pos, n))
                canvas.report_drag = lambda c=canvas, n=i: self.report_drag(c, n)
            canvas.selected.connect(lambda n=i: self._select(n, reveal=False))
            canvas.browse.connect(self.scroll.wheelEvent)
            self.canvases.append(canvas)
            self.stack.addWidget(canvas)
        self._resize()
        self._select(0)
        if was_empty:
            self.availabilityChanged.emit()

    def clear(self):
        if self.images:
            self._remove_figures()
            self._select(0)
            self.availabilityChanged.emit()

    def _remove_figures(self):
        self.images = []
        self.index = 0
        self.canvases.clear()
        self.labels.clear()
        while self.stack.count():
            widget = self.stack.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        self.previous_run.hide()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize and self.labels:
            bar = self.scroll.verticalScrollBar()
            index = self.index
            # Width changes resize every preceding figure. Keep the current
            # figure on screen even when its absolute position changes.
            offset = (bar.value() - self.labels[index].y()) / self.canvas.height()
            self._resize()
            self.stack.activate()
            bar.setValue(self.labels[index].y() + round(offset * self.canvases[index].height()))
            self._select(index, reveal=False)
        return False

    def _resize(self):
        viewport = self.scroll.viewport()
        for canvas, label in zip(self.canvases, self.labels):
            height = viewport.height() - 8 - self.stack.spacing() - label.sizeHint().height()
            canvas.layout_image(max(1, viewport.width() - 12), height)

    def fit_figure(self, *, width=False):
        """Reset zoom and pan only for the current figure, even if the stack scrolls."""
        if not self.canvases:
            return
        index = self.index
        self.canvas.fit_width = width
        self.canvas.fit = True
        self._resize()
        self.stack.activate()
        self._select(index)

    def _scrolled(self, value):
        if not self.canvases:
            return
        middle = value + self.scroll.viewport().height() / 2
        visible = min(range(len(self.canvases)),
                      key=lambda i: max(self.labels[i].y() - middle, middle -
                                        self.canvases[i].geometry().bottom(), 0))
        if visible != self.index:
            self._select(visible, reveal=False)

    def _select(self, index, *, reveal=True):
        total = len(self.images)
        if total and reveal:
            # Moving the scrollbar can synchronously select a neighbouring
            # figure. The explicit selection takes precedence.
            self.scroll.verticalScrollBar().setValue(self.labels[index].y() - 4 if index else 0)
        self.prev.setEnabled(index > 0)
        self.next.setEnabled(index < total - 1)
        for button in (self.width_fit, self.fit, self.full, self.save, self.zoom_out, self.zoom_in):
            button.setEnabled(bool(total))
        self.index = index
        for number, label in enumerate(self.labels):
            label.setChecked(number == index)
        self.caption.setText(f"Figure {index + 1} / {total}" if total else "No figures")

    def _save(self):
        image = self.canvas.image
        target = Path(self.folder or Path.home()) / f"Figure-{self.index + 1}.png"
        name, _ = QFileDialog.getSaveFileName(
            self, "Save PNG", str(target), "PNG image (*.png)",
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not name:
            return
        path = Path(name if name.lower().endswith(".png") else name + ".png")
        try:
            temporary = self.is_temporary(path.parent)
        except (OSError, RuntimeError) as exc:
            QMessageBox.warning(self, "Save PNG", str(exc))
            return
        if temporary:
            QMessageBox.warning(self, "Save PNG", "Choose a folder outside the temporary workspace.")
            return
        if path.exists() and QMessageBox.question(
                self, "Replace PNG?", f"Replace {path.name}?", defaultButton=QMessageBox.No
        ) != QMessageBox.Yes:
            return
        out = QSaveFile(str(path))
        if not (out.open(QIODevice.OpenModeFlag.WriteOnly)
                and image.save(out, "PNG") and out.commit()):
            QMessageBox.warning(self, "Save PNG", f"Could not save the plot. {out.errorString()}")
