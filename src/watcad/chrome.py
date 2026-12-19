"""Compact tool icons and a transparent specification tree over the scene."""

from PySide6.QtCore import QByteArray, QPoint, QRect, QTimer, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QToolButton, QTreeWidget,
)


def tool_icon(name):
    shapes = {
        "Body": '<path d="M4 10 16 4 28 10 16 16Z" fill="#cdf3d0"/><path d="M4 10v13l12 6V16Z" fill="#6fbe99"/><path d="M16 16v13l12-6V10Z" fill="#399374"/><path d="M24 2v10M19 7h10" stroke="#f7fcff" stroke-width="4"/><path d="M24 2v10M19 7h10" stroke="#256187" stroke-width="2"/>',
        "Sketch": '<path d="M5 7h20v19H5z" fill="#faf2ba"/><path d="m11 23 13-17 3 3-13 17-4 1z" fill="#df934b"/>',
        "Rectangle": '<path d="M5 8h22v17H5z" fill="none"/><path d="M5 21h4v4" fill="none"/>',
        "Circle": '<circle cx="16" cy="16" r="11" fill="none"/><path d="M13 16h6m-3-3v6"/>',
        "Profile": '<path d="M4 24 9 6 22 8 28 20 17 27z" fill="none"/>',
        "Point": '<circle cx="16" cy="16" r="4" fill="#e8bd69"/><path d="M16 5v6m0 10v6M5 16h6m10 0h6"/>',
        "Line": '<path d="m5 26 22-20"/><circle cx="5" cy="26" r="2" fill="#e8bd69"/><circle cx="27" cy="6" r="2" fill="#e8bd69"/>',
        "Arc": '<path d="M5 25A17 17 0 0 1 27 6" fill="none"/><circle cx="5" cy="25" r="2"/><circle cx="27" cy="6" r="2"/>',
        "Geometry": '<path d="M3 26 12 5 26 26Z" fill="#faf2ba"/><circle cx="22" cy="11" r="7" fill="#d6e7f6"/>',
        "Constraints": '<path d="M4 10h24M4 23h24M12 6l-5 8m18 5-5 8" fill="none" stroke-width="2.5"/>',
        "Dimension": '<path d="M6 5v23m20-23v23M6 13h20m-15-3-5 3 5 3m10-6 5 3-5 3" fill="none"/>',
        "Operations": '<path d="m7 5 18 22m0-22L7 27"/><circle cx="7" cy="25" r="4" fill="#d6e7f6"/><circle cx="25" cy="25" r="4" fill="#d6e7f6"/>',
        "Trim": '<path d="M3 16h9m8 0h9M12 6l8 20" fill="none"/><path d="M12 16h8" stroke="#b74739" stroke-width="3"/>',
        "Axis": '<path d="M16 3v5m0 3v10m0 3v5M3 16h5m3 0h10m3 0h5" fill="none"/>',
        "SketchBasedFeatures": (
            '<path d="m3 17 12-7 15 7-12 8z" fill="#bde3fa"/>'
            '<path d="m9 7 8-4 10 5v10l-8 5-10-5z" fill="#e8bd69"/>'
            '<path d="m9 7 10 5 8-4-10-5z" fill="#ffdf93"/>'
            '<path d="M19 12v11M4 18l14 8 11-7" fill="none" stroke="#226aa2" stroke-dasharray="3 2"/>'
            '<path d="M2 30v-8l8 8Z" fill="#23394b" stroke="none"/>'
        ),
        "Pad": '<path d="m5 12 8-7 15 5v14l-8 5-15-5z" fill="#e8bd69"/><path d="m5 12 15 5 8-7m-8 7v12" fill="none"/>',
        "Pocket": '<path d="m4 11 9-6 15 5v15l-8 4-16-5z" fill="#d2c5a2"/><path d="m9 13 6-4 7 3-6 4z" fill="#345c7b"/>',
        "Shaft": '<path d="M9 8q14-8 14 7v9q-9 8-14 0z" fill="#e8bd69"/><path d="M16 2v28M3 15q0-10 8-11" fill="none"/>',
        "Groove": '<path d="M8 6q15-5 16 2v18q-8 6-16 0z" fill="#d2c5a2"/><path d="M8 14q9 5 16 0v5q-8 5-16 0z" fill="#345c7b"/>',
        "Exit": '<path d="M5 5h14v22H5z" fill="#eddfb8"/><path d="M13 16h15m-6-6 6 6-6 6" fill="none"/>',
        "Select": '<path d="m7 3 19 17-10 1-5 9z" fill="#faf2ba"/>',
        "Cancel": '<path d="m7 7 18 18m0-18L7 25" stroke="#b74739" stroke-width="4"/>',
    }
    body = shapes.get(name, '<path d="M5 5h22v22H5z" fill="#c9d6e1"/>')
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><g stroke="#273a4a" stroke-width="1.7" stroke-linejoin="round">{body}</g></svg>'
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    return QIcon(pixmap)


class ToolPalette(QFrame):
    """A row of commands that opens to the left of a right-hand toolbar."""

    def __init__(self, opener):
        super().__init__(opener, Qt.WindowType.Popup)
        self.opener = opener
        opener.setCheckable(True)
        opener.clicked.connect(self._toggle)
        self.setObjectName("ToolPalette")
        self.setStyleSheet("""
            QFrame#ToolPalette { background: #d6dbe2; border: 1px solid #8997a8; }
            QToolButton { padding: 1px; }
            QToolButton:hover { background: #edf2f7; border-color: #8b9daf; }
            QToolButton:pressed { background: #bcd7ed; border-color: #567c9e; }
        """)
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(0)

    def add_command(self, action):
        button = QToolButton(self)
        button.setDefaultAction(action)
        button.setIconSize(self.opener.iconSize())
        button.setFixedSize(button.iconSize().width() + 6, button.iconSize().height() + 8)
        button.setAccessibleName(action.text())
        self.layout().addWidget(button)
        # Release the popup's input grab before opening a definition panel.
        action.triggered.connect(self.hide)

    def _toggle(self, checked):
        if not checked:
            self.hide()
            return
        self.adjustSize()
        origin = self.opener.mapToGlobal(QPoint(0, 0))
        center = self.opener.mapToGlobal(self.opener.rect().center())
        screen = (QApplication.screenAt(center) or self.opener.screen()).availableGeometry()
        x = origin.x() - self.width()
        y = origin.y() + (self.opener.height() - self.height()) // 2
        self.move(max(screen.left(), min(x, screen.right() + 1 - self.width())),
                  max(screen.top(), min(y, screen.bottom() + 1 - self.height())))
        self.show()

    def mousePressEvent(self, event):
        if not self.rect().contains(event.position().toPoint()):
            # A dismissing click must not reopen the palette or select a face.
            self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
            self.hide()
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    def hideEvent(self, event):
        self.opener.setChecked(False)
        super().hideEvent(event)


class TreeTextDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        option = QStyleOptionViewItem(option)
        self.initStyleOption(option, index)
        style = option.widget.style() if option.widget else QApplication.style()
        rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, option, option.widget)
        text, option.text = option.text, ""
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, option, painter, option.widget)
        path = QPainterPath()
        baseline = rect.y() + (rect.height() - option.fontMetrics.height()) / 2 + option.fontMetrics.ascent()
        path.addText(rect.x(), baseline, option.font, text)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.strokePath(path, QPen(QColor("#24374a"), 2))
        brush = index.data(Qt.ItemDataRole.ForegroundRole)
        selected = option.state & QStyle.StateFlag.State_Selected
        color = "#fff2b6" if selected else "#edf3fa"
        tree = self.parent()
        if not selected and tree.preselected and index.data(Qt.ItemDataRole.UserRole) == tree.preselected:
            color = tree.preselection_color
        if brush and not selected and tree.preselected != index.data(Qt.ItemDataRole.UserRole):
            color = brush.color()
        painter.fillPath(path, QColor(color))
        # The outline delegate draws paths, so Qt does not draw font underlines.
        if option.font.underline():
            painter.setPen(QPen(QColor(color), 1.5))
            painter.drawLine(rect.x(), round(baseline + 3),
                             rect.x() + option.fontMetrics.horizontalAdvance(text), round(baseline + 3))
        painter.restore()


class SpecificationTree(QTreeWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.preselected = self.preselection_color = None
        self.setHeaderHidden(True)
        self.setItemDelegate(TreeTextDelegate(self))
        self.setFrameShape(QTreeWidget.Shape.NoFrame)
        self.setIndentation(19)
        self.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("""
            QTreeWidget { background: transparent; color: #edf3fa; border: none; font-size: 13px; }
            QTreeWidget::item { min-height: 23px; padding-right: 5px; }
            QTreeWidget::item:selected { background: rgba(71, 119, 169, 145); color: #fff2b6; }
            QTreeWidget::item:hover { background: rgba(92, 134, 175, 65); }
            QTreeWidget::branch { background: transparent; }
            QScrollBar:vertical { background: rgba(20, 35, 54, 80); width: 8px; }
            QScrollBar::handle:vertical { background: #a4b8ca; min-height: 20px; }
        """)
        self.expanded.connect(self.schedule_mask)
        self.collapsed.connect(self.schedule_mask)

    def set_preselection(self, key, color=None):
        """Tint a linked row without selecting it or expanding its ancestors."""
        self.preselected, self.preselection_color = key, color
        self.viewport().update()

    def schedule_mask(self):
        # The tree may be destroyed before the queued layout pass runs.
        QTimer.singleShot(0, self, self.update_mask)

    def update_mask(self):
        # Only rows and scrollbars receive input. Empty transparent space
        # belongs to the underlying OpenGL widget, including its drag gestures.
        region = QRegion()
        iterator = self.invisibleRootItem()
        def visit(parent, depth):
            nonlocal region
            for index in range(parent.childCount()):
                item = parent.child(index)
                rect = self.visualItemRect(item)
                if rect.isValid():
                    width = min(self.width(), depth * 19 + self.fontMetrics().horizontalAdvance(item.text(0)) + 48)
                    region |= QRegion(QRect(0, rect.y(), width, rect.height()))
                if item.isExpanded():
                    visit(item, depth + 1)
        visit(iterator, 1)
        if self.verticalScrollBar().isVisible():
            bar = self.verticalScrollBar()
            region |= QRegion(QRect(bar.mapTo(self, QPoint()), bar.size()))
        self.setMask(region)

    def drawBranches(self, painter, rect, index):
        if self.model().hasChildren(index):
            x, y = rect.right() - 9, rect.center().y()
            path = QPainterPath()
            if self.isExpanded(index):
                path.moveTo(x - 4, y - 2); path.lineTo(x + 4, y - 2); path.lineTo(x, y + 3)
            else:
                path.moveTo(x - 2, y - 4); path.lineTo(x + 3, y); path.lineTo(x - 2, y + 4)
            path.closeSubpath()
            painter.fillPath(path, QColor("#dce7f1"))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.schedule_mask()

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self.schedule_mask()
