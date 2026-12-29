"""Modeless face-selection drafts and case-scoped settings."""
from types import SimpleNamespace
from uuid import uuid4

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QVBoxLayout,
)

from .. import materials
from ..materialui import MaterialDialog
from ..panels import number, panel_button
from .icons import LABELS, sim_icon
from .study import FIELDS, RESTRAINTS, resolve_vertex, vertex_target
from . import specification

CHECKED = Qt.CheckState.Checked
ROLE = Qt.ItemDataRole.UserRole


def edit_material(tab):
    case = tab.doc.active
    part = tab.doc.part.material
    inherited = case["material"] == "from_part"
    current = part if inherited else materials.from_record(case["material"])

    class CaseMaterial(MaterialDialog):
        def accept(self):
            if self.material is not None or self.use_part.isChecked():
                QDialog.accept(self)

    dlg = CaseMaterial(tab.w, SimpleNamespace(name=case["name"], material=current), scope="This case only")
    dlg.setWindowTitle("Analysis Material")
    use = dlg.use_part = QCheckBox(f"Use Part material  ·  {part.name if part else 'Not assigned'}")
    dlg.layout().insertWidget(1, use)
    use.setChecked(inherited and part is not None)
    for column in dlg.panes:
        column.setDisabled(use.isChecked())
        use.toggled.connect(column.setDisabled)
    use.toggled.connect(lambda on: dlg.ok.setEnabled(on or dlg.material is not None))

    def apply():
        case["material"] = "from_part" if use.isChecked() else materials.to_record(dlg.material)
        tab.commit()

    tab.open_settings("material", dlg, apply)


class Definition(QDialog):
    """Select directly or use a shared group. Only OK touches the document."""

    def __init__(self, tab, kind, item=None):
        super().__init__(tab.w, Qt.WindowType.Tool)
        self.tab, self.kind, self.item = tab, kind, item
        self.case = tab.doc.active
        self.uid = item["id"] if item else str(uuid4())
        self.setWindowTitle(LABELS[kind] + " Definition")
        self.setWindowIcon(sim_icon(kind))
        self.setFixedWidth(316)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        objects = tab.doc.groups if kind == "group" else self.case["restraints"] + self.case["loads"]
        names = {obj["name"] for obj in objects}
        default = next(n for i in range(1, len(names) + 2) if (n := f"{LABELS[kind]}.{i}") not in names)
        self.name = QLineEdit(item["name"] if item else default)
        if kind == "vertex_displacement":
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.addRow("Name", self.name)
        self.group = QComboBox(self)
        self.group.addItem("Selected faces", None)
        self.faces = QListWidget(self)
        self.faces.setFixedHeight(88)
        self.faces.setVisible(kind != "gravity")
        self.group.setVisible(kind not in ("gravity", "group", "vertex_displacement"))
        self.selection = [] if kind in ("gravity", "vertex_displacement") else list(tab.selected)
        if kind == "vertex_displacement":
            self.pick_kind = "point"
            self.faces.setFixedHeight(42)
            layout.addWidget(self.faces)
            if item:
                try:
                    self.selection = [specification.resolve(tab.doc.part, item["vertex"])]
                except ValueError:
                    pass  # Keep the component values available for reselection.
        elif kind != "gravity":
            if kind != "group":
                for group in tab.doc.groups:
                    self.group.addItem(group["name"], group["id"])
                form.addRow("Support", self.group)
            if item:
                if isinstance(item["faces"], str):
                    self.group.setCurrentIndex(self.group.findData(item["faces"]))
                try:
                    self.selection = tab.doc.indices(item["faces"])
                except ValueError:
                    self.selection = []
            layout.addWidget(self.faces)
            buttons = QHBoxLayout()
            self.remove = panel_button(buttons, "Remove", self._remove)
            self.clear = panel_button(buttons, "Clear", lambda: self.pick([]))
            layout.addLayout(buttons)
            self.group.currentIndexChanged.connect(self._group)
        self.numbers, self.axes = [], []
        values = QFormLayout()
        layout.addLayout(values)
        if kind == "pressure":
            spin = number(item["pressure_MPa"] if item else 1.)
            spin.setSuffix(" MPa")
            values.addRow("Pressure", spin)
            self.numbers.append(spin)
            layout.addWidget(QLabel("Positive pressure acts into the solid."))
        if kind in ("gravity", "force", "displacement", "vertex_displacement"):
            unit = {"gravity": "m/s²", "force": "N"}.get(kind, "mm")
            defaults = {"gravity": [0, 0, -9.80665], "force": [0, 0, -100]}
            vector = item[FIELDS[kind]] if item else defaults.get(kind, [0, 0, 0])
            for axis, value in zip("XYZ", vector):
                spin = number(value or 0., maximum=1e12)
                spin.setMinimum(-1e12)
                spin.setSuffix(" " + unit)
                self.numbers.append(spin)
                if kind in ("displacement", "vertex_displacement"):
                    box = QCheckBox(axis)
                    box.setChecked(value is not None)
                    spin.setEnabled(box.isChecked())
                    box.toggled.connect(spin.setEnabled)
                    box.toggled.connect(self.preview)
                    self.axes.append(box)
                    values.addRow(box, spin)
                else:
                    values.addRow(axis, spin)
            if kind == "force":
                layout.addWidget(QLabel("Total force across all selected faces."))
            if kind in ("displacement", "vertex_displacement"):
                layout.addWidget(QLabel("Unchecked components are free."))
        for spin in self.numbers:
            spin.setKeyboardTracking(True)
            spin.valueChanged.connect(self.preview)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color:#bd3524")
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.ok = panel_button(buttons, "OK", self.accept, primary=True)
        panel_button(buttons, "Cancel", self.reject)
        self.name.textChanged.connect(self.preview)

    def toggle_target(self, kind, index):
        if kind == "point" and self.kind == "vertex_displacement":
            self.selection = [] if self.selection == [index] else [index]
            self.preview()

    def _remove(self):
        row = self.faces.currentRow()
        if row >= 0:
            self.pick(self.selection[:row] + self.selection[row+1:])

    def _group(self):
        group = self.group.currentData()
        if group:
            try:
                self.selection = self.tab.doc.indices(group)
            except ValueError:
                self.selection = []
        self.preview()

    def pick(self, selected):
        if self.kind != "gravity" and not self.group.currentData():
            self.selection = list(selected)
        self.preview()

    def draft(self):
        draft = dict(id=self.uid, name=self.name.text().strip())
        if self.kind == "vertex_displacement":
            if self.selection:
                draft["vertex"] = vertex_target(self.tab.doc.part, self.selection[0])
        elif self.kind != "gravity":
            draft["faces"] = self.group.currentData() or [self.tab.faces[i].record() for i in self.selection]
        if self.kind != "group":
            draft.update(type=self.kind, visible=True if not self.item else self.item["visible"])
        if self.numbers:
            values = [n.value() if not self.axes or self.axes[i].isChecked() else None
                      for i, n in enumerate(self.numbers)]
            draft[FIELDS[self.kind]] = values[0] if self.kind == "pressure" else values
        return draft

    def preview(self):
        draft = self.draft()
        message = ""
        if self.kind == "vertex_displacement":
            self.faces.clear()
            self.tab.scene.targets.show([("point", i) for i in self.selection])
            if self.selection:
                xyz = resolve_vertex(self.tab.doc.part, draft["vertex"])
                draft["point_mm"] = xyz
                point = ", ".join(f"{v:.6g}" for v in xyz)
                self.faces.addItem(f"P{self.selection[0]+1} · ({point}) mm")
            else:
                message = "Select one PartBody vertex."
            self.tab.w.selection_label.setText(f"{len(self.selection)} vertex selected")
        elif self.kind != "gravity":
            self.faces.clear()
            for index in self.selection:
                face = self.tab.faces[index]
                self.faces.addItem(f"{face.label}  ·  {face.kind}  ·  {face.area_mm2:.4g} mm²")
            self.remove.setEnabled(not self.group.currentData())
            self.clear.setEnabled(not self.group.currentData())
            if not self.selection:
                message = "Reselect the faces in Face Groups." if self.group.currentData() else "Select one or more faces."
            self.tab.scene.select(self.selection)
        if self.axes and not any(axis.isChecked() for axis in self.axes):
            message = "Check at least one displacement component."
        self.error.setText(message)
        self.ok.setEnabled(bool(draft["name"]) and not message)
        self.tab.symbols(draft if not message else None)

    def accept(self):
        if not self.ok.isEnabled():
            return
        draft = self.draft()
        if self.kind == "group" and self.item and draft["faces"] != self.item["faces"]:
            affected = [case["name"] for case in self.tab.doc.cases if any(
                c.get("faces") == self.uid for c in case["loads"] + case["restraints"])]
            if affected and QMessageBox.question(self, "Update shared faces",
                    "Update this group for the following cases?\n" + "\n".join(affected)
                    ) != QMessageBox.StandardButton.Yes:
                return
        if self.item:
            self.item.update(draft)
        elif self.kind == "group":
            self.tab.doc.groups.append(draft)
        else:
            section = "restraints" if self.kind in RESTRAINTS else "loads"
            self.case[section].append(draft)
        try:
            self.tab.doc.commit()
        except ValueError as exc:
            self.error.setText(str(exc))
            self.case = self.tab.doc.active
            if self.item:
                self.item = self.tab.lookup(self.uid)
            return
        super().accept()


class ComputeDialog(QDialog):
    def __init__(self, tab):
        super().__init__(tab.w)
        self.setWindowTitle("Compute")
        self.setMinimumWidth(375)
        layout = QVBoxLayout(self)
        self.all = QCheckBox("ALL")
        layout.addWidget(self.all)
        self.cases = QListWidget()
        layout.addWidget(self.cases)
        self.mesh_only = False
        selected = tab.selected_cases() or [tab.doc.active_id]
        for case in tab.doc.cases:
            row = QListWidgetItem(sim_icon("case"), f"{case['name']}    ·    {tab.doc.status(case)}", self.cases)
            row.setData(ROLE, case["id"])
            row.setCheckState(CHECKED if case["id"] in selected else Qt.CheckState.Unchecked)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.mesh = panel_button(buttons, "Mesh Only", self._mesh)
        self.ok = self.run = panel_button(buttons, "Mesh and Run", self.accept, primary=True)
        panel_button(buttons, "Cancel", self.reject)
        self.all.clicked.connect(self.check_all)
        self.cases.itemChanged.connect(self.sync)
        self.sync()

    def _mesh(self):
        self.mesh_only = True
        self.accept()

    def checked(self):
        return [self.cases.item(i).data(ROLE) for i in range(self.cases.count())
                if self.cases.item(i).checkState() == CHECKED]

    def check_all(self, checked):
        with QSignalBlocker(self.cases):
            for i in range(self.cases.count()):
                self.cases.item(i).setCheckState(CHECKED if checked else Qt.CheckState.Unchecked)
        self.sync()

    def sync(self):
        count = len(self.checked())
        self.all.setChecked(count == self.cases.count())
        self.run.setEnabled(bool(count))
        self.mesh.setEnabled(bool(count))


def show_traction(tab, item):
    """Inspect a saved spatial load without accepting executable input from a file."""
    import numpy as np
    from .traction import traction_values
    doc = tab.doc
    case = next(c for c in doc.cases if any(v["id"] == item["id"] for v in c["loads"]))
    dialog = QDialog(tab.w)
    dialog.setWindowTitle("Distributed Traction · " + item["name"])
    dialog.resize(670, 540)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("Global XYZ components in MPa  ·  x, y, z in mm  ·  n is the outward unit normal"))
    lines = [f"T{axis} = {value}" for axis, value in zip("xyz", item["vector_MPa"])]

    def xyz(values):
        return ", ".join(f"{v:.7g}" for v in values)

    result = doc.results.get(case["id"])
    if result and doc.status(case) == "Up to date":
        idx = [c["id"] for c in case["loads"] if c["type"] == "traction"].index(item["id"])
        stats = result.metrics.get("traction_resultants", ())
        if idx < len(stats):
            record = stats[idx]
            lines += ["", "Solved distribution · quadrature samples",
                      "Min XYZ [MPa]   " + xyz(record["min_MPa"]),
                      "Max XYZ [MPa]   " + xyz(record["max_MPa"]),
                      "Force [N]   " + xyz(record["force_N"]),
                      "Moment at origin [N·mm]   " + xyz(record["moment_Nmm"])]
    try:
        selected = doc.indices(item["faces"])
        data = tab.scene._shape().data
        lines += ["", "CAD surface samples   (x, y, z) mm → (Tx, Ty, Tz) MPa"]
        for index in selected:
            ids = np.flatnonzero(data.face_ids == index)
            ids = ids[np.linspace(0, len(ids)-1, min(6, len(ids)), dtype=int)]
            samples = data.points[data.triangles[ids]].mean(axis=1)
            field = traction_values(item["vector_MPa"], samples.T, data.normals[ids].T)
            lines += [f"F{index+1}   ({xyz(p)}) → ({xyz(t)})" for p, t in zip(samples, field.T)]
    except ValueError as exc:
        lines.append(str(exc))
    text = QPlainTextEdit()
    text.setReadOnly(True)
    text.setPlainText("\n".join(lines))
    layout.addWidget(text)
    layout.addWidget(QLabel("Edit the distribution in Python or Study JSON. Recalculate with Compute."))
    buttons = QHBoxLayout()
    layout.addLayout(buttons)
    panel_button(buttons, "Close", dialog.accept, primary=True)
    dialog.exec()
    dialog.deleteLater()
