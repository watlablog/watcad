"""Modeless tool definitions. These panels edit drafts, never committed models."""

from copy import deepcopy

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QHBoxLayout, QLabel, QPushButton,
)


def number(value=0, positive=False, maximum=1e6):
    widget = QDoubleSpinBox()
    widget.setDecimals(6)
    widget.setRange(.0001 if positive else -1e6, maximum)
    widget.setValue(value)
    widget.setKeyboardTracking(False)
    return widget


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
