"""Modeless tool definitions. These panels edit drafts, never committed models."""

from copy import deepcopy
from math import isfinite

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QHBoxLayout, QLabel, QListWidget, QPlainTextEdit, QPushButton, QVBoxLayout,
)

from .document import circle, profile, rectangle, validate_entities


def number(value=0, positive=False, maximum=1e6):
    widget = QDoubleSpinBox()
    widget.setDecimals(6)
    widget.setRange(.0001 if positive else -1e6, maximum)
    widget.setValue(value)
    widget.setKeyboardTracking(False)
    return widget


class SketchPanel(QDialog):
    changed = Signal()
    tool_changed = Signal()
    finish_requested = Signal()
    cancel_requested = Signal()
    escape_requested = Signal()

    def __init__(self, sketch, parent):
        super().__init__(parent, Qt.WindowType.Tool)
        self.setWindowTitle(f"Sketcher — {sketch['name']}")
        self.setMinimumWidth(280)
        self.sketch = deepcopy(sketch)
        self.undo_stack, self.redo_stack = [], []
        self.selected = -1
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.tool = QComboBox()
        for title, name in (("Select / Edit", "Select"), ("Rectangle", "rectangle"),
                             ("Circle", "circle"), ("Profile", "profile"), ("Construction axis", "axis")):
            self.tool.addItem(title, name)
        form.addRow("Tool", self.tool)
        self.snap = QCheckBox("Snap to grid")
        self.snap.setChecked(True)
        self.spacing = number(1, True)
        form.addRow(self.snap, self.spacing)
        self.h, self.v = number(), number()
        self.width_input, self.height_input, self.diameter = number(20, True), number(10, True), number(10, True)
        for title, field in (("H (mm)", self.h), ("V (mm)", self.v), ("Width (mm)", self.width_input),
                             ("Height (mm)", self.height_input), ("Diameter (mm)", self.diameter)):
            form.addRow(title, field)
        layout.addLayout(form)
        layout.addWidget(QLabel("Profile / axis vertices: H, V (mm)"))
        self.vertices = QPlainTextEdit()
        self.vertices.setPlaceholderText("0, 0\n20, 0\n10, 10")
        self.vertices.setMaximumHeight(100)
        layout.addWidget(self.vertices)
        add = QPushButton("Add / Update")
        add.clicked.connect(self.numeric_apply)
        layout.addWidget(add)
        self.elements = QListWidget()
        self.elements.setMaximumHeight(115)
        self.elements.currentRowChanged.connect(self.select_entity)
        layout.addWidget(self.elements)
        row = QHBoxLayout()
        for title, callback in (("Delete", self.delete), ("Undo", self.undo), ("Redo", self.redo)):
            button = QPushButton(title)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #b43628")
        layout.addWidget(self.error)
        buttons = QDialogButtonBox()
        buttons.addButton("Exit Sketcher", QDialogButtonBox.ButtonRole.AcceptRole).clicked.connect(self.finish_requested)
        buttons.addButton("Cancel Sketch", QDialogButtonBox.ButtonRole.RejectRole).clicked.connect(self.cancel_requested)
        layout.addWidget(buttons)
        self.tool.currentIndexChanged.connect(self.tool_changed)
        self.spacing.valueChanged.connect(self.changed)
        self.refresh()
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)

    def refresh(self):
        self.elements.blockSignals(True)
        self.elements.clear()
        for index, entity in enumerate(self.sketch["entities"]):
            self.elements.addItem(f"{entity['kind'].title()}.{index + 1}")
        if self.sketch["axis"]:
            self.elements.addItem("Construction axis")
        self.elements.setCurrentRow(self.selected)
        self.elements.blockSignals(False)
        self.select_entity(self.selected)

    def record(self, previous):
        if previous != self.sketch:
            self.undo_stack.append(deepcopy(previous))
            self.redo_stack.clear()
            self.error.clear()
            self.refresh()

    def add_entity(self, entity):
        candidate = self.sketch["entities"] + [entity]
        validate_entities(candidate)
        previous = deepcopy(self.sketch)
        self.sketch["entities"] = candidate
        self.selected = len(candidate) - 1
        self.record(previous)

    def numeric_apply(self):
        try:
            kind = self.tool.currentData()
            if kind == "Select":
                if not 0 <= self.selected < len(self.sketch["entities"]):
                    raise ValueError("Select an element or choose a drawing tool.")
                kind = self.sketch["entities"][self.selected]["kind"]
            if kind == "rectangle":
                entity = rectangle(self.h.value(), self.v.value(), self.width_input.value(), self.height_input.value())
            elif kind == "circle":
                entity = circle(self.h.value(), self.v.value(), self.diameter.value())
            else:
                points = [[float(v.strip()) for v in line.split(",")] for line in self.vertices.toPlainText().splitlines() if line.strip()]
                if any(len(point) != 2 for point in points):
                    raise ValueError("Enter two coordinates per row: H, V.")
                if kind == "axis":
                    if len(points) != 2 or points[0] == points[1] or not all(isfinite(v) for point in points for v in point):
                        raise ValueError("An axis needs two different points.")
                    previous = deepcopy(self.sketch)
                    self.sketch["axis"] = points
                    self.record(previous)
                    return
                entity = profile(points)
            previous = deepcopy(self.sketch)
            if 0 <= self.selected < len(self.sketch["entities"]):
                old = self.sketch["entities"][self.selected]
                if "id" in old:
                    entity["id"] = old["id"]
                candidate = deepcopy(self.sketch["entities"])
                candidate[self.selected] = entity
                validate_entities(candidate)
                self.sketch["entities"] = candidate
            else:
                validate_entities(self.sketch["entities"] + [entity])
                self.sketch["entities"].append(entity)
                self.selected = len(self.sketch["entities"]) - 1
            self.record(previous)
        except (ValueError, KeyError) as error:
            self.error.setText(str(error))

    def select_entity(self, index):
        self.selected = index
        if 0 <= index < len(self.sketch["entities"]):
            entity = self.sketch["entities"][index]
            if entity["kind"] == "circle":
                self.h.setValue(entity["center"][0])
                self.v.setValue(entity["center"][1])
                self.diameter.setValue(entity["radius"] * 2)
            else:
                points = entity["points"]
                self.vertices.setPlainText("\n".join(f"{x:g}, {y:g}" for x, y in points))
                if entity["kind"] == "rectangle":
                    self.h.setValue(points[0][0])
                    self.v.setValue(points[0][1])
                    self.width_input.setValue(points[2][0] - points[0][0])
                    self.height_input.setValue(points[2][1] - points[0][1])
        elif index == len(self.sketch["entities"]) and self.sketch["axis"]:
            self.vertices.setPlainText("\n".join(f"{x:g}, {y:g}" for x, y in self.sketch["axis"]))
        self.changed.emit()

    def delete(self):
        previous = deepcopy(self.sketch)
        if 0 <= self.selected < len(self.sketch["entities"]):
            self.sketch["entities"].pop(self.selected)
        elif self.selected == len(self.sketch["entities"]):
            self.sketch["axis"] = None
        self.selected = -1
        self.record(previous)

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(deepcopy(self.sketch))
            self.sketch = self.undo_stack.pop()
            self.selected = -1
            self.refresh()

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(deepcopy(self.sketch))
            self.sketch = self.redo_stack.pop()
            self.selected = -1
            self.refresh()

    def closeEvent(self, event):
        event.ignore()
        self.cancel_requested.emit()

    def reject(self):
        self.escape_requested.emit()


class FeaturePanel(QDialog):
    evaluate_requested = Signal(bool)
    cancel_requested = Signal()
    parameters_changed = Signal()

    def __init__(self, document, feature, parent):
        super().__init__(parent, Qt.WindowType.Tool)
        self.setWindowTitle(f"{feature['kind']} Definition")
        self.feature = deepcopy(feature)
        form = QFormLayout(self)
        self.sketch = QComboBox()
        self.sketch.addItem("Select a sketch…", None)
        for sketch in document.sketches:
            self.sketch.addItem(sketch["name"], sketch["id"])
        self.sketch.setCurrentIndex(max(0, self.sketch.findData(feature["sketch_id"])))
        form.addRow("Profile", self.sketch)
        self.length = number(feature["length"], True)
        self.angle = number(feature["angle"], True, 360)
        self.reverse = QCheckBox("Reverse direction")
        self.reverse.setChecked(feature["reverse"])
        self.through_all = QCheckBox("Through All")
        self.through_all.setChecked(feature["through_all"])
        self.through_all.toggled.connect(self.length.setDisabled)
        if feature["kind"] == "Pocket":
            self.length.setDisabled(feature["through_all"])
        self.axis = QComboBox()
        for text, name in (("H axis", "H"), ("V axis", "V"), ("Construction axis", "construction")):
            self.axis.addItem(text, name)
        self.axis.setCurrentIndex(max(0, self.axis.findData(feature["axis_mode"])))
        if feature["kind"] in ("Pad", "Pocket"):
            form.addRow("Length (mm)", self.length)
            if feature["kind"] == "Pocket":
                form.addRow(self.through_all)
        else:
            form.addRow("Angle (degrees)", self.angle)
            form.addRow("Axis", self.axis)
        form.addRow(self.reverse)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #b43628")
        form.addRow(self.error)
        row = QHBoxLayout()
        for title, callback in (("Preview", lambda: self.evaluate_requested.emit(False)),
                                ("OK", lambda: self.evaluate_requested.emit(True)),
                                ("Cancel", self.cancel_requested.emit)):
            button = QPushButton(title)
            button.setAutoDefault(False)
            button.clicked.connect(callback)
            row.addWidget(button)
        form.addRow(row)
        for widget in (self.length, self.angle):
            widget.valueChanged.connect(self.parameters_changed)
        for widget in (self.reverse, self.through_all):
            widget.toggled.connect(self.parameters_changed)
        for widget in (self.sketch, self.axis):
            widget.currentIndexChanged.connect(self.parameters_changed)

    def values(self):
        if self.sketch.currentData() is None:
            raise ValueError("Select a sketch for this feature.")
        return {**self.feature, "sketch_id": self.sketch.currentData(), "length": self.length.value(),
                "angle": self.angle.value(), "reverse": self.reverse.isChecked(),
                "through_all": self.through_all.isChecked(), "axis_mode": self.axis.currentData()}

    def closeEvent(self, event):
        event.ignore()
        self.cancel_requested.emit()

    def reject(self):
        self.cancel_requested.emit()
