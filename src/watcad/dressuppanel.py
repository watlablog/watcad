"""Edge fillet and chamfer definitions and their temporary 3D guides."""

import math
import sys

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
    QListWidget, QPushButton, QRadioButton, QStyleOptionButton, QVBoxLayout, QWidget,
)

from .dressup import distances
from .featureview import _label_rect
from .panels import number
from .sketchcanvas import HOVER, SELECTED
from .viewport import AXES_VIEWPORT


class _ConfirmButton(QPushButton):
    def initStyleOption(self, option):
        super().initStyleOption(option)
        # macOS can paint a white default label on a white button while
        # picking in the viewport. Change only the paint hint, keeping Enter.
        if sys.platform == "darwin" and QApplication.activeWindow() is not self.window():
            option.features &= ~QStyleOptionButton.ButtonFeature.DefaultButton


class DressUpPanel(QDialog):
    """Only the explicit targets are editable. Derived edges follow propagation."""

    parameters_changed = Signal()
    evaluate_requested = Signal(bool)
    solution_chosen = Signal()
    cancel_requested = Signal()

    def __init__(self, feature, parent, *, skipped=""):
        super().__init__(parent, Qt.WindowType.Tool)
        self.feature = feature
        self.chamfer = feature["kind"] == "Chamfer"
        self._busy = self._valid = False
        self._beta = 90.
        self.setWindowTitle("Chamfer Definition" if self.chamfer else "Edge Fillet Definition")
        layout = QVBoxLayout(self)
        layout.setSpacing(7)
        self.inputs = QWidget()
        fields = QVBoxLayout(self.inputs)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.setSpacing(7)
        layout.addWidget(self.inputs)
        self._form = form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        fields.addLayout(form)
        self.body_label = QLabel(parent.history.document.body(feature["body_id"])["name"])
        form.addRow("Target body", self.body_label)

        def dimension(label, key, default, maximum=1e6):
            widget = number(positive=True, maximum=maximum)
            if key != "angle":
                widget.setMinimum(.00008)
            widget.setValue(feature.get(key, default))
            widget.setKeyboardTracking(True)
            widget.setSuffix("°" if key == "angle" else " mm")
            widget.setAccessibleName(label)
            widget.valueChanged.connect(lambda value: self._change(key, value))
            form.addRow(label, widget)
            return widget

        if self.chamfer:
            self.mode = QComboBox()
            self.mode.addItem("Length 1 / Angle", "angle")
            self.mode.addItem("Length 1 / Length 2", "lengths")
            self.mode.setCurrentIndex(self.mode.findData(feature["mode"]))
            form.addRow("Mode", self.mode)
            self.length1 = dimension("Length 1", "length1", 1.)
            self.angle = dimension("Angle", "angle", 45., 179.9999)
            self.length2 = dimension("Length 2", "length2", 1.)
            self._show_mode()
            self.mode.currentIndexChanged.connect(self._convert)
        else:
            self.radius = dimension("Radius", "radius", 1.)

        self.propagation = QComboBox()
        self.propagation.addItem("Tangency", True)
        self.propagation.addItem("Selected Only", False)
        self.propagation.setCurrentIndex(0 if feature["tangent"] else 1)
        self.propagation.currentIndexChanged.connect(
            lambda: self._change("tangent", self.propagation.currentData()))
        form.addRow("Propagation", self.propagation)

        self.summary = QLabel("Objects to chamfer" if self.chamfer else "Objects to fillet")
        self.summary.setStyleSheet("font-weight: 600;")
        fields.addWidget(self.summary)
        self.targets = QListWidget()
        self.targets.setAccessibleName("Selected objects")
        self.targets.setAlternatingRowColors(True)
        self.targets.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.targets.setFixedHeight(72)
        self.targets.itemSelectionChanged.connect(self._sync_enabled)
        fields.addWidget(self.targets)

        def button(row, label, callback, *, primary=False):
            widget = _ConfirmButton(label) if primary else QPushButton(label)
            widget.setAutoDefault(False)
            widget.clicked.connect(callback)
            row.addWidget(widget)
            return widget

        controls = QHBoxLayout()
        fields.addLayout(controls)
        self.remove = button(controls, "Remove", self._remove)
        self.clear = button(controls, "Clear", self._clear)
        if self.chamfer:
            self.reverse = button(controls, "Reverse", lambda checked: self._change("reverse", checked))
            self.reverse.setCheckable(True)
            self.reverse.setChecked(feature["reverse"])
            self.reverse.setToolTip("Reverse all edges")

        self.hint = QLabel("Face angles differ. Switching modes uses the first edge.")
        self.hint.setWordWrap(True)
        self.hint.hide()
        fields.addWidget(self.hint)
        # Exclusions from the initial selection are informational. Only
        # validation of the retained targets may disable Preview and OK.
        self.skipped = QLabel(skipped)
        self.skipped.setTextFormat(Qt.TextFormat.PlainText)
        self.skipped.setWordWrap(True)
        fields.addWidget(self.skipped)
        self.skipped.setVisible(bool(skipped))
        self.solutions = QGroupBox("Available solutions")
        self.solution_rows = QVBoxLayout(self.solutions)
        self.solution_buttons = {}
        self.solutions.hide()
        fields.addWidget(self.solutions)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #b43628;")
        layout.addWidget(self.error)
        self.preview_status = QLabel("Preview active")
        self.preview_status.setStyleSheet(
            "background: #ffdfaa; color: #723907; font-weight: 600; border-radius: 3px; padding: 0 6px;")
        self.preview_status.hide()
        layout.addWidget(self.preview_status, 0, Qt.AlignmentFlag.AlignLeft)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.ok = button(row, "OK", lambda: self.evaluate_requested.emit(True), primary=True)
        self.preview = button(row, "Exit Preview", lambda: self.evaluate_requested.emit(False))
        self.cancel = button(row, "Cancel", self.reject)
        # Reserve the longer preview caption up front, including native
        # button margins, so switching modes never shifts the controls.
        self.setFixedWidth(max(304, self.minimumSizeHint().width()))
        self.preview.setText("Preview")
        self.ok.setDefault(True)
        self._sync_enabled()

    def _show_mode(self):
        angle = self.mode.currentData() == "angle"
        self._form.setRowVisible(self.angle, angle)
        self._form.setRowVisible(self.length2, not angle)

    def _convert(self):
        mode = self.mode.currentData()
        # Convert before changing the interpretation of the previous values.
        try:
            _, length2, angle = distances(self.feature, self._beta)
        except ValueError:
            # Allow recovery from invalid inputs using the other mode.
            pass
        else:
            key, value = ("angle", angle) if mode == "angle" else ("length2", length2)
            widget = getattr(self, key)
            with QSignalBlocker(widget):
                widget.setValue(value)
            self.feature[key] = widget.value()
        self._show_mode()
        self._change("mode", mode)

    def _change(self, key, value):
        self.feature[key] = value
        self.parameters_changed.emit()

    def set_solutions(self, options=()):
        for button in self.solution_buttons.values():
            self.solution_rows.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.solution_buttons.clear()
        if options:
            original = {key: self.feature[key] for key in ("radius", "tangent")}

            def choose(option):
                # Each candidate was tested independently on the failed input.
                # Changing choices must never combine two untested changes.
                self.feature.update(original)
                self.feature[option.field] = option.value
                with QSignalBlocker(self.radius), QSignalBlocker(self.propagation):
                    self.radius.setValue(self.feature["radius"])
                    self.propagation.setCurrentIndex(self.propagation.findData(self.feature["tangent"]))
                self.solution_chosen.emit()

            for option in options:
                button = QRadioButton(option.label)
                button.clicked.connect(lambda checked, opt=option: choose(opt))
                self.solution_rows.addWidget(button)
                self.solution_buttons[option.field] = button
        self.solutions.setVisible(bool(options))
        self._sync_enabled()

    def flip_edge(self, key):
        flipped = self.feature["flipped"]
        if key in flipped:
            flipped.remove(key)
        else:
            flipped.append(key)
        self.parameters_changed.emit()

    def _remove(self):
        targets = self.feature["targets"]
        for row in sorted((i.row() for i in self.targets.selectedIndexes()), reverse=True):
            del targets[row]
        self.parameters_changed.emit()

    def _clear(self):
        self.feature["targets"].clear()
        if self.chamfer:
            self.feature["flipped"].clear()
        self.parameters_changed.emit()

    def refresh(self, snapshot, edges, error=""):
        self._valid = bool(edges and self.feature["targets"] and not error)
        self.error.setText(error)
        count = len(edges)
        detail = (f"{count} {'edge' if count == 1 else 'edges'}" if count
                  else f"{len(self.feature['targets'])} selected")
        self.summary.setText(f"Objects to {'chamfer' if self.chamfer else 'fillet'}    ·    {detail}")
        if edges:
            self._beta = edges[0]["beta"]
        elif not self.feature["targets"]:
            self._beta = 90.
        self.hint.setVisible(self.chamfer and any(
            not math.isclose(e["beta"], self._beta, abs_tol=1e-5) for e in edges))
        indices = {key: i for kind in ("face", "edge")
                   for i, key in enumerate(snapshot["topology_keys"][kind]) if key}
        selected = {item.data(Qt.ItemDataRole.UserRole) for item in self.targets.selectedItems()}
        with QSignalBlocker(self.targets):
            self.targets.clear()
            for target in self.feature["targets"]:
                key = target["key"]
                index = indices.get(key)
                title = key[0].title()
                label = f"{title} {index+1}" if index is not None else f"{title} (missing)"
                if key[0] == "edge":
                    label += "   ·   " + key[2].title()
                self.targets.addItem(label)
                row = self.targets.item(self.targets.count()-1)
                row.setData(Qt.ItemDataRole.UserRole, key)
                row.setSelected(key in selected)
        self._sync_enabled()
        self.adjustSize()

    def _sync_enabled(self):
        self.inputs.setEnabled(not self._busy)
        self.remove.setEnabled(bool(self.targets.selectedItems()))
        self.clear.setEnabled(bool(self.feature["targets"]))
        ready = not self.solution_buttons or any(b.isChecked() for b in self.solution_buttons.values())
        self.ok.setEnabled(self._valid and not self._busy and ready)
        self.preview.setEnabled(self._valid and not self._busy and ready)

    def set_busy(self, busy):
        self._busy = busy
        self._sync_enabled()

    def set_preview(self, active):
        if active == (not self.preview_status.isHidden()):
            return
        self.preview.setText("Exit Preview" if active else "Preview")
        self.preview_status.setVisible(active)
        self.error.setVisible(not active)
        self.adjustSize()

    def reject(self):
        self.cancel_requested.emit()

    def closeEvent(self, event):
        event.ignore()
        self.reject()


def _mm(value):
    return f"{value:.6f}".rstrip("0").rstrip(".")


class DressUpOverlay(QWidget):
    """Project the selected edges and clickable first-side arrows over the solid."""

    def __init__(self, window):
        super().__init__(window.viewport)
        self.owner, self.view, self.panel = window, window.viewport, window.panel
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._track_camera)
        self.hovered = None
        self.clear()

    def clear(self):
        self.timer.stop()
        self.clear_hover()
        self.edges = {}
        self.failed = set()
        self.arrows = {}
        self.dimension_text = ""
        self.hide()

    def closeEvent(self, event):
        self.clear()
        super().closeEvent(event)

    def refresh(self, edges):
        self.clear()
        if not edges or self.view.data is None:
            return
        self.edges = {e["key"]: e for e in edges}
        self._camera_key = None
        self._track_camera()
        self.show()
        self.timer.start(16)

    def _track_camera(self):
        view = self.view
        key = (view.camera.GetMTime(), view.size(), self.panel.frameGeometry(), view.mapToGlobal(view.rect().topLeft()))
        if key == self._camera_key or min(view.render_window.GetSize()) <= 0:
            return
        self._camera_key = key
        self.setGeometry(view.rect())
        self.clear_hover()
        # As in the sweep guides, the viewport uses a parallel projection.
        zero = np.array(view.qt_position((0, 0, 0)))
        basis = np.array([view.qt_position(axis) for axis in np.eye(3)]) - zero
        self._curves, self._sections, self.arrows = {}, [], {}
        self._anchors, self._end_on = {}, {}
        for key, edge in self.edges.items():
            curve = view.data.edges[edge["index"]]
            self._curves[key] = zero + curve @ basis
            origin = zero + np.asarray(edge["origin"]) @ basis
            if not self.panel.chamfer:
                self._anchors[key] = origin
                continue
            u, v = np.asarray(edge["u"]), np.asarray(edge["v"])
            delta = u @ basis
            length = np.linalg.norm(delta)
            if length * 2 * view.camera.parallel_scale / max(1, view.height()) < .08:
                # Use a dot / cross at the end of a leader when looking along
                # the first face. Keep the edge itself free for object picking.
                self._end_on[key] = u @ view.camera.direction > 0
                delta = np.array([1., -1.]) / math.sqrt(2)
            else:
                delta /= length
            tip = origin + 40 * delta
            for arrow in self.arrows.values():
                if math.dist(tip, arrow[1]) < 19:
                    tip += 22 * delta
            self.arrows[key] = (origin, tip)
            self._anchors[key] = tip
            # Invalid dimensions still have a selectable first side, but no
            # physical section to draw until both setbacks can be computed.
            if "d1" in edge and "d2" in edge:
                self._sections.append(origin + np.array([edge["d1"]*u, edge["d2"]*v]) @ basis)
        self.update()

    def hit(self, x, y):
        if self.isHidden() or self.owner.busy or self.view.navigating:
            return None
        self._track_camera()
        if not self.arrows:
            return None
        key = min(self.arrows, key=lambda k: math.dist((x, y), self.arrows[k][1]))
        return key if math.dist((x, y), self.arrows[key][1]) <= 11 else None

    def clear_hover(self):
        if self.hovered is not None:
            self.hovered = None
            self.view.set_tool_cursor(None)
            self.owner.hint(self, None)
            self.update()

    def hover(self, x, y):
        key = self.hit(x, y)
        if key != self.hovered:
            self.clear_hover()
            if key is not None:
                self.hovered = key
                self.view.set_tool_cursor(Qt.CursorShape.PointingHandCursor)
                self.owner.hint(self, "Click to reverse this edge only.")
                self.update()
        return key is not None

    def click(self, x, y):
        key = self.hit(x, y)
        if key is None:
            return False
        self.clear_hover()
        self.panel.flip_edge(key)
        return True

    def _draw_arrow(self, painter, key, origin, tip):
        color = QColor(HOVER if key == self.hovered else SELECTED)
        painter.setPen(QPen(QColor("#18304c"), 4.5))
        painter.drawLine(QPointF(*origin), QPointF(*tip))
        painter.setPen(QPen(color, 2.2))
        painter.drawLine(QPointF(*origin), QPointF(*tip))
        if key in self._end_on:
            painter.setBrush(QColor("#18304c"))
            painter.drawEllipse(QPointF(*tip), 9, 9)
            if self._end_on[key]:
                for side in (-1, 1):
                    offset = np.array([4, side*4])
                    painter.drawLine(QPointF(*(tip-offset)), QPointF(*(tip+offset)))
            else:
                painter.setBrush(color)
                painter.drawEllipse(QPointF(*tip), 3, 3)
        else:
            u = (tip-origin)/math.dist(origin, tip)
            side = 6*np.array([-u[1], u[0]])
            base = tip - 12*u
            painter.setPen(QPen(QColor("#18304c"), 1.3))
            painter.setBrush(color)
            painter.drawPolygon(QPolygonF([QPointF(*p) for p in (tip + 3*u, base-side, base+side)]))

    def _draw_dimension(self, painter):
        feature = self.panel.feature
        if self.panel.chamfer:
            extra = (_mm(feature["angle"]) + "°" if feature["mode"] == "angle"
                     else _mm(feature["length2"]) + " mm")
            self.dimension_text = _mm(feature["length1"]) + " mm × " + extra
        else:
            self.dimension_text = "R" + _mm(feature["radius"]) + " mm"
        point = self._anchors[self.hovered or next(iter(self.edges))]
        frame = self.panel.frameGeometry()
        frame.moveTopLeft(self.mapFromGlobal(frame.topLeft()))
        x, y, _, _ = AXES_VIEWPORT
        obstacles = [QRectF(frame.adjusted(-8, -8, 8, 8)),
                     QRectF(x*self.width(), 0, (1-x)*self.width(), (1-y)*self.height())]
        if self.owner.tree.isVisible():
            tree = self.owner.tree
            obstacles.append(QRectF(tree.mask().boundingRect().translated(tree.pos())))
        for a, b in self.arrows.values():
            obstacles.append(QRectF(QPointF(*a), QPointF(*b)).normalized().adjusted(-7, -7, 7, 7))
        metrics = painter.fontMetrics()
        box = _label_rect(point, metrics.horizontalAdvance(self.dimension_text)+16, metrics.height()+8,
                          QRectF(self.rect()), obstacles)
        if box is not None:
            painter.setPen(QPen(QColor(SELECTED), 1))
            if not self.panel.chamfer:
                painter.drawLine(QPointF(*point), box.center())
            painter.setBrush(QColor(11, 31, 52, 230))
            painter.drawRoundedRect(box, 4, 4)
            painter.setPen(QColor("#fff2dc"))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, self.dimension_text)

    def paintEvent(self, event):
        if not self.edges or self._camera_key is None:
            return
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(SELECTED), 3))
            for curve in self._curves.values():
                painter.drawPolyline(QPolygonF([QPointF(*p) for p in curve]))
            for key in self.failed:
                line = QPolygonF([QPointF(*p) for p in self._curves[key]])
                painter.setPen(QPen(QColor("#fff2e1"), 7))
                painter.drawPolyline(line)
                painter.setPen(QPen(QColor("#cf2b25"), 4))
                painter.drawPolyline(line)
            painter.setPen(QPen(QColor("#fff5cb"), 2, Qt.PenStyle.DashLine))
            for section in self._sections:
                painter.drawLine(QPointF(*section[0]), QPointF(*section[1]))
            for key, (origin, tip) in self.arrows.items():
                self._draw_arrow(painter, key, origin, tip)
            self._draw_dimension(painter)
