"""Modeless feature definitions. Selection and parameter edits stay in the draft."""

from copy import deepcopy
import sys

from PySide6.QtCore import QPoint, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLayout, QMenu, QPushButton, QStyle,
    QStyleOptionButton, QStyleOptionComboBox, QVBoxLayout,
)

from .limits import SIDES
from .references import PLANES, default_axis, feature_reference, object_name, reference_name


_CHECKED_STYLE = """
    QPushButton:checked {background: #dbeafa; color: #12466d; border: 1px solid #6993b6;
        padding: 4px; border-radius: 4px;}
"""


class _ConfirmButton(QPushButton):
    def initStyleOption(self, option):
        super().initStyleOption(option)
        # macOS can paint a white default label on a white button while
        # picking in the viewport. Change only the paint hint, keeping Enter.
        if sys.platform == "darwin" and QApplication.activeWindow() is not self.window():
            option.features &= ~QStyleOptionButton.ButtonFeature.DefaultButton


def panel_button(row, label, callback, *, primary=False, checkable=False):
    widget = _ConfirmButton(label) if primary else QPushButton(label)
    widget.setAutoDefault(False)
    if checkable:
        widget.setCheckable(True)
        widget.setStyleSheet(_CHECKED_STYLE)
    widget.clicked.connect(callback)
    row.addWidget(widget)
    if primary:
        widget.setDefault(True)
    return widget


def number(value=0, positive=False, maximum=1e6):
    widget = QDoubleSpinBox()
    widget.setDecimals(6)
    widget.setRange(.0001 if positive else -1e6, maximum)
    widget.setValue(value)
    widget.setKeyboardTracking(False)
    return widget


class SelectionField(QComboBox):
    """A click arms 3D picking. The arrow opens the field's choices."""

    pick_requested = Signal()

    def __init__(self, parent, *, reference=False):
        super().__init__(parent)
        self.menu = QMenu(self) if reference else None
        if self.menu:
            self.menu.setToolTipsVisible(True)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(12)
        self.setAccessibleDescription("Click to select geometry. Right-click for reference options.")

    def showPopup(self):
        if self.menu:
            self.menu.popup(self.mapToGlobal(QPoint(0, self.height())))
        else:
            super().showPopup()

    def contextMenuEvent(self, event):
        if self.menu is None:
            self.showPopup()
        elif not self.menu.isVisible():
            self.menu.popup(event.globalPos())
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton and self.menu is not None:
            self.menu.popup(event.globalPosition().toPoint())
        elif event.button() == Qt.MouseButton.LeftButton:
            option = QStyleOptionComboBox()
            self.initStyleOption(option)
            arrow = self.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, option,
                                                QStyle.SubControl.SC_ComboBoxArrow, self)
            if arrow.contains(event.position().toPoint()):
                self.showPopup()
            else:
                self.pick_requested.emit()
        event.accept()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_F4):
            self.showPopup()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.pick_requested.emit()
        elif self.menu is None or event.key() == Qt.Key.Key_Escape:
            super().keyPressEvent(event)
        else:
            # QComboBox's type-ahead would bypass disabled reference options.
            event.ignore()

    def wheelEvent(self, event):
        # Do not switch the chosen axis while scrolling over the dialog.
        event.ignore()


class LimitFields:
    """Keep an inactive side's inputs local to the open editor."""

    def __init__(self, panel, form, side, initial, earlier):
        self.side = side
        self.type = QComboBox()
        self.type.setAccessibleName(f"{side.title()} Limit Type")
        self.type.addItems(["Length", "To Plane"])
        if panel._allow_through_all or initial.get("through_all"):
            self.type.addItem("Through All")
        self.length = number(initial.get("length", 10.), True)
        self.length.setSuffix(" mm")
        self.plane = SelectionField(panel)
        self.plane.setAccessibleName(f"{side.title()} Limit Plane")
        self.plane.addItem("Select a plane…", None)
        for name in PLANES:
            self.plane.addItem(name + " plane", {"plane": name})
        for obj in panel.document.geometry_features:
            if obj["kind"] == "Plane" and obj["id"] in earlier:
                self.plane.addItem(obj["name"], {"geometry": obj["id"]})
        self.support = None
        if "limit_plane" in initial:
            self.type.setCurrentText("To Plane")
            self.set_plane(panel.document, initial["limit_plane"])
        elif initial.get("through_all"):
            self.type.setCurrentText("Through All")
        form.addRow("Type", self.type)
        form.addRow("Length", self.length)
        form.addRow("Plane", self.plane)
        self.type.currentTextChanged.connect(lambda: panel.limit_changed(side))
        self.length.valueChanged.connect(lambda: panel.limit_changed(side))
        self.plane.pick_requested.connect(lambda: panel.set_target(side))
        self.plane.activated.connect(lambda i: panel.select_plane(side, self.plane.itemData(i)))

    def set_plane(self, document, ref):
        self.support = deepcopy(ref)
        index = next((i for i in range(self.plane.count()) if self.plane.itemData(i) == ref), -1)
        if index < 0:
            if "isolated" in ref:
                label = "Isolated plane"
            elif "feature" in ref:
                label = reference_name(document, dict(ref, kind="face"))
            else:
                label = document.geometry(ref["geometry"])["name"]
            self.plane.addItem(label, ref)
            index = self.plane.count() - 1
        self.plane.setCurrentIndex(index)
        self.plane.setToolTip(self.plane.currentText())

    def sync(self, busy):
        self.type.setEnabled(not busy)
        self.length.setEnabled(not busy and self.type.currentText() == "Length")
        self.plane.setEnabled(not busy and self.type.currentText() == "To Plane")

    def values(self):
        mode = self.type.currentText()
        values = dict(length=self.length.value(), through_all=mode == "Through All")
        if mode == "To Plane":
            if not self.support:
                raise ValueError(f"{self.side.title()} Limit: Select a plane or a planar face.")
            values["limit_plane"] = deepcopy(self.support)
        return values


class FeaturePanel(QDialog):
    evaluate_requested = Signal(bool)
    cancel_requested = Signal()
    parameters_changed = Signal()
    target_changed = Signal(str)

    def __init__(self, document, feature, parent):
        super().__init__(parent, Qt.WindowType.Tool)
        kind = feature["kind"]
        self.setWindowTitle(f"{kind} Definition")
        self.document = document
        self.feature = deepcopy(feature)
        self.linear = kind in ("Pad", "Pocket")
        self._target_name = "direction" if self.linear else "axis"
        self._field_name = self._target_name + "_ref"
        self._reference = feature_reference(document, self.feature)
        self.target = ""
        self._busy = False
        self._disabled_axes = {}
        self._validation_error = ""
        self.validate = None
        self.check_plane = None
        self.setStyleSheet("""
            QGroupBox {font-weight: 600; padding-top: 8px;}
            QComboBox[armed="true"] {background-color: #2163a9; color: white;
                border: 1px solid #134780; border-radius: 3px; padding: 3px;}
        """ + _CHECKED_STYLE)
        columns = QHBoxLayout(self)
        columns.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        layout = QVBoxLayout()
        self.main_column = layout
        columns.addLayout(layout)

        def group(title, column=layout):
            box = QGroupBox(title)
            box.setFixedWidth(308)
            column.addWidget(box)
            form = QFormLayout(box)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            return form

        limits = group("First Limit" if self.linear else "Limits")
        self.angle = number(feature["angle"], True, 360)
        self.angle.setSuffix(" deg")
        self._allow_through_all = document.can_use_through_all(feature)
        earlier = document.predecessors(feature)
        self.limits = {}
        if self.linear:
            self.first = self.limits["first"] = LimitFields(self, limits, "first", feature, earlier)
            self.length = self.first.length
        else:
            limits.addRow("Angle", self.angle)

        self.sketch = SelectionField(self)
        self.sketch.setAccessibleName("Profile")
        self.sketch.setToolTip("Click to select a sketch in 3D or use the arrow for a list.")
        self.sketch.addItem("Select a sketch…", None)
        # The input profile belongs to the target body. Direction and axis
        # picks may use any sketch that existed before this feature.
        body_id = feature.get("body_id", 0)
        self._line_sources = [s for s in document.sketches if s["id"] in earlier]
        for sketch in self._line_sources:
            if sketch.get("body_id", 0) == body_id:
                label = sketch["name"]
                if "isolated" in sketch["support"]:
                    label += " · Isolated plane"
                self.sketch.addItem(label, sketch["id"])
        self.sketch.setCurrentIndex(max(0, self.sketch.findData(feature["sketch_id"])))
        profile = group("Profile")
        self.body_label = QLabel(document.body(body_id)["name"])
        profile.addRow("Target body", self.body_label)
        profile.addRow("Selection", self.sketch)

        self.reverse = QPushButton("Reverse Direction")
        self.reverse.setAutoDefault(False)
        self.reverse.setCheckable(True)
        self.reverse.setChecked(feature["reverse"])
        self.more = QPushButton("More >>")
        self.more.setAutoDefault(False)
        self.more.setCheckable(True)
        self.normal = QCheckBox("Normal to profile")
        self.axis = SelectionField(self, reference=True)
        self.axis.setAccessibleName("Direction reference" if self.linear else "Axis selection")
        if self.linear:
            row = QHBoxLayout()
            row.addWidget(self.reverse)
            row.addStretch()
            row.addWidget(self.more)
            layout.addLayout(row)
            right = QVBoxLayout()
            columns.addLayout(right)
            second = group("Second Limit", right)
            self._second_box = second.parentWidget()
            self.second_enabled = QCheckBox("Enable Second Limit")
            self.second_enabled.setChecked("second_limit" in feature)
            second.addRow(self.second_enabled)
            self.second = self.limits["second"] = LimitFields(
                self, second, "second", feature.get("second_limit", {}), earlier)
            self.second_enabled.toggled.connect(lambda: self.limit_changed())
            direction = group("Direction", right)
            self.direction = self.axis
            self._direction_box = direction.parentWidget()
            direction.addRow(self.normal)
            direction.addRow("Reference", self.direction)
            right.addStretch()
            self.more.toggled.connect(self._expand)
        else:
            group("Axis").addRow("Selection", self.axis)
            layout.addWidget(self.reverse, 0, Qt.AlignmentFlag.AlignLeft)

        self.axis.addItem("No selection", None)
        for name in "XYZ":
            self.axis.addItem(f"{name} Axis", name)
        if not self.linear:
            self.axis.addItem("H Direction", "H")
            self.axis.addItem("V Direction", "V")
            self.axis.addItem("Construction Axis", "construction")
        self.axis.addItem("", "geometry")
        self.axis.menu.aboutToShow.connect(self._populate_menu)

        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setFixedWidth(308)
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setStyleSheet("color: #b43628")
        layout.addWidget(self.error)
        self.preview_status = QLabel("Preview active")
        self.preview_status.setStyleSheet(
            "background: #ffdfaa; color: #723907; font-weight: 600; border-radius: 3px; padding: 0 6px;")
        self.preview_status.hide()
        layout.addWidget(self.preview_status, 0, Qt.AlignmentFlag.AlignLeft)
        row = QHBoxLayout()
        self.ok = QPushButton("OK")
        self.preview = QPushButton("Preview")
        self.cancel = QPushButton("Cancel")
        for button in (self.ok, self.cancel, self.preview):
            button.setAutoDefault(False)
            row.addWidget(button)
        layout.addLayout(row)
        self.ok.clicked.connect(lambda: self.evaluate_requested.emit(True))
        self.preview.clicked.connect(lambda: self.evaluate_requested.emit(False))
        self.cancel.clicked.connect(self.cancel_requested)

        self._sync_reference()
        if self.linear:
            self.more.setChecked(not self.normal.isChecked() or self.second_enabled.isChecked())
            self._expand(self.more.isChecked())
        self.sketch.currentIndexChanged.connect(self._profile_changed)
        self.sketch.pick_requested.connect(lambda: self.set_target("profile"))
        self.axis.currentIndexChanged.connect(self._axis_changed)
        self.axis.pick_requested.connect(lambda: self.set_target(self._target_name))
        self.normal.toggled.connect(lambda checked: self.set_reference({"kind": "normal"} if checked else None))
        self.angle.valueChanged.connect(self._changed)
        self.reverse.toggled.connect(self._changed)
        self._sync_enabled()
        self.set_target(self._next_target())

    def _next_target(self):
        if self.sketch.currentData() is None:
            return "profile"
        if self._reference is None:
            return self._target_name
        for side, fields in self.active_limits():
            if fields.type.currentText() == "To Plane" and not fields.support:
                return side
        return ""

    def active_limits(self):
        for side, fields in self.limits.items():
            if side == "first" or self.second_enabled.isChecked():
                yield side, fields

    @property
    def picking_reference(self):
        return self.target in ("direction", "axis", *SIDES)

    def limit_changed(self, side=None):
        if side == "second":
            with QSignalBlocker(self.second_enabled):
                self.second_enabled.setChecked(True)
        self.set_target(self._next_target())
        self._changed()

    def select_plane(self, side, support):
        fields = self.limits[side]
        if support and self.check_plane:
            try:
                flip = self.check_plane(side, support)
            except ValueError as error:
                fields.set_plane(self.document, fields.support)
                self.set_target(side)
                self.set_validation_error(str(error))
                return
            if flip:
                with QSignalBlocker(self.reverse):
                    self.reverse.toggle()
        fields.set_plane(self.document, support)
        self.limit_changed(side)

    def _expand(self, checked):
        previous = self.width()
        self.more.setText("<< Less" if checked else "More >>")
        self._second_box.setVisible(checked)
        self._direction_box.setVisible(checked)
        if self.isVisible():
            self.adjustSize()
            self.move(self.x() + previous - self.width(), self.y())
        if not checked and self.target in ("direction", "second"):
            self.set_target("")

    def set_target(self, name):
        if name == self.target:
            return
        if name in ("direction", "second"):
            self.more.setChecked(True)
        self.target = name
        fields = [(self.sketch, "profile"), (self.axis, self._target_name)]
        fields.extend((limit.plane, side) for side, limit in self.limits.items())
        for widget, field in fields:
            widget.setProperty("armed", name == field)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()
        self.target_changed.emit(name)

    def _sync_enabled(self):
        for widget in (self.angle, self.reverse, self.more, self.sketch, self.normal):
            widget.setEnabled(not self._busy)
        if self.linear:
            self.second_enabled.setEnabled(not self._busy)
            for fields in self.limits.values():
                fields.sync(self._busy)
        self.axis.setEnabled(not self._busy and not self.normal.isChecked())
        ready = not self._busy and not self._validation_error and not self._next_target()
        self.ok.setEnabled(ready)
        self.preview.setEnabled(ready)

    def set_busy(self, busy):
        self._busy = busy
        if busy:
            self.axis.menu.hide()
        self._sync_enabled()

    def set_preview(self, active):
        self.preview_status.setVisible(active)
        self.error.setVisible(not active)

    def set_validation_error(self, message):
        self._validation_error = message or ""
        self.error.setText(self._validation_error)
        self._sync_enabled()

    def set_disabled_axes(self, mapping):
        self._disabled_axes = dict(mapping)

    def _changed(self):
        self.set_validation_error("")
        self.parameters_changed.emit()

    def _profile_changed(self):
        sid = self.sketch.currentData()
        ref = self._reference
        if not self.linear and (ref is None or ref["kind"] == "sketch_axis"
                                or ref["kind"] == "line" and ref["sketch_id"] == self._profile_id):
            self._reference = default_axis(self.document.sketch(sid)) if sid is not None else None
        self._sync_reference()
        self.set_target(self._next_target())
        self._changed()

    def _preset(self, key):
        if key in ("X", "Y", "Z"):
            return {"kind": "global", "axis": key}
        sid = self.sketch.currentData()
        if sid is None:
            return None
        if key in ("H", "V"):
            return {"kind": "sketch_axis", "sketch_id": sid, "axis": key}
        if key == "construction":
            return default_axis(self.document.sketch(sid))
        return None

    def _sync_reference(self):
        self._profile_id = self.sketch.currentData()
        normal = self._reference == {"kind": "normal"}
        with QSignalBlocker(self.normal), QSignalBlocker(self.axis):
            self.normal.setChecked(normal)
            key = None
            if self._reference and not normal:
                key = self._reference.get("axis", "geometry")
                if key == "geometry":
                    label = reference_name(self.document, self._reference)
                    if self._reference["kind"] == "isolated":
                        label += " " + self._target_name
                    self.axis.setItemText(self.axis.findData(key), label)
            self.axis.setCurrentIndex(self.axis.findData(key))
            self.axis.setToolTip(self.axis.currentText() + " — Click to pick in 3D or right-click for options.")

    def _axis_changed(self):
        self.set_reference(self._preset(self.axis.currentData()))

    def _populate_menu(self):
        menu = self.axis.menu
        # QMenu.clear removes the actions, but submenus own their menuActions.
        for action in menu.actions():
            if action.menu() is not None:
                action.menu().deleteLater()
        menu.clear()

        def choice(parent, label, ref, reason=""):
            action = parent.addAction(label)
            action.setData(ref)
            if ref and parent is menu and not reason and self.validate:
                reason = self.validate(ref)
            if reason:
                action.setEnabled(False)
                action.setToolTip(reason)
            if ref and ref == self._reference:
                action.setCheckable(True)
                action.setChecked(True)
            action.triggered.connect(lambda: self.set_reference(ref))

        choice(menu, "Clear Selection", None)
        menu.addSeparator()
        for key in "XYZ":
            choice(menu, f"{key} Axis", self._preset(key), self._disabled_axes.get(key))
        menu.addSeparator()
        if self.linear:
            for name in ("XY", "YZ", "ZX"):
                choice(menu, f"{name} Plane Normal", {"kind": "plane", "plane": name})
        else:
            for label, key in (("H Direction", "H"), ("V Direction", "V"), ("Construction Axis", "construction")):
                ref = self._preset(key)
                reason = ""
                if not ref:
                    reason = "Select a profile with one construction axis." if key == "construction" else "Select a profile."
                choice(menu, label, ref, reason)
        lines = menu.addMenu("Sketch Lines")
        for sketch in self._line_sources:
            entities = [e for e in sketch["entities"] if e["kind"] == "line"]
            if entities:
                sub = lines.addMenu(object_name(self.document, sketch))
                sub.setToolTipsVisible(True)
                sub.aboutToShow.connect(lambda sub=sub: self._validate_lines(sub))
                for line in entities:
                    ref = {"kind": "line", "sketch_id": sketch["id"], "entity_id": line["id"]}
                    choice(sub, reference_name(self.document, ref), ref)
        lines.setEnabled(bool(lines.actions()))
        menu.addSeparator()
        menu.addAction("Select in 3D", lambda: self.set_target(self._target_name))

    def _validate_lines(self, menu):
        # Evaluate just the opened sketch's lines, including hidden geometry.
        if self.validate:
            for action in menu.actions():
                reason = self.validate(action.data())
                action.setEnabled(not reason)
                if reason:
                    action.setToolTip(reason)

    def set_reference(self, ref):
        self._reference = deepcopy(ref)
        self._sync_reference()
        self.set_target(self._next_target())
        self._changed()

    def reference(self):
        return deepcopy(self._reference)

    def values(self):
        if self.sketch.currentData() is None:
            raise ValueError("Select a sketch for this feature.")
        if self._reference is None:
            raise ValueError(f"Select a valid {self._target_name} for this feature.")
        values = {**self.feature, "sketch_id": self.sketch.currentData(),
                  "angle": self.angle.value(), "reverse": self.reverse.isChecked(),
                  self._field_name: self.reference()}
        if self.linear:
            values.pop("limit_plane", None)
            values.pop("second_limit", None)
            values.update(self.first.values())
            if self.second_enabled.isChecked():
                values["second_limit"] = self.second.values()
        if self._reference["kind"] == "sketch_axis":
            values["axis_mode"] = self._reference["axis"]
        elif not self.linear and self._reference == self._preset("construction"):
            values["axis_mode"] = "construction"
        return values

    def closeEvent(self, event):
        event.ignore()
        self.cancel_requested.emit()

    def reject(self):
        if self.picking_reference and not self._busy:
            self.set_target("")
        else:
            self.cancel_requested.emit()
