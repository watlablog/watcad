"""Per-occurrence display controls and explicit, asynchronous pixel transformations."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from html import escape
import json
from pathlib import Path
import re
import shlex
from threading import Event

from PySide6.QtCore import QIODevice, QSaveFile, QTimer, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar,
    QPushButton, QSpinBox, QVBoxLayout,
)

from . import compression, images

# A single worker keeps large decodes from multiplying peak memory across windows.
pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="Report images")
IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.PNG *.JPG *.JPEG)"


def readable(size):
    if size < 1024:
        return f"{size:,} B"
    if size < 1024**2:
        return f"{size / 1024:,.1f} KiB"
    return f"{size / 1024**2:,.2f} MiB"


def local_time(value):
    return datetime.fromisoformat(value).astimezone().strftime("%Y-%m-%d %H:%M") if value else ""


def savings(before, after):
    diff = before - after
    return (f"{readable(before)} → {readable(after)}   •   "
            f"{readable(abs(diff))} {'saved' if diff >= 0 else 'larger'} ({abs(diff)/before:.1%})")


def label(text=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    return widget


def combo(values):
    box = QComboBox()
    box.addItems(values)
    return box


def pixmap(data, width, height):
    """Only pass raster bytes already checked by images.decode to Qt."""
    image = QPixmap()
    if not image.loadFromData(data):
        raise ValueError("Cannot display this image.")
    return image.scaled(width, height, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def copy_image(data):
    valid = images.decode(data)
    image = QImage.fromData(valid.data, valid.format)
    if image.isNull():
        raise ValueError("Cannot copy this image.")
    QApplication.clipboard().setImage(image)


def save_image(parent, name, data):
    image = images.decode(data)
    target = compression.filename(name, image.mime)
    filename, _ = QFileDialog.getSaveFileName(
        parent, "Save Image As", target, f"{image.format} (*{Path(target).suffix})",
        options=QFileDialog.DontConfirmOverwrite)
    if not filename:
        return
    if not filename.lower().endswith(Path(target).suffix):
        filename += Path(target).suffix
    if Path(filename).exists() and QMessageBox.question(
            parent, "Replace Image?", f"Replace {escape(Path(filename).name)}?",
            defaultButton=QMessageBox.No) != QMessageBox.Yes:
        return
    out = QSaveFile(filename)
    if not (out.open(QIODevice.WriteOnly) and out.write(image.data) == image.size and out.commit()):
        raise ValueError(f"Unable to export the image. {out.errorString()}")


def image_properties(parent, asset, alt, attributes="", *, linked=False):
    """Return (escaped alt, attribute block). Never resample the underlying asset."""
    dialog = QDialog(parent)
    dialog.setWindowTitle("Image Properties")
    form = QFormLayout(dialog)
    form.addRow("Original", label(f"{asset.width} × {asset.height} px  ·  {readable(asset.blob.size)}"))
    try:
        attrs = dict(pair.split("=", 1) for pair in shlex.split(attributes.removeprefix("{").removesuffix("}")))
    except ValueError:
        attrs = {}
    width = QSpinBox()
    width.setSpecialValueText("Auto")
    unit = combo(["%", "px"])
    unit.setCurrentIndex(0 if attrs.get("width", "%").endswith("%") else 1)
    unit.currentIndexChanged.connect(lambda: width.setMaximum(100 if unit.currentIndex() == 0 else 16384))
    width.setMaximum(100 if unit.currentIndex() == 0 else 16384)
    height = QSpinBox()
    height.setRange(0, 16384)
    height.setSuffix(" px")
    height.setSpecialValueText("Auto")
    for box, key in ((width, "width"), (height, "height")):
        size = re.fullmatch(r"(\d{1,5})(?:px|%)?", attrs.get(key, ""))
        if size:
            box.setValue(int(size[1]))
    row = QHBoxLayout()
    row.addWidget(width)
    row.addWidget(unit)
    form.addRow("Display width", row)
    form.addRow("Display height", height)
    lock = QCheckBox("Keep Aspect Ratio")
    lock.setChecked(not (width.value() and height.value()))
    height.setEnabled(not lock.isChecked())
    lock.toggled.connect(height.setDisabled)
    form.addRow("", lock)
    align = combo(["left", "center", "right"])
    align.setCurrentText(attrs.get("align", "center"))
    form.addRow("Alignment", align)
    caption = QLineEdit(attrs.get("caption", ""))
    caption.setMaxLength(800)
    form.addRow("Caption", caption)
    alternative = QLineEdit(attrs.get("alt", alt if linked else re.sub(r"\\([\\\[\]])", r"\1", alt)))
    alternative.setMaxLength(800)
    form.addRow("Alt text", alternative)
    actions = QHBoxLayout()
    for title, fn in (("Save Image As…", lambda d: save_image(dialog, asset.name, d)),
                      ("Copy Image", copy_image)):
        button = QPushButton(title)
        def invoke(checked=False, action=fn):
            try:
                action(bytes(asset.blob))
            except (ValueError, OSError) as exc:
                QMessageBox.warning(dialog, "Image Properties", escape(str(exc)))
        button.clicked.connect(invoke)
        actions.addWidget(button)
    form.addRow(actions)
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    form.addRow(box)
    if dialog.exec() != QDialog.Accepted:
        return None
    parts = []
    if width.value():
        parts.append(f"width={width.value()}{unit.currentText()}")
    if height.value() and not lock.isChecked():
        parts.append(f"height={height.value()}px")
    parts.append(f"align={align.currentText()}")
    if caption.text():
        parts.append("caption=" + json.dumps(caption.text(), ensure_ascii=False))
    if linked and alternative.text() != alt:
        parts.append("alt=" + json.dumps(alternative.text(), ensure_ascii=False))
    return re.sub(r"([\\\[\]])", r"\\\1", alternative.text()), "{" + " ".join(parts) + "}"


def _spin(low, high, default):
    box = QSpinBox()
    box.setRange(low, high)
    box.setValue(default)
    return box


def _preview(asset, options):
    original = images.decode(bytes(asset.blob))
    return original, images.compress(original.data, **options)


class OptimizeDialog(QDialog):
    def __init__(self, parent, library, selected):
        super().__init__(parent)
        self.setWindowTitle("Optimize Assets")
        self.library = library
        self.selected = tuple(selected)
        self.changes = None
        self.future = None
        self.pending = False
        self.cancelled = Event()
        self.count = 0
        layout = QVBoxLayout(self)
        layout.addWidget(label("Resize or re-encode image data. Markdown display sizes are kept."))
        controls = QGridLayout()
        layout.addLayout(controls)
        self.scope = combo([f"Selected ({len(selected)})", "All Embedded Images"])
        self.mode = combo(["Save as New Asset", "Replace Original", "Export Optimized Copy"])
        self.preset = combo(images.PRESETS)
        self.preset.setCurrentText("High Quality")
        self.format = combo(["Original", "PNG", "JPEG"])
        self.width, self.height = (_spin(1, 16384, 2560) for _ in range(2))
        self.aspect, self.alpha = QCheckBox("Keep Aspect Ratio"), QCheckBox("Preserve Transparency")
        self.aspect.setChecked(True)
        self.alpha.setChecked(True)
        self.method = combo(["Lanczos", "Bicubic", "Bilinear", "Nearest"])
        self.quality, self.level = _spin(1, 100, 92), _spin(0, 9, 9)
        self.fields = []
        for n, (text, field) in enumerate((
                ("Apply to", self.scope), ("Save as", self.mode), ("Preset", self.preset),
                ("Output format", self.format), ("Maximum width", self.width),
                ("Maximum height", self.height), ("JPEG quality", self.quality),
                ("PNG level", self.level), ("Resampling", self.method),
                ("", self.aspect), ("", self.alpha))):
            row, col = divmod(n, 2)
            controls.addWidget(label(text), row, col * 2)
            controls.addWidget(field, row, col * 2 + 1)
            self.fields.append(field)
            if isinstance(field, QSpinBox):
                field.valueChanged.connect(self._changed)
            elif isinstance(field, QComboBox):
                field.currentIndexChanged.connect(self._changed)
            else:
                field.toggled.connect(self._changed)
        layout.addWidget(label("Private metadata is always removed. Capture Views and Python Output are excluded."))
        preview = QGridLayout()
        layout.addLayout(preview)
        self.original, self.converted = label(), label()
        self.left, self.right = label(), label()
        for i, (view, text) in enumerate(((self.original, self.left), (self.converted, self.right))):
            view.setFixedSize(320, 180)
            view.setAlignment(Qt.AlignCenter)
            view.setStyleSheet("background: palette(base);")
            preview.addWidget(view, 0, i)
            preview.addWidget(text, 1, i)
        self.summary = label()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.progress = QProgressBar()
        self.progress.hide()
        layout.addWidget(self.progress)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.start = buttons.addButton("Review Batch…", QDialogButtonBox.ActionRole)
        self.start.clicked.connect(self._start)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.debounce = QTimer(self, singleShot=True, interval=200)
        self.debounce.timeout.connect(self._start_preview)
        self.poll = QTimer(self, interval=60)
        self.poll.timeout.connect(self._check)
        self._changed()

    def _ids(self):
        if self.scope.currentIndex() == 0:
            return self.selected
        available = compression.embedded(self.library)
        return tuple(uid for uid in self.library.assets if uid in available)

    def _options(self):
        if self.preset.currentText() != "Custom":
            return dict(preset=self.preset.currentText())
        return dict(preset="Custom", max_width=self.width.value(), max_height=self.height.value(),
                    keep_aspect=self.aspect.isChecked(), preserve_alpha=self.alpha.isChecked(),
                    format=self.format.currentText(), quality=self.quality.value(),
                    level=self.level.value(), resampling=self.method.currentText())

    def _changed(self):
        for field in self.fields[3:]:
            field.setEnabled(self.preset.currentText() == "Custom")
        self.pending = True
        self.summary.setText("Preparing preview…")
        self.start.setEnabled(False)
        self.debounce.start()

    def _start_preview(self):
        if self.future is None:
            self.pending = False
            self.future = pool.submit(_preview, self.library.assets[self._ids()[0]], self._options())
            self.poll.start()

    def _start(self):
        self.progress.setRange(0, len(self._ids()))
        self.progress.setValue(0)
        self.progress.show()
        self.count = 0
        for field in self.fields + [self.start]:
            field.setEnabled(False)
        self.summary.setText("Optimizing images…")
        self.future = pool.submit(
            compression.optimize, self.library, self._ids(), **self._options(),
            replace_originals=self.mode.currentIndex() == 1, cancelled=self.cancelled.is_set,
            progress=lambda n: setattr(self, "count", n))
        self.poll.start()

    def _check(self):
        self.progress.setValue(self.count)
        if not self.future.done():
            return
        future, self.future = self.future, None
        self.poll.stop()
        if self.pending:
            self.debounce.start()
            return
        try:
            output = future.result()
            if isinstance(output, compression.Optimized):
                self._review(output)
                return
            a, b = output
            self.original.setPixmap(pixmap(a.data, 320, 180))
            self.converted.setPixmap(pixmap(b.data, 320, 180))
            self.left.setText(f"Original  ·  {a.width} × {a.height}  ·  {readable(a.size)}")
            self.right.setText(f"{b.format}  ·  {b.width} × {b.height}  ·  {readable(b.size)}")
            self.summary.setText("First image   •   " + savings(a.size, b.size))
            self.start.setEnabled(True)
        except Exception as exc:
            if not self.progress.isHidden():
                self._again()
                QMessageBox.warning(self, "Optimize Assets", escape(str(exc)))
            self.summary.setText(f"Cannot optimize image. {exc}")

    def _again(self):
        for field in self.fields[:3] + [self.start]:
            field.setEnabled(True)
        self.progress.hide()
        self._changed()

    def _review(self, result):
        review = QMessageBox(self)
        review.setTextFormat(Qt.PlainText)
        review.setWindowTitle("Review Optimized Images")
        review.setText(f"{self.mode.currentText()}  ·  {len(result.ids)} image(s)")
        review.setInformativeText(savings(result.before, result.after) + "\n"
                                  "Totals count each selected image before deduplication.")
        uses = compression.usages(self.library)
        details = []
        for uid in self._ids():
            details.append(self.library.assets[uid].name)
            if self.mode.currentIndex() == 1:
                details.extend(f"    {self.library.items[doc].name}" for doc, _ in uses[uid])
        review.setDetailedText("\n".join(details))
        review.setStandardButtons(QMessageBox.Apply | QMessageBox.Cancel)
        review.setDefaultButton(QMessageBox.Cancel)
        if review.exec() != QMessageBox.Apply:
            self._again()
            return
        if self.mode.currentIndex() == 2:
            directory = QFileDialog.getExistingDirectory(self, "Export Optimized Copies")
            if not directory:
                self._again()
                return
            for uid in result.ids:
                asset = result.library.assets[uid]
                compression.export_new(directory, asset.name, bytes(asset.blob))
        else:
            self.changes = result
        self.accept()

    def done(self, code):
        self.cancelled.set()
        self.poll.stop()
        self.debounce.stop()
        if self.future:
            self.future.cancel()
        super().done(code)
