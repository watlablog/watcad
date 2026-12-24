"""Modeless Part measurement tools. The controller owns picks and commits."""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QPushButton, QSizePolicy, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout,
)

from .chrome import _GOLD, _INK, _path, render_icon
from .materials import DEFAULT_DENSITY
from .panels import number, panel_button


TITLES = {"between": "Measure Between", "item": "Measure Item", "inertia": "Measure Inertia"}

# Straight ruler, sliding caliper and brass calibration weight.
_SHAPES = {
    "between": (
        '<g transform="rotate(-45 16 16)">'
        + _path("M1 10.5H31V21.5H1Z", _INK, 1.9, "#ffda68")
        + _path("M2 19.5H30", "#ef9d29", 1.8)
        + _path("M4 11v6m4-6v3m4-3v6m4-6v3m4-3v6m4-6v3m4-3v6", _INK, 1.9)
        + '</g>'
    ),
    "item": (
        '<g transform="rotate(-24 16 16)">'
        + _path("M3 10H31V16H3Z", _INK, 1.6, "#c7e7f8")
        + _path("M19 10v3m3-3v2m3-2v3m3-3v2", _INK, 1.2)
        + _path("M2 18V8L5 5V10H7V26L2 20Z", _INK, 1.7, "#78bddd")
        + _path("M13 9V5H16L18 9V20L13 26Z", _INK, 1.7, "#78bddd")
        + _path("M11 9H20V18H11Z", _INK, 1.7, _GOLD)
        + _path("M14 13.5h3", _INK, 1.7)
        + '</g>'
    ),
    "inertia": (
        '<defs><linearGradient id="brass" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#bb6922"/><stop offset=".32" stop-color="#ffed98"/>'
        '<stop offset=".6" stop-color="#efaf3d"/><stop offset="1" stop-color="#955323"/>'
        '</linearGradient></defs>'
        + _path("M7 12H25L29 25C29 31 3 31 3 25Z", _INK, 1.9, "url(#brass)")
        + '<ellipse cx="16" cy="12" rx="9" ry="3.4" fill="#ffde80"/>'
        + _path("M10 5H22V8L19 10V12Q16 14 13 12V10L10 8Z", _INK, 1.6, "url(#brass)")
        + '<ellipse cx="16" cy="5" rx="6" ry="2.2" fill="#ffefae"/>'
        + _path("M5 23Q16 27 27 23", "#986129", 1.3)
    ),
}


def measure_icon(kind, *, error=False):
    return render_icon(_SHAPES[kind], error=error)


_MODES = {
    "any": "Any geometry", "infinite": "Any geometry, infinite", "point": "Point only",
    "edge": "Edge only", "surface": "Surface only", "center": "Arc center",
    "axis": "Cylinder axis", "pick": "Picking point",
}
_GROUPS = {
    "Point 1": "Closest points", "Point 2": "Closest points",
    "Ixx, Ixy, Ixz": "Inertia matrix", "Iyx, Iyy, Iyz": "Inertia matrix",
    "Izx, Izy, Izz": "Inertia matrix",
}


class _Selection(QPushButton):
    def initStyleOption(self, option):
        super().initStyleOption(option)
        # The full selection remains available on hover and in Copy Results.
        option.text = self.fontMetrics().elidedText(
            option.text, Qt.TextElideMode.ElideMiddle, max(1, self.width() - 20))


class _Results(QTreeWidget):
    """Keep a compact summary while retaining full precision and units in the detail rows."""

    def __init__(self):
        super().__init__()
        self.setAccessibleName("Measurement results")
        self.setColumnCount(2)
        self.setHeaderLabels(["Property", "Value"])
        self.setHeaderHidden(True)
        self.setAlternatingRowColors(True)
        self.setIndentation(16)
        self.setMinimumHeight(92)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.header().setStretchLastSection(True)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)

    def fill(self, rows):
        expanded = {self.topLevelItem(i).text(0) for i in range(self.topLevelItemCount())
                    if self.topLevelItem(i).isExpanded()}
        self.clear()
        groups = {}
        for key, value in rows:
            group = _GROUPS.get(key)
            if group and group not in groups:
                groups[group] = QTreeWidgetItem(self, [group])
                groups[group].setFirstColumnSpanned(True)
            item = QTreeWidgetItem(groups.get(group, self), [key, value])
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setToolTip(1, value)
        for title in expanded.intersection(groups):
            groups[title].setExpanded(True)
        # Include collapsed rows from the start. Querying sizeHintForColumn
        # in an expanded signal can reenter layout during Qt's expandAll().
        fm = self.fontMetrics()
        width = max((fm.horizontalAdvance(value) for _, value in rows), default=0)
        self.setColumnWidth(1, width + 16)


class MeasurePanel(QDialog):
    fieldPicked = Signal(int)
    settingsChanged = Signal()
    densityChanged = Signal(float)
    resetRequested = Signal()
    applyRequested = Signal(bool)

    def __init__(self, parent, kind):
        super().__init__(parent, Qt.WindowType.Tool)
        self.kind = kind
        self.setWindowTitle(TITLES[kind])
        self.setWindowIcon(measure_icon(kind))
        self.setSizeGripEnabled(True)
        self._valid = False
        self._rows = []
        self.fields, self.mode_boxes = [], []
        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        for i in range(2 if kind == "between" else 1):
            name = f"Selection {i+1}" if kind == "between" else "Selection"
            grid.addWidget(QLabel(name), 2*i, 0)
            field = _Selection()
            field.setAutoDefault(False)
            field.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            field.setAccessibleName(name)
            field.setStyleSheet("""
                QPushButton {text-align: left; padding: 4px 7px; border-radius: 3px;
                    border: 1px solid #8097ad; background: palette(base); color: palette(text);}
                QPushButton:hover {border-color: #2163a9;}
                QPushButton[armed="true"] {background: #2163a9; color: white; border-color: #134780;}
            """)
            field.clicked.connect(lambda checked=False, slot=i: self.fieldPicked.emit(slot))
            self.fields.append(field)
            if kind == "inertia":
                grid.addWidget(field, 0, 1)
                continue
            grid.addWidget(field, 2*i + 1, 0, 1, 2)
            codes = _MODES if kind == "between" else ("any", "point", "edge", "surface")
            combo = QComboBox()
            combo.setAccessibleName(f"{name} mode")
            combo.setToolTip("Choose the geometry to measure in this selection.")
            for code in codes:
                combo.addItem(_MODES[code], code)
            combo.currentIndexChanged.connect(self.settingsChanged)
            self.mode_boxes.append(combo)
            grid.addWidget(combo, 2*i, 1)

        if kind == "inertia":
            self.shown_box = QCheckBox("Only shown elements")
            self.shown_box.setToolTip("Exclude hidden bodies from this measurement.")
            self.shown_box.toggled.connect(self.settingsChanged)
            grid.addWidget(self.shown_box, 1, 1)
            self.density_box = number(positive=True)
            self.use_density(DEFAULT_DENSITY)
            self.density_box.setAccessibleName("Density")
            self.density_box.setSuffix(" kg/m³")
            self.density_box.setToolTip("Edit for a trial. Keep Measure uses the Part density.")
            self.density_box.setKeyboardTracking(True)
            self.density_box.valueChanged.connect(self.densityChanged)
            grid.addWidget(QLabel("Density"), 2, 0)
            grid.addWidget(self.density_box, 2, 1)
        else:
            self.calculation = QComboBox()
            self.calculation.setAccessibleName("Calculation")
            self.calculation.addItem("Exact else approximate", False)
            self.calculation.addItem("Exact only", True)
            self.calculation.currentIndexChanged.connect(self.settingsChanged)
            row = 2 * len(self.fields)
            grid.addWidget(QLabel("Calculation"), row, 0)
            grid.addWidget(self.calculation, row, 1)
        if kind == "between":
            self.pin_box = QCheckBox("Pin first selection")
            self.pin_box.setToolTip("Continue measuring from the same first element.")
            self.supplement_box = QCheckBox("Supplementary angle")
            self.supplement_box.setToolTip("Display 180° minus the measured angle.")
            self.supplement_box.toggled.connect(self.settingsChanged)
            options = QHBoxLayout()
            options.addWidget(self.pin_box)
            options.addWidget(self.supplement_box)
            layout.addLayout(options)

        self.results = _Results()
        layout.addWidget(self.results, 1)
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.keep_box = QCheckBox("Keep Measure")
        self.keep_box.setToolTip("Store the measurement under Measures in the part tree.")
        self.keep_box.toggled.connect(self._sync_buttons)
        actions.addWidget(self.keep_box)
        actions.addStretch()
        self.reset = panel_button(actions, "Reset", self.resetRequested.emit)
        self.copy = panel_button(actions, "Copy Results", self._copy_results)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.ok = panel_button(controls, "OK", lambda: self.applyRequested.emit(True), primary=True)
        self.apply = panel_button(controls, "Apply", lambda: self.applyRequested.emit(False))
        self.cancel = panel_button(controls, "Cancel", self.reject)
        self.set_selection([], 0)
        self.set_result([], valid=False)
        self.resize(self.sizeHint())

    def sizeHint(self):
        # The workbench calls adjustSize() before showing a tool. Reserve
        # space for values even when it opens without any geometry selected.
        size = super().sizeHint()
        size.setWidth(max(size.width(), 486 if self.kind == "inertia" else 404))
        size.setHeight(max(size.height(), {"between": 490, "item": 395, "inertia": 440}[self.kind]))
        return size

    @property
    def modes(self):
        return [box.currentData() for box in self.mode_boxes]

    @property
    def exact(self):
        return self.kind != "inertia" and self.calculation.currentData()

    @property
    def supplement(self):
        return self.kind == "between" and self.supplement_box.isChecked()

    @property
    def only_shown(self):
        return self.kind == "inertia" and self.shown_box.isChecked()

    @property
    def pin(self):
        return self.kind == "between" and self.pin_box.isChecked()

    @property
    def keep(self):
        return self.keep_box.isChecked()

    @property
    def density(self):
        if self.kind != "inertia":
            return DEFAULT_DENSITY
        value = self.density_box.value()
        return self._base_density if value == self._shown_density else value

    def use_density(self, value):
        # The API can supply more precision than the spin box displays.
        with QSignalBlocker(self.density_box):
            self.density_box.setRange(min(.0001, value), max(1e6, value))
            self.density_box.setValue(value)
            self._base_density = value
            self._shown_density = self.density_box.value()

    def restore(self, record):
        """Editing updates the selected measure on Apply or OK."""
        with QSignalBlocker(self):
            for box, mode in zip(self.mode_boxes, record["modes"]):
                box.setCurrentIndex(box.findData(mode))
            if self.kind != "inertia":
                self.calculation.setCurrentIndex(int(record["exact"]))
            if self.kind == "between":
                self.supplement_box.setChecked(record["supplement"])
            self.keep_box.setChecked(True)
            self.keep_box.setEnabled(False)

    def set_selection(self, labels, active):
        if self.kind == "inertia":
            labels = [", ".join(labels)] if len(labels) < 2 else [f"{len(labels)} bodies · {', '.join(labels)}"]
        for i, field in enumerate(self.fields):
            label = labels[i] if i < len(labels) else ""
            label = label or ("Select a part or body…" if self.kind == "inertia" else "Select geometry…")
            field.setText(label.replace("&", "&&"))
            field.setToolTip(label)
            field.setProperty("armed", active == i)
            field.style().unpolish(field)
            field.style().polish(field)
            field.update()

    def set_result(self, rows, message="", valid=True):
        self._rows = list(rows)
        self.results.fill(self._rows)
        self.message.setStyleSheet("" if valid else "color: #b43628;")
        self.message.setText(message)
        self.message.setVisible(bool(message))
        self._valid = valid and bool(self._rows)
        if self.kind == "between":
            self.supplement_box.setEnabled(self._valid and any(
                k == "Angle" and v not in ("", "—", "-") for k, v in self._rows))
        self._sync_buttons()

    def _sync_buttons(self):
        self.ok.setEnabled(self._valid)
        self.apply.setEnabled(self._valid and self.keep)
        self.copy.setEnabled(self._valid)

    def _copy_results(self):
        lines = [self.windowTitle()]
        for i, field in enumerate(self.fields):
            mode = self.mode_boxes[i].currentText() if self.mode_boxes else ""
            lines.append(f"{field.accessibleName()}\t{field.toolTip()}\t{mode}".rstrip())
        if self.kind == "inertia" and not any(k == "Density" for k, v in self._rows):
            lines.append(f"Density\t{self.density_box.text()}")
        lines.extend(f"{key}\t{value}" for key, value in self._rows)
        if self.message.text():
            lines.append(self.message.text())
        QApplication.clipboard().setText("\n".join(lines))
