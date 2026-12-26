"""Modeless results inspector shared by new and stored Probe / Path objects."""
from uuid import uuid4

import numpy as np
from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QSlider, QSpinBox, QVBoxLayout,
)

from ..panels import number, panel_button
from .document import _name
from .evaluation_display import PathGraph, pick_point, rim
from .evaluations import MAX_POINTS, SHAPES, evaluate, unit
from .icons import sim_icon
from .probe import CYLINDRICAL, FIELDS


def _text(xyz):
    return ", ".join(f"{n:.15g}" for n in xyz)


def _xyz(text):
    try:
        values = [float(x) for x in text.replace(",", " ").split()]
        if len(values) == 3 and np.isfinite(values).all():
            return values
    except ValueError:
        pass
    raise ValueError("Enter X, Y, Z as three numbers.")


def _axes(x, y):
    x = np.array(_xyz(x))
    z = np.cross(x, _xyz(y))
    if min(np.linalg.norm(x), np.linalg.norm(z)) < 1e-12:
        raise ValueError("Use nonparallel X and Y directions.")
    x /= np.linalg.norm(x)
    z /= np.linalg.norm(z)
    return np.array([x, np.cross(z, x), z]).tolist()


def _angles(edge):
    """Convert the BRep arc to signed angles in the Path API's projected X frame."""
    z = np.array(edge["normal"])
    y = np.cross(z, (1., 0., 0.) if abs(z[0]) < .999999 else (0., 1., 0.))
    x = np.cross(y, z)
    points = np.asarray(edge["points"]) - edge["center"]
    angles = np.rad2deg(np.unwrap(np.arctan2(points @ y, points @ x)))
    return angles[0], angles[-1]


class EvaluationPanel(QDialog):
    def __init__(self, tab, kind, item=None):
        super().__init__(tab.w, Qt.WindowType.Tool)
        self.tab, self.kind, self.item = tab, kind, item
        self.layer = tab.scene.evaluations
        self.result = tab.scene.plot.result
        self.case = self.layer.case
        self.uid = item["id"] if item else str(uuid4())
        self.table = self.record = None
        self.setWindowTitle(kind.title() + "  ·  " + self.case["name"])
        self.setWindowIcon(sim_icon(kind))
        self.setFixedWidth(405)
        layout = QVBoxLayout(self)
        self.form = form = QFormLayout()
        form.setFieldGrowthPolicy(form.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setVerticalSpacing(5)
        layout.addLayout(form)
        info = item or {}
        self.name = QLineEdit(info.get("name", _name(self.case["evaluations"], kind.title())))
        form.addRow("Name", self.name)
        self.shape = QComboBox()
        for shape in SHAPES:
            self.shape.addItem(shape.title(), shape)
        self.shape.setCurrentText(info.get("shape", "line").title())
        if kind == "path":
            form.addRow("Path type", self.shape)
        self.field = QComboBox()
        form.addRow("Quantity", self.field)
        self._fields(info.get("field", "displacement_magnitude"))
        self.local = QCheckBox("Local component directions")
        self.local.setChecked(info.get("axes") is not None)
        form.addRow("", self.local)
        axes = info.get("axes") or np.eye(3)
        self.xdir, self.ydir = QLineEdit(_text(axes[0])), QLineEdit(_text(axes[1]))
        form.addRow("Local X", self.xdir)
        form.addRow("XY plane Y", self.ydir)
        self.pick_mode = QComboBox()
        form.addRow("3D click", self.pick_mode)
        self.coords = {}
        for key in ("point", "start", "end", "center", "normal"):
            box = self.coords[key] = QLineEdit()
            box.setPlaceholderText("X, Y, Z")
            if key in info:
                box.setText(_text(info[key]))
            elif key == "normal":
                box.setText("0, 0, 1")
            form.addRow(key.title() + (" [mm]" if key != "normal" else ""), box)
        self.radius = number(info.get("radius", 5.), positive=True)
        form.addRow("Radius [mm]", self.radius)
        self.start = number(info.get("start_deg", 0.))
        self.end = number(info.get("end_deg", 90.))
        form.addRow("Start [°]", self.start)
        form.addRow("End [°]", self.end)
        self.surface = QCheckBox("Intersect nearby mesh surface")
        self.surface.setChecked(info.get("surface", False))
        self.surface.setToolTip("Trace radial rays up to 10% of the radius either side of the nominal arc.")
        form.addRow("", self.surface)
        self.points = QPlainTextEdit()
        self.points.setFixedHeight(76)
        self.points.setPlaceholderText("One X, Y, Z per line")
        self.points.setPlainText("\n".join(_text(p) for p in info.get("points", [])))
        form.addRow("Points [mm]", self.points)
        self.samples = QSpinBox()
        self.samples.setRange(2, MAX_POINTS)
        self.samples.setValue(info.get("samples", 101))
        form.addRow("Samples", self.samples)
        self.side = QComboBox()
        self.side.setToolTip("Inspect one side of a boundary. Saved probes use the incident mean.")
        form.addRow("Interpolation", self.side)
        self.show_annotation = QCheckBox("Show annotation in Results")
        self.show_annotation.setChecked(info.get("visible", True))
        self.show_annotation.toggled.connect(self.schedule)
        layout.addWidget(self.show_annotation)
        self.graph = PathGraph()
        self.cursor = QSlider(Qt.Orientation.Horizontal)
        for widget in (self.graph, self.cursor):
            layout.addWidget(widget)
            widget.setVisible(kind == "path")
        self.graph.hovered.connect(self.cursor.setValue)
        self.cursor.valueChanged.connect(self.inspect)
        self.side.currentIndexChanged.connect(lambda: self.inspect(0))
        self.value = QLabel()
        self.value.setTextFormat(Qt.TextFormat.PlainText)
        self.value.setMinimumHeight(65)
        self.value.setWordWrap(True)
        layout.addWidget(self.value)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.exports = [panel_button(row, ext.upper(), lambda _, e=ext: self.export(e))
                        for ext in ("csv", "json")]
        self.ok = panel_button(row, "OK", self.accept, primary=True)
        panel_button(row, "Cancel", self.reject)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.preview)
        self.shape.currentIndexChanged.connect(self.configure)
        self.local.toggled.connect(self.configure)
        self.field.currentIndexChanged.connect(self.preview)
        self.surface.toggled.connect(self.preview)
        for edit in (*self.coords.values(), self.name, self.xdir, self.ydir, self.points):
            edit.textChanged.connect(self.schedule)
        for spin in (self.radius, self.start, self.end, self.samples):
            spin.valueChanged.connect(self.schedule)
        self.configure()

    @property
    def path_type(self):
        return "probe" if self.kind == "probe" else self.shape.currentData()

    def _fields(self, previous):
        fields = FIELDS + (CYLINDRICAL if self.path_type in ("arc", "circle") else ())
        with QSignalBlocker(self.field):
            self.field.clear()
            for key in fields:
                label = " ".join(s.upper() if len(s) <= 2 else s.title() for s in key.split("_"))
                self.field.addItem(label + " [" + unit(key) + "]", key)
            self.field.setCurrentIndex(max(0, self.field.findData(previous)))

    def configure(self):
        shape = self.path_type
        radial = shape in ("arc", "circle")
        self._fields(self.field.currentData())
        self.pick_mode.clear()
        self.pick_mode.addItems(["Point"] if shape == "probe" else ["Start", "End"] if shape == "line"
                                else ["CAD rim", "Center"] if radial else ["Append"])
        self.pick_mode.setCurrentIndex(int(radial and self.tab.scene.plot.cad is None))
        self.form.setRowVisible(self.pick_mode, self.pick_mode.count() > 1)
        fields = ("point",) if shape == "probe" else ("start", "end") if shape == "line" else (
            ("center", "normal") if radial else ())
        for key, box in self.coords.items():
            self.form.setRowVisible(box, key in fields)
        for box in (self.radius, self.surface):
            self.form.setRowVisible(box, radial)
        for box in (self.start, self.end):
            self.form.setRowVisible(box, shape == "arc")
        for box in (self.xdir, self.ydir):
            self.form.setRowVisible(box, self.local.isChecked())
        self.form.setRowVisible(self.side, shape == "probe")
        self.form.setRowVisible(self.points, shape == "points")
        self.form.setRowVisible(self.samples, shape not in ("points", "probe"))
        self.samples.setMinimum(4 if shape == "circle" else 2)
        self.adjustSize()
        self.preview()

    def schedule(self):
        self.ok.setEnabled(False)
        for button in self.exports:
            button.setEnabled(False)
        self.timer.start(160)

    def pick(self, x, y):
        try:
            mode = self.pick_mode.currentText().lower()
            if mode == "cad rim":
                edge = rim(self.tab.scene, x, y)
                for key in ("center", "normal"):
                    self.coords[key].setText(_text([n if abs(n) > 1.e-12 else 0. for n in edge[key]]))
                self.radius.setValue(edge["radius"])
                if self.path_type == "arc" and edge["kind"] == "arc":
                    first, last = _angles(edge)
                    self.start.setValue(first)
                    self.end.setValue(last)
                self.surface.setChecked(True)
            else:
                point = pick_point(self.tab.scene, x, y)
                if point is None:
                    raise ValueError("Pick a point on the displayed mesh or section.")
                if mode == "append":
                    self.points.appendPlainText(_text(point))
                else:
                    self.coords[mode].setText(_text(point))
                if mode == "start":
                    self.pick_mode.setCurrentIndex(1)
            self.preview()
        except (ValueError, RuntimeError, np.linalg.LinAlgError) as exc:
            self.value.setText(str(exc))

    def definition(self):
        record = dict(id=self.uid, type=self.kind, name=self.name.text().strip(),
                      visible=self.show_annotation.isChecked(),
                      field=self.field.currentData(), axes=None)
        if self.local.isChecked():
            record["axes"] = _axes(self.xdir.text(), self.ydir.text())
        shape = self.path_type
        if shape == "probe":
            return dict(record, point=_xyz(self.coords["point"].text()))
        record["shape"] = shape
        if shape == "points":
            return dict(record, points=[_xyz(row) for row in self.points.toPlainText().splitlines() if row.strip()])
        record["samples"] = self.samples.value()
        if shape == "line":
            return dict(record, start=_xyz(self.coords["start"].text()), end=_xyz(self.coords["end"].text()))
        record.update(center=_xyz(self.coords["center"].text()), normal=_xyz(self.coords["normal"].text()),
                      radius=self.radius.value(), surface=self.surface.isChecked())
        if shape == "arc":
            record.update(start_deg=self.start.value(), end_deg=self.end.value())
        return record

    def preview(self, *_):
        self.timer.stop()
        self.record = self.table = None
        try:
            record = self.definition()
            if any(row["name"].casefold() == record["name"].casefold() and row["id"] != self.uid
                   for row in self.case["evaluations"]):
                raise ValueError("Choose a unique name.")
            self.table = evaluate(self.result, record)
            self.record = record
        except (ValueError, RuntimeError, ArithmeticError, np.linalg.LinAlgError) as exc:
            self.value.setText(str(exc))
            self.layer.preview()
        valid = self.table is not None
        self.ok.setEnabled(valid and bool(self.table["valid"].any()) and self.tab.doc.part is not None)
        for button in self.exports:
            button.setEnabled(valid)
        if self.kind == "probe":
            with QSignalBlocker(self.side):
                self.side.clear()
                self.side.addItem("Incident element mean", None)
                if valid:
                    for index in self.table["elements"][0]:
                        self.side.addItem(f"Inspect element {index+1}", index)
        else:
            self.graph.show_data(self.table, self.field.currentData(), self.path_type in ("arc", "circle"))
            with QSignalBlocker(self.cursor):
                self.cursor.setRange(0, len(self.table["valid"])-1 if valid else 0)
        self.inspect(self.cursor.value() if self.kind == "path" else 0)

    def inspect(self, i):
        if self.table is None:
            return
        self.graph.index = i
        self.graph.update()
        item, table = self.record, self.table
        if self.kind == "probe" and self.side.currentData() is not None:
            table = evaluate(self.result, item, element=self.side.currentData())
        self.sample = table
        self.layer.preview(item, table, i)
        invalid = (~table["valid"]).sum()
        total = len(table["valid"])
        status = ""
        if total > 1:
            axis = (f'{table["angle_deg"][i]:.5g}°' if "angle_deg" in table
                    else f'{table["distance_mm"][i]:.5g} mm')
            status = f"{i+1}/{total}  ·  {axis}  ·  "
        if invalid and table["valid"][i]:
            status += f"{invalid} out of domain  ·  "
        if not table["valid"][i]:
            self.value.setText(status + "Out of Domain\nRequested [mm]   " +
                               ", ".join(f"{x:.6g}" for x in table["requested_mm"][i]))
            return
        field = item["field"]
        status += f"{table[field][i]:.7g} {unit(field)}"
        actual, request = table["xyz_mm"][i], table["requested_mm"][i]
        location = ", ".join(f"{n:.6g}" if abs(n) > 1.e-12 else "0" for n in actual)
        ids = table["elements"][i]
        trace = f"Element {ids[0]+1}" if len(ids) == 1 else f"Mean of {len(ids)} elements"
        shift = np.linalg.norm(actual-request)
        if shift > 1e-9:
            location += f"   Δ {shift:.4g} mm"
        self.value.setText(f"{status}\nXYZ [mm]   {location}\n{trace} · Element interpolation")

    def export(self, extension):
        name, _ = QFileDialog.getSaveFileName(
            self, "Export results", self.kind + "." + extension, extension.upper() + " (*." + extension + ")")
        if name:
            try:
                getattr(self.sample, "export_" + extension)(name)
            except (ValueError, OSError) as exc:
                self.value.setText(str(exc))

    def accept(self):
        if self.timer.isActive():
            self.preview()
        if not self.ok.isEnabled():
            return
        items = self.case["evaluations"]
        if self.item:
            items[items.index(self.item)] = self.record
        else:
            items.append(self.record)
        try:
            self.tab.doc.commit()
        except ValueError as exc:
            self.case = self.layer.case = self.tab.lookup(self.case["id"])
            self.value.setText(str(exc))
            return
        super().accept()
