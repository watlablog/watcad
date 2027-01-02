"""A lightweight document chooser. Models are only rebuilt on selection."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from .assemblyicons import icon
from .samples import MARKDOWN, PARTS, PRODUCTS, PYTHON_SCRIPTS, SIMULATIONS, UTILITIES
from .sim.icons import sim_icon


def _icon(kind):
    if kind == "Utilities":
        from .video.tree import icon as camera_icon
        return camera_icon()
    if kind == "Python Scripts":
        from .pyscript.tree import icon as script_icon
        return script_icon("script")
    if kind == "Markdown":
        from .reports.tree import icon as report_icon
        return report_icon("markdown_document")
    return sim_icon(kind) if kind == "Simulation" else icon(kind)


def reveal_lesson(tree, rows, path):
    """Reveal a bundled example's finished work without opening an editor or running it."""
    path = path.resolve()
    if any(item.path == path for item in PYTHON_SCRIPTS):
        target = "script_output"
    elif any(item.path == path for item in MARKDOWN):
        target = "markdown_document"
    elif any(item.path == path for item in UTILITIES):
        target = "camera_path"
    else:
        return False
    for key, row in rows.items():
        if key[0] == target:
            parent = row.parent()
            while parent:
                parent.setExpanded(True)
                parent = parent.parent()
            tree.setCurrentItem(row)
            tree.scrollToItem(row, tree.ScrollHint.PositionAtCenter)
            return True
    return False


class SampleCard(QPushButton):
    def __init__(self, sample, kind, height):
        super().__init__()
        self.sample = sample
        self.kind = kind
        self.preview = QPixmap(str(sample.thumbnail))
        self.setAccessibleName(sample.title)
        self.setAccessibleDescription(sample.description)
        self.setToolTip(sample.path.name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoDefault(False)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(230)
        self.setFixedHeight(height)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setAttribute(Qt.WidgetAttribute.WA_LayoutUsesWidgetRect)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        highlight = self.underMouse() or self.hasFocus()
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(box, 8, 8)
        p.fillPath(path, QColor("#e2f5f2" if self.isDown() else "#ffffff"))
        p.setClipPath(path)
        image = box.adjusted(0, 0, 0, -52)
        if not self.preview.isNull():
            src = QRectF(self.preview.rect())
            if self.kind in ("Python Scripts", "Markdown"):
                # Plot axes and document headings can extend to the image edges.
                image.setSize(src.size().scaled(image.size() * .92, Qt.AspectRatioMode.KeepAspectRatio))
                image.moveCenter(box.adjusted(0, 0, 0, -52).center())
            else:
                # Fill the card, cropping only the spare viewport background.
                scale = max(image.width() / src.width(), image.height() / src.height())
                src.setSize(image.size() / scale)
                src.moveCenter(QRectF(self.preview.rect()).center())
            p.drawPixmap(image, self.preview, src)
        else:
            p.drawPixmap(int(image.center().x()) - 16, int(image.center().y()) - 16,
                         _icon(self.kind).pixmap(32, 32))
        font = self.font()
        font.setPixelSize(14)
        font.setWeight(font.Weight.DemiBold)
        p.setFont(font)
        p.setPen(QColor("#007872" if highlight else "#213347"))
        title_width = self.width() - 28
        if self.kind == "Utilities":
            title_width -= p.fontMetrics().horizontalAdvance(self.sample.path.suffix) + 8
        title = p.fontMetrics().elidedText(self.sample.title, Qt.ElideRight, title_width)
        p.drawText(14, self.height() - 31, title)
        font.setPixelSize(12)
        font.setWeight(font.Weight.Normal)
        p.setFont(font)
        p.setPen(QColor("#516373"))
        if self.kind == "Utilities":
            # This section mixes assembly and analysis documents.
            suffix = self.sample.path.suffix
            p.drawText(self.width() - p.fontMetrics().horizontalAdvance(suffix) - 14,
                       self.height() - 31, suffix)
        text = p.fontMetrics().elidedText(self.sample.description, Qt.TextElideMode.ElideRight, self.width() - 26)
        p.drawText(14, self.height() - 13, text)
        p.setClipping(False)
        p.setPen(QPen(QColor("#00978d" if highlight else "#d4dfe5"), 2 if highlight else 1))
        p.drawPath(path)
        p.end()


class SampleGallery(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("Samples")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setObjectName("sampleGallery")
        self.setStyleSheet("""
            #sampleGallery, #sampleGrid, QScrollArea { background: #f2f5f7; }
            QLabel { color: #526374; font-size: 12px; }
            QLabel#heading { color: #213347; font-size: 17px; font-weight: 600; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        scroller = QScrollArea()
        scroller.setWidgetResizable(True)
        scroller.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(scroller)
        grid = QWidget()
        grid.setObjectName("sampleGrid")
        scroller.setWidget(grid)
        cards = QGridLayout(grid)
        cards.setContentsMargins(20, 12, 20, 4)
        cards.setSpacing(12)
        for col in range(3):
            cards.setColumnStretch(col, 1)
        row = 0
        for kind, name, items in (("Part", "Parts", PARTS),
                                  ("Product", "Products", PRODUCTS),
                                  ("Simulation", "Simulation", SIMULATIONS),
                                  ("Python Scripts", "Python Scripts", PYTHON_SCRIPTS),
                                  ("Markdown", "Markdown", MARKDOWN),
                                  ("Utilities", "Utilities", UTILITIES)):
            heading = QHBoxLayout()
            badge = QLabel()
            badge.setPixmap(_icon(kind).pixmap(22, 22))
            heading.addWidget(badge)
            title = QLabel(name)
            title.setObjectName("heading")
            heading.addWidget(title)
            heading.addWidget(QLabel("Camera Paths" if kind == "Utilities" else items[0].path.suffix))
            heading.addStretch()
            cards.addLayout(heading, row, 0, 1, 3)
            for index, item in enumerate(items):
                card = SampleCard(item, kind, 172)
                card.clicked.connect(lambda checked=False, path=item.path: self._choose(path))
                cards.addWidget(card, row + 1 + index // 3, index % 3)
            row += 1 + (len(items) + 2) // 3
        cards.setRowStretch(cards.rowCount(), 1)
        footer = QHBoxLayout()
        footer.setContentsMargins(20, 2, 20, 14)
        footer.addWidget(QLabel("Select a sample to open an independent, editable copy."))
        footer.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        footer.addWidget(buttons)
        layout.addLayout(footer)
        screen = window.screen().availableGeometry()
        self.resize(min(936, screen.width() - 36), min(cards.sizeHint().height() + 60, screen.height() - 68))

    def _choose(self, path):
        self.accept()
        self.parentWidget().files.open_paths([path])
